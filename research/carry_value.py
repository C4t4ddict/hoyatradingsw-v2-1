"""Compare switch and hold in USDT using only information at decision time."""
from research.carry_maker import Maker, quote, replay
from research.carry_scan import estimate


def horizon(r):
    # Shrink the forecast when the last 24 hours trail the month estimate.
    return 14 if r.v1*30 >= estimate(r) and r.positive >= .8 else 7


class ValueRotation(Maker):
    def compare(self, held, challengers, rows):
        equity = min(self.cash, self.nav[-1])
        used = sum(p.qty*(rows[c].so+rows[c].fo) for c, p in self.positions.items())
        best = None
        for rate, old in held:
            p, r = self.positions[old], rows[old]
            release = p.qty*(r.so+r.fo)
            close = release*self.fee
            # Reuse no unrealized gain. The next open checks capacity again.
            budget = (.20*equity-used+release)/2
            for _, new in challengers:
                x = rows[new]
                n = min(equity*(.01 if new in self.probe else .02), budget)*self.reserve
                if n < 10:
                    continue
                days = min(horizon(x), horizon(r))
                keep = rate*p.qty*r.fo*days/30
                price = x.fo*(1+quote(x.vol))
                qty = n/max(price, x.so)
                income = qty*x.fo*estimate(x)*x.positive*days/30
                # Reserve the entire new round trip plus adverse basis and 10bp.
                fees = qty*(price*self.maker+(2*x.so+x.fo)*self.fee)
                edge = income-fees-qty*max(0., x.so-x.fo)
                advantage = edge-keep-close-.001*n
                if best is None or advantage > best[0]:
                    best = advantage, old, new, edge, keep, dict(
                        days=days, old_amount=p.qty*r.fo, new_amount=n, close_cost=close,
                        round_trip=fees, income=income, unit="USDT")
        return best


if __name__ == "__main__":
    replay(ValueRotation, 39)
