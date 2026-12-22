"""Continuous five-minute scan without a signal calendar or prior trade ledger."""
from math import isfinite

from research.carry_rank import Book, DAY, STEP, SUNSET
from research.carry_replay import OUT, run


def estimate(r):
    """30-day equivalent, capped to limit extrapolation of temporary spikes."""
    return min(r.v30*1.25, .5*r.v30 + .3*r.v14*30/14 + .2*r.v7*30/7)


def score(r, fee):
    if not (r.fresh and r.liquid and r.v7 > 0 and r.v14 > 0 and r.v30 > 0
            and r.v1 > 0 and r.latest > 0 and r.positive >= .60
            and abs(r.basis) < .002 and 0 <= r.vol < .10):
        return None
    if not (0 < r.so < float("inf") and 0 < r.fo < float("inf")):
        return None
    basis = r.fo/r.so-1
    if abs(basis) >= .002:
        return None
    net = estimate(r)*r.positive + min(0., basis)-4*fee
    return net if isfinite(net) and net > .0005 else None


def ranked(rows, t, fee):
    offers = []
    for c, r in rows.items():
        if c in SUNSET and t >= SUNSET[c]:
            continue
        edge = score(r, fee)
        if edge is not None:
            offers.append((edge, c))
    return sorted(offers, reverse=True)


class Scan(Book):
    def __init__(self, phase, bp=20):
        super().__init__(phase, bp)
        self.last = None
        self.checks = self.opportunities = 0
        self.seen = set()
        self.cooldown = {}

    def scheduled(self, t):
        return True

    def signals(self, r, t):
        edge = score(r, self.fee)
        return [] if edge is None else [(edge, "scan")]

    def enter(self, t, rows):
        if self.halted:
            return
        available = {c: r for c, r in rows.items() if self.cooldown.get(c, 0) <= t}
        super().enter(t, available | {c: rows[c] for c in self.positions})

    def step(self, t, rows, leaving=()):
        if self.last is not None and t != self.last+STEP:
            raise ValueError("duplicate or discontinuous five-minute feed")
        if not self.positions.keys() <= rows.keys():
            raise ValueError("missing holding")
        self.last = t
        self.checks += 1
        self.offers = ranked(rows, t, self.fee)
        self.opportunities += len(self.offers)
        self.seen.update(c for _, c in self.offers)
        self.departing = leaving
        before = len(self.log)
        super().step(t, rows, leaving)
        for row in self.log[before:]:
            # Successful exits also wait for a new funding interval before re-entry.
            self.cooldown[row["coin"]] = t+STEP+DAY//3


if __name__ == "__main__":
    run({35: Scan}, (20,), OUT/"scan")
