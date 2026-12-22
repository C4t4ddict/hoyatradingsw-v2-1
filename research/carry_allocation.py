"""Risk sizing at entry only. No leverage expansion or averaging down."""
from collections import defaultdict, deque
from math import isfinite

import numpy as np

from research.carry_limit import snapshot
from research.carry_persistence import Persistent
from research.carry_rank import HOUR, STEP


def allocation(vol, depth, rho, estimate, fee, dd):
    if not all(isfinite(x) for x in (vol, depth, rho, estimate, fee, dd)) or vol < 0:
        return 0., 0.
    if vol >= .10 or dd >= .015:
        return 0., 0.
    cap = .05 if vol >= .07 else .10 if vol >= .045 else .15 if vol >= .025 else .20
    confidence = min(1., max(0., estimate/(6*fee)))
    capacity = min(1., depth/120000)
    corr = 1. if rho < .8 else .75
    # 5% dislocation plus round-trip fees, <= 0.15% of account.
    return cap, min(.02, .0015/(.05+4*fee))*confidence*capacity*corr*min(1., .03/max(vol, .001))


class Dynamic(Persistent):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.history = defaultdict(lambda: deque(maxlen=25))

    def step(self, t, rows, leaving):
        super().step(t, rows, leaving)
        if (t+STEP) % HOUR == 0:
            for c, r in rows.items():
                self.history[c].append((t+STEP, r.s))

    def budget(self, c, r, t, estimate, used):
        def returns(k):
            values = self.history[k]
            if len(values) < 25 or values[0][0] != t-24*HOUR or values[-1][0] != t:
                return None
            prices = np.asarray([p for _, p in values])
            if not np.isfinite(prices).all() or min(prices) <= 0:
                return None
            v = np.diff(np.log(prices))
            return v if np.std(v) > 0 else None

        v = returns(c)
        rho = 0.
        for k in self.positions:
            other = returns(k)
            rho = max(rho, 1. if v is None or other is None else abs(np.corrcoef(v, other)[0, 1]))
        depth = snapshot(c, t).get("depth", 0.)
        cap, w = allocation(r.vol, depth, rho, estimate, self.fee, 1-self.nav[-1]/self.peak)
        equity = min(self.cash, self.nav[-1])
        remaining = cap - used/equity
        weight = max(0., min(w, remaining/2))
        self.events[-1].update(vol=r.vol, corr=rho, weight=weight, cap=cap, depth=depth)
        return weight


if __name__ == "__main__":
    from research.carry_stages import run
    run({32: Dynamic})
