"""Optional paper-only recovery. The lifetime high water mark never resets."""
from dataclasses import dataclass


@dataclass
class Recovery:
    phase: str = "normal"
    since: int = 0
    streak: int = 0
    anchor: float = 0
    last: int | None = None

    def advance(self, ts, bar, nav, peak, signal, policy):
        if self.last is not None and ts <= self.last:
            return
        gap = self.last is not None and ts != self.last + bar
        self.last = ts

        def enter(phase):
            self.phase, self.since, self.streak, self.anchor = phase, ts, 0, nav

        if nav > peak * (1 - policy.reduce_risk_drawdown_pct):
            enter("normal")
        elif self.phase == "normal":
            if nav <= peak * (1 - policy.block_new_buy_drawdown_pct):
                enter("waiting")
        elif gap or nav <= peak * .8:
            enter("waiting")
        elif self.phase == "waiting":
            self.streak = self.streak + 1 if signal else 0
            if ts - self.since >= 42 * bar and self.streak >= 6:
                enter("probe")
        elif not signal or nav <= self.anchor * .98:
            enter("waiting")
        elif self.phase == "probe" and ts - self.since >= 42 * bar and nav >= self.anchor * 1.01:
            enter("partial")

    @property
    def scale(self):
        return {"normal": 1., "waiting": 0., "probe": .25, "partial": .5}[self.phase]

