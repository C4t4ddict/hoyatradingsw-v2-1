"""Matched futures notionals, independent isolated margin and one account high-water mark."""
from dataclasses import dataclass
from math import isfinite

import numpy as np
import pandas as pd

from research.carry_rank import DAY, HOUR, SUNSET
from research.regime_journal import stamp


@dataclass
class Pair:
    start: int
    long: str
    short: str
    price_l: float
    price_s: float
    qty_l: float
    qty_s: float
    before: float
    score: float
    probe: bool
    fund_l: float = 0.
    fund_s: float = 0.
    buffer: float = 1.
    worst: float = 0.
    entry_saving: float = 0.


def cushion(ratio, side, funding):
    return .99 + side*(ratio-1) - .05*ratio + min(funding, 0.)


def evaluate(p, a, b, t, fee):
    for row in (a, b):
        if (not row.fresh or not isfinite(row.rate)
                or not all(isfinite(v) and v > 0 for v in (row.open, row.close, row.low, row.high))
                or row.low > row.high):
            raise ValueError(("invalid held bar", t, p.long, p.short))
    if t > p.start:
        p.fund_l -= a.rate*a.open*p.qty_l
        p.fund_s += b.rate*b.open*p.qty_s
    low, high = a.low/p.price_l, b.high/p.price_s
    fl, fs = p.fund_l/(p.price_l*p.qty_l), p.fund_s/(p.price_s*p.qty_s)
    p.buffer = min(p.buffer, cushion(low, 1, fl), cushion(high, -1, fs))
    if p.buffer <= 0:
        raise ArithmeticError(("liquidation", t, p.long, p.short))
    stress = min(cushion(low*.8, 1, fl), cushion(high*1.2, -1, fs))
    gross = (a.close-p.price_l)*p.qty_l + (p.price_s-b.close)*p.qty_s
    cost = ((a.close+p.price_l)*p.qty_l + (p.price_s+b.close)*p.qty_s)*fee
    cost -= p.entry_saving
    net = gross-cost+p.fund_l+p.fund_s
    p.worst = min(p.worst, net/p.before)
    return gross, cost, net, stress


class Pairs:
    size = .02
    equal_units = True
    limit = 4

    def __init__(self, phase, bp, interval):
        self.phase, self.bp, self.interval = phase, bp, interval
        self.cash = self.peak = 3000.
        self.nav = [self.cash]
        self.positions = []
        self.resume = {}
        self.probe = set()
        self.halted = False
        self.active = 0
        self.log = []

    def entry_fraction(self, long, short, t):
        return self.size

    def enter(self, rows, offers, t):
        if self.halted:
            return
        equity = min(self.cash, self.nav[-1])
        used = sum(p.qty_l*rows[p.long].open + p.qty_s*rows[p.short].open for p in self.positions)
        busy = {k for p in self.positions for k in (p.long, p.short)}
        for score, l, s in sorted(offers, reverse=True):
            if len(self.positions) >= self.limit:
                break
            if l == s or any(k in busy or t < self.resume.get(k, 0) or
                             (k in SUNSET and t >= SUNSET[k]) for k in (l, s)):
                continue
            a, b = rows[l].open, rows[s].open
            if not all(isfinite(v) and v > 0 for v in (a, b, score)):
                continue
            probe = l in self.probe or s in self.probe
            n = min(self.entry_fraction(l, s, t)*equity*(.5 if probe else 1), (.2*equity-used)/2)
            if n < 5:
                continue
            ql, qs = (n/max(a, b),)*2 if self.equal_units else (n/a, n/b)
            self.positions.append(Pair(t, l, s, a, b, ql, qs, equity, score, probe))
            used += a*ql + b*qs
            busy.update([l, s])

    def exit_signal(self, p, rows, t, net):
        return ""

    def mark_pair(self, p, a, b, t):
        return evaluate(p, a, b, t, self.bp/20000)

    def step(self, rows, offers, t, leaving=()):
        self.enter(rows, offers, t)
        self.active += bool(self.positions)
        values = [(p, self.mark_pair(p, rows[p.long], rows[p.short], t))
                  for p in self.positions]
        nav = self.cash + sum(v[2] for _, v in values)
        self.peak = max(self.peak, nav)
        self.nav.append(nav)
        self.halted |= nav <= .98*self.peak
        end = t+self.interval
        for p, (gross, cost, net, stress) in values:
            keys = (p.long, p.short)
            a, b = rows[p.long].close, rows[p.short].close
            if self.halted:
                why = "lock"
            elif net <= -.00025*p.before:
                why = "stop"
            elif stress < .2:
                why = "margin"
            elif max(a*p.qty_l, b*p.qty_s) >= .02475*nav:
                why = "resize"
            elif any(k in SUNSET and end >= SUNSET[k] for k in keys):
                why = "sunset"
            elif any(k in leaving for k in keys):
                why = "boundary"
            else:
                why = self.exit_signal(p, rows, t, net)
            if not why:
                continue
            self.positions.remove(p)
            self.cash += net
            pause = net < 0 or why in ("negative", "margin", "lock")
            if pause:
                self.probe.update(keys)
                self.resume.update({k: end+3*DAY for k in keys})
            elif net > 0:
                self.probe.difference_update(keys)
            self.log.append(dict(long=p.long, short=p.short, start=stamp(p.start), end=stamp(end),
                                 score=p.score, probe=p.probe, qty_l=p.qty_l, qty_s=p.qty_s,
                                 long_entry=p.price_l, short_entry=p.price_s, long_exit=a, short_exit=b,
                                 fund_l=p.fund_l, fund_s=p.fund_s, funding=p.fund_l+p.fund_s,
                                 gross=gross, cost=cost, net=net, reason=why, pause=pause,
                                 before=p.before, cash=self.cash, buffer_pct=100*p.buffer,
                                 worst_pct=100*p.worst))


def save(books, path):
    path.mkdir(exist_ok=True, parents=True)
    summary, journal, days = [], [], []
    for period, start, b in books:
        label = dict(period=period, phase=b.phase, bp=b.bp)
        v = np.asarray(b.nav)
        if b.positions or abs(v[-1]-3000-sum(x["net"] for x in b.log)) > 1e-6:
            raise ValueError("ledger mismatch")
        stride = DAY//b.interval
        daily = v[::stride]
        roll = daily[3:]/daily[:-3]-1
        dd = 100*(1-v/np.maximum.accumulate(v)).max()
        worst = min((x["worst_pct"] for x in b.log), default=0.)
        summary.append(dict(**label, trades=len(b.log), ret=100*(v[-1]/3000-1), dd=dd, worst=worst,
                            stops=sum(x["reason"] == "stop" for x in b.log),
                            losses=sum(x["net"] < 0 for x in b.log), active=100*b.active/(len(v)-1),
                            hits=sum(roll >= .05), best72=100*max(roll), windows=len(roll),
                            halted=b.halted, safe=dd <= 3 and worst >= -.15,
                            **{k: sum(x[k] for x in b.log) for k in ("gross", "funding", "cost", "net")}))
        journal.extend(dict(**label, **r) for r in b.log)
        days.extend(dict(**label, end=stamp(start+i*DAY), nav=n) for i, n in enumerate(daily) if i)
    for name, data in dict(summary=summary, journal=journal, daily=days).items():
        pd.DataFrame(data).to_csv(path/f"{name}.csv", encoding="utf-8-sig", index=False)
