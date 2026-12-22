"""Separate idle sleeve. Rates are scenarios, never estimated exchange returns."""
from research.carry_allocation import Dynamic
from research.carry_rank import DAY, STEP
from research.regime_journal import stamp


class Reserve(Dynamic):
    apr = 0.
    stress = False

    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.deposit = self.peak*.5
        self.accrual = 0.
        self.reserve_log = []
        self.start = None
        self.freeze = 0

    def accrue(self, t):
        if self.start is None:
            self.start = t
        if t == self.start or (t-self.start) % DAY:
            return
        day = (t-self.start)//DAY
        if self.stress and day == 45:
            self.freeze = t+7*DAY
            delta = -.02*self.deposit
        else:
            delta = self.deposit*((1+self.apr)**(1/365)-1) if t >= self.freeze else 0.
        self.accrual += delta
        self.deposit += delta
        self.cash += delta
        if t >= self.freeze:
            self.deposit = max(0., min(self.deposit, .5*min(self.cash, self.nav[-1]+delta)))
        self.reserve_log.append(dict(time=stamp(t), day=day, apr=self.apr, deposit=self.deposit,
                                     change=delta, frozen=t < self.freeze, total=self.accrual))

    def budget(self, c, r, t, estimate, used):
        if t < self.freeze:
            return 0.
        available = self.cash-self.deposit-.30*self.nav[-1]-used
        return max(0., min(super().budget(c, r, t, estimate, used),
                           available/(2*min(self.cash, self.nav[-1]))))

    def step(self, t, rows, leaving):
        if self.start is None:
            self.start = t
        self.accrue(t+STEP)
        super().step(t, rows, leaving)


def scenario(cls, rate, stress=False):
    return type("Scenario", (cls,), dict(apr=rate, stress=stress))


if __name__ == "__main__":
    from research.carry_stages import run
    run({33: Reserve, "33Y4": scenario(Reserve, .04), "33S": scenario(Reserve, .04, True)})
