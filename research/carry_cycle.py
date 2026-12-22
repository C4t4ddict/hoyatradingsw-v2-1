"""Use settled funding once, with a common trading and reserve ledger."""
from research.carry_adaptive import Adaptive
from research.carry_allocation import Dynamic
from research.carry_limit import LimitBook
from research.carry_partial import Partial
from research.carry_persistence import Persistent
from research.carry_rank import STEP
from research.carry_reserve import Reserve, scenario
from research.carry_stages import run
from research.regime_journal import stamp


def decision(r):
    if r.v7 <= 0 or (r.rate < 0 and r.latest < 0 and r.v1 <= 0):
        return "rotate"
    if r.rate < 0 and r.v1 <= 0:
        return "trim"
    return "hold"


class Cycle(Reserve):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.settlements = []

    def enter(self, t, rows):
        if not self.scheduled(t):
            return
        # Existing book.cash recognizes funding on close. Release already settled
        # credits for sizing only, still capped by NAV, without crediting twice.
        received = sum(p.qty*p.funding for p in self.positions.values())
        credit = received if received >= 1 or received < 0 else 0.
        original = self.cash
        self.cash += credit
        first = len(self.events)
        try:
            super().enter(t, rows)
            for e in self.events[first:]:
                e["sizing_credit"] = credit
        finally:
            self.cash = original

    def value(self, p, r, t):
        gross, cost, net, why = super().value(p, r, t)
        if p.start == t or not r.settled:
            return gross, cost, net, why
        trigger = decision(r)
        if why not in ("margin", "negative") and trigger == "rotate":
            why = "negative"
        elif not why and trigger == "trim" and p.coin not in self.pending:
            if .5*p.qty*min(r.s, r.f) >= 10:
                self.pending[p.coin] = (p.qty/2, gross, cost, net)
            else:
                why = "negative"
        self.settlements.append(dict(time=stamp(t), start=stamp(p.start), coin=p.coin,
                                     rate=r.rate, amount=p.qty*r.fo*r.rate,
                                     signal=trigger, action="hold"))
        return gross, cost, net, why

    def step(self, t, rows, leaving):
        first, count = len(self.settlements), len(self.log)
        super().step(t, rows, leaving)
        if len(self.settlements) > first:
            actions = {x["coin"]: x["reason"] for x in self.log[count:]}
            for e in self.settlements[first:]:
                e["action"] = actions.get(e["coin"], "hold")


if __name__ == "__main__":
    models = {26: LimitBook, 29: Adaptive, 30: Partial, 31: Persistent,
              32: Dynamic, 33: Reserve, 34: Cycle}
    models.update({f"33Y{n}": scenario(Reserve, n/100) for n in (2, 4, 6, 8)})
    models.update({"33S": scenario(Reserve, .04, True),
                   "34Y4": scenario(Cycle, .04), "34S": scenario(Cycle, .04, True)})
    run(models)
