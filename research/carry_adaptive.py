"""Offline Phase 23 signal stream with a bounded order lifetime."""
from math import isfinite

from research.carry_limit import fill, signals, snapshot
from research.carry_rank import Book, Position, carry
from research.regime_journal import stamp

MINUTE = 60000


def route(c, t, n, forecast, fee, queue=.02):
    """At most two one-minute limit attempts, then a price-capped taker hedge."""
    for i in range(3):
        data = snapshot(c, t+i*MINUTE)
        if data["status"] != "ready":
            return None
        price = data["opening"]
        spot = data["spot"]
        if not all(isfinite(v) and v > 0 for v in (spot, price, data["depth"])):
            return None
        basis = price/spot-1
        if abs(basis) >= .002 or n > .001*data["depth"]:
            return None
        if i == 2:
            if forecast + basis <= 4*fee + .001:
                return None
            return "taker", spot, price, n/max(spot, price), 0.
        if i and forecast + basis <= 3*fee + .0002:
            return None
        status = fill(data, n, queue)
        if status == "filled":
            limit = price*1.0002
            qty = n/max(limit, spot)
            return ("maker" if not i else "retry", data["hedge"], limit, qty,
                    (limit-data["high"]-.0002*limit)*qty)
        if status not in ("price", "queue"):
            return None


class Adaptive(Book):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.events = []

    def forecast(self, c, r, t):
        return r.v30

    def budget(self, c, r, t, estimate, used):
        return .02

    def enter(self, t, rows):
        if not self.scheduled(t):
            return
        for c in signals().get(t, []):
            r = rows[c]
            event = dict(time=stamp(t), coin=c, action="blocked")
            self.events.append(event)
            if (self.halted or len(self.positions) >= 4 or c in self.positions
                    or self.pause.get(c, 0) > t or not r.fresh or not r.liquid):
                continue
            if carry(r, t, .001) is None:
                raise ValueError("Phase 23 signal not reproducible")
            estimate = self.forecast(c, r, t)
            event["forecast"] = estimate
            if not isfinite(estimate) or estimate <= 3*self.fee+.0002:
                event["action"] = "edge"
                continue
            equity = min(self.cash, self.nav[-1])
            used = sum(p.qty*(rows[k].so+rows[k].fo) for k, p in self.positions.items())
            weight = min(.02, self.budget(c, r, t, estimate, used))
            n = min(equity*weight*(.5 if c in self.probe else 1.), (.2*equity-used)/2)
            if n < 10:
                continue
            order = route(c, t, n, estimate, self.fee)
            if order is None:
                event["action"] = "cancel"
                continue
            kind, spot, perp, qty, adverse = order
            if used+qty*(spot+perp) > .2*equity or adverse < -.0015*equity:
                raise ArithmeticError("exposure or unhedged loss exceeds budget")
            event.update(action=kind, qty=qty, spot=spot, perp=perp)
            self.positions[c] = Position(c, kind, t, spot, perp, qty, equity, c in self.probe,
                                         estimate, worst=adverse/equity)

    def value(self, p, r, t):
        gross, cost, net, why = super().value(p, r, t)
        saving = 0. if p.kind == "taker" else p.qty*p.perp*(self.fee-.0002)
        return gross, cost-saving, net+saving, why
