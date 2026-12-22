"""Offline, equal-unit long spot / short perpetual. All times in UTC milliseconds."""
from dataclasses import dataclass
from math import isfinite

from research.carry_feed import DAY, STEP
from research.regime_journal import stamp

HOUR = 3600000
# Published token migration. Flatten one hour before Binance automatic settlement.
SUNSET = {"EOS": 1747814400000}  # 2025-05-21 08:00 UTC


def carry(r, t, fee):
    if (t % DAY == HOUR and r.v30 >= 4*fee and r.v14 > 0 and r.v7 > 0
            and abs(r.basis) < .002):
        return r.v30 - 4*fee


def margin(high, entry, funding):
    return 1.99 - 1.05*high/entry + min(funding, 0)/entry


@dataclass
class Position:
    coin: str
    kind: str
    start: int
    spot: float
    perp: float
    qty: float
    before: float
    probe: bool
    score: float
    funding: float = 0.
    buffer: float = 1.
    worst: float = 0.


class Book:
    def __init__(self, phase, bp=20):
        self.phase = phase
        self.bp = bp
        self.fee = bp/20000
        self.cash = self.peak = 3000.
        self.positions = {}
        self.pause = {}
        self.probe = set()
        self.halted = False
        self.log = []
        self.nav = [self.cash]
        self.active = 0

    def signals(self, r, t):
        score = carry(r, t, self.fee)
        return [] if score is None else [(score, "carry")]

    def scheduled(self, t):
        return t % DAY == HOUR

    def enter(self, t, rows):
        if self.halted or not self.scheduled(t):
            return
        offers = []
        for c, r in rows.items():
            if (c in SUNSET and t >= SUNSET[c]) or c in self.positions or t < self.pause.get(c, 0) or not (r.liquid and r.fresh):
                continue
            if not (0 < r.so < float("inf") and 0 < r.fo < float("inf")):
                continue
            offers.extend((score, c, kind) for score, kind in self.signals(r, t))
        equity = min(self.cash, self.nav[-1])
        used = sum(p.qty*(rows[c].so + (rows[c].fo if p.perp else 0.)) for c, p in self.positions.items())
        # Prefer hedged carry over a directional spot position.
        offers.sort(key=lambda item: (item[2] != "mean", item[0], item[1]), reverse=True)
        for score, c, kind in offers:
            if len(self.positions) >= 4:
                break
            if kind == "mean" and any(p.kind == "mean" for p in self.positions.values()):
                continue
            if c in self.positions:
                continue
            r = rows[c]
            probe = c in self.probe
            n = min(equity*(.01 if probe else .02), (.20*equity-used)/2)
            if kind == "mean":
                n = min(n, equity*(.0025 if probe else .005))
            if n < (5 if kind == "mean" else 10):
                continue
            q = n/r.so if kind == "mean" else n/max(r.so, r.fo)
            self.positions[c] = Position(c, kind, t, r.so, 0. if kind == "mean" else r.fo, q, equity, probe, score)
            used += q*(r.so + self.positions[c].perp)

    def exit_signal(self, p, r, t, net):
        return "negative" if r.v14 < 0 else ""

    def value(self, p, r, t):
        if not r.fresh or not all(isfinite(v) and v > 0 for v in (r.high, r.s, r.f, r.fo, r.so)):
            raise ValueError((p.coin, stamp(t), "missing held price or funding"))
        if t > p.start:
            p.funding += r.rate*r.fo
        p.buffer = min(p.buffer, margin(r.high, p.perp, p.funding))
        if p.buffer <= 0:
            raise ArithmeticError((p.coin, stamp(t), "simulated liquidation"))
        gross = p.qty*((r.s-p.spot)+(p.perp-r.f))
        cost = self.fee*p.qty*(p.spot+p.perp+r.s+r.f)
        net = gross-cost+p.qty*p.funding
        if margin(1.2*r.high, p.perp, p.funding) < .20:
            reason = "margin"
        elif max(r.f, r.s)*p.qty >= .02475*self.nav[-1]:
            reason = "resize"
        else:
            reason = self.exit_signal(p, r, t, net)
        return gross, cost, net, reason

    def step(self, t, rows, leaving):
        self.enter(t, rows)
        self.active += bool(self.positions)
        values = {c: self.value(p, rows[c], t) for c, p in self.positions.items()}
        nav = self.cash + sum(v[2] for v in values.values())
        self.nav.append(nav)
        self.peak = max(self.peak, nav)
        self.halted |= nav <= .98*self.peak
        for c, (gross, cost, net, reason) in values.items():
            p, r = self.positions[c], rows[c]
            p.worst = min(p.worst, net/p.before)
            if self.halted:
                reason = "lock"
            elif net <= -.00025*p.before:
                reason = "stop"
            elif c in SUNSET and t+STEP >= SUNSET[c]:
                reason = "sunset"
            elif not reason and c in leaving:
                reason = "boundary"
            if not reason:
                continue
            self.positions.pop(c)
            paused = reason in ("negative", "stop", "margin", "lock") or net < 0
            if paused:
                self.pause[c] = t+STEP+3*DAY
                self.probe.add(c)
            elif net > 0:
                self.probe.discard(c)
            self.cash += net
            self.log.append(dict(coin=c, kind=p.kind, start=stamp(p.start), end=stamp(t+STEP),
                                 probe=p.probe, score=p.score, qty=p.qty, spot_open=p.spot,
                                 perp_open=p.perp, spot_exit=r.s, perp_exit=r.f if p.perp else 0., gross=gross,
                                 funding=p.qty*p.funding, cost=cost, net=net, reason=reason,
                                 pause=paused, before=p.before, cash=self.cash,
                                 worst_pct=p.worst*100, buffer_pct=p.buffer*100 if p.perp else None))
