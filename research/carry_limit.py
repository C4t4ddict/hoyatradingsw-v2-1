"""Shadow the Phase 23 signal calendar. Cancel missed orders instead of backfilling."""
from functools import lru_cache
from math import isfinite

import pandas as pd

from research.carry_depth import files, schedule
from research.carry_rank import Book, Position, carry
from research.carry_replay import OUT, run

DEST = OUT/"limit"


@lru_cache(None)
def snapshot(c, t):
    paths = [p for p, _ in files(c, t)]
    if not all(p.exists() for p in paths):
        return {"status": "missing"}
    depth = pd.read_csv(paths[0])
    stamp = pd.Timestamp(t, unit="ms")
    depth = depth[depth.percentage == 1].copy()
    depth["ts"] = pd.to_datetime(depth.timestamp)
    past = depth.loc[depth.ts < stamp].sort_values("ts")
    if past.empty or (stamp-past.ts.iloc[-1]).total_seconds() > 90:
        return {"status": "stale"}
    fut = pd.read_csv(paths[1], usecols=[0, 1, 2, 10])
    spot = pd.read_csv(paths[2], header=None, usecols=[0, 1])
    if spot[0].min() >= 10**14:
        spot[0] //= 1000
    f = fut[fut.iloc[:, 0] == t]
    current = spot[spot[0] == t]
    s = spot[spot[0] == t+60000]
    if len(f) != 1 or len(s) != 1 or len(current) != 1:
        return {"status": "gap"}
    return dict(status="ready", depth=float(past.notional.iloc[-1]), ts=str(past.ts.iloc[-1]),
                spot=current.iloc[0, 1], opening=f.iloc[0, 1], high=f.iloc[0, 2], buy=f.iloc[0, 3], hedge=s.iloc[0, 1])


@lru_cache(None)
def signals():
    plans = {}
    for r in schedule().itertuples():
        plans.setdefault(r.ms, []).append(r.coin)
    return plans


def fill(data, amount, queue, offset=.0002):
    if data["status"] != "ready":
        return data["status"]
    if not all(isfinite(data[k]) and data[k] > 0 for k in ("depth", "opening", "high", "hedge")):
        return "gap"
    if amount > .001*data["depth"]:
        return "thin"
    if data["high"] <= data["opening"]*(1+offset):
        return "price"
    if not isfinite(data["buy"]) or data["buy"] < amount + queue*data["depth"]:
        return "queue"
    return "filled"


class LimitBook(Book):
    attempts = []
    queue = .02
    maker = .0002

    def enter(self, t, rows):
        if not self.scheduled(t):
            return
        for c in signals().get(t, []):
            data = snapshot(c, t)
            r = rows[c]
            equity = min(self.cash, self.nav[-1])
            n = equity*(.01 if c in self.probe else .02)
            status = fill(data, n, self.queue)
            if self.halted or c in self.positions or len(self.positions) >= 4 or self.pause.get(c, 0) > t:
                status = "risk"
            used = sum(p.qty*(rows[k].so+rows[k].fo) for k, p in self.positions.items())
            if used+2*n > .20*equity:
                status = "risk"
            self.attempts.append(dict(**data, ms=t, coin=c, outcome=status, phase=self.phase, amount=n))
            if status != "filled":
                continue
            limit = data["opening"]*1.0002
            qty = n/max(limit, r.so)
            if abs(r.fo/data["opening"]-1) > .00001 or carry(r, t, self.fee) is None:
                raise ValueError((c, t, "signal alignment"))
            if used + qty*(limit+data["hedge"]) > .20*equity:
                raise ArithmeticError("exposure breach during hedge")
            self.positions[c] = Position(c, "limit", t, data["hedge"], limit, qty, equity,
                                         c in self.probe, carry(r, t, self.fee))

    def value(self, p, r, t):
        gross, cost, net, why = super().value(p, r, t)
        saving = (self.fee-self.maker)*p.qty*p.perp
        if t == p.start:
            # Bound first-minute adverse move while waiting to buy the spot leg.
            high = snapshot(p.coin, t)["high"]
            p.worst = min(p.worst, (p.perp-high-p.perp*self.maker)*p.qty/p.before)
        return gross, cost-saving, net+saving, why


class DeepQueue(LimitBook):
    queue = .05
    maker = .0005


if __name__ == "__main__":
    LimitBook.attempts.clear()
    run({23: Book, 26: LimitBook, "26S": DeepQueue}, (20,), DEST)
    pd.DataFrame(LimitBook.attempts).to_csv(DEST/"orders.csv", index=False)
