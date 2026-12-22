"""Proportional reduction. No reset of isolated entry, drawdown or funding history."""
from research.carry_adaptive import Adaptive
from research.carry_rank import STEP
from research.regime_journal import stamp


def cut(qty, price, equity, target=.02):
    keep = min(qty, target*equity/price)
    if min(keep, qty-keep)*price < 10:
        return 0.
    return qty-keep


class Partial(Adaptive):
    def step(self, t, rows, leaving):
        self.pending = {}
        super().step(t, rows, leaving)
        # Higher-priority exits have already removed their positions.
        for coin, (amount, gross, cost, net) in self.pending.items():
            if coin not in self.positions:
                continue
            p, r = self.positions[coin], rows[coin]
            frac = amount/p.qty
            self.cash += frac*net
            self.log.append(dict(coin=coin, kind=p.kind, start=stamp(p.start), end=stamp(t+STEP),
                                 probe=p.probe, score=p.score, qty=amount, spot_open=p.spot,
                                 perp_open=p.perp, spot_exit=r.s, perp_exit=r.f, gross=frac*gross,
                                 funding=p.funding*amount, cost=frac*cost, net=frac*net, reason="partial",
                                 pause=False, before=p.before, cash=self.cash, worst_pct=p.worst*100,
                                 buffer_pct=100*p.buffer))
            p.qty -= amount

    def value(self, p, r, t):
        gross, cost, net, why = super().value(p, r, t)
        if why == "resize":
            other = self.exit_signal(p, r, t, net)
            amount = cut(p.qty, max(r.s, r.f), self.nav[-1])
            if other:
                why = other
            elif amount:
                self.pending[p.coin] = (amount, gross, cost, net)
                why = ""
        return gross, cost, net, why


if __name__ == "__main__":
    from research.carry_stages import run
    run({29: Adaptive, 30: Partial})
