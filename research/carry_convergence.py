"""Limited premium-convergence sleeve using the same account and risk exits."""
from research.carry_basis import premium
from research.carry_rank import Book, Position, STEP, SUNSET, HOUR
from research.carry_replay import OUT, run
from research.carry_value import ValueRotation


class Convergence(ValueRotation):
    standalone = False

    def enter(self, t, rows):
        if (not self.halted and not self.pending and len(self.positions) < 4
                and not any(p.kind == "basis" for p in self.positions.values())):
            choices = []
            for c, r in rows.items():
                if not (self.eligible(c, t) and t < SUNSET.get(c, float("inf"))
                        and r.fresh and r.liquid and 0 <= r.vol < .10
                        and r.so > 0 and r.fo > 0 and r.latest >= 0):
                    continue
                edge = premium(r, self.fee)
                if edge is not None:
                    choices.append((edge, c))
            if choices:
                edge, c = max(choices)
                r = rows[c]
                equity = min(self.cash, self.nav[-1])
                used = sum(p.qty*(rows[k].so+rows[k].fo) for k, p in self.positions.items())
                n = min(equity*(.005 if c in self.probe else .01), (.20*equity-used)/2)
                if n >= 10:
                    self.positions[c] = Position(c, "basis", t, r.so, r.fo,
                                                 n/max(r.so, r.fo), equity, c in self.probe, edge)
        if not self.standalone:
            super().enter(t, rows)

    def value(self, p, r, t):
        if p.kind == "basis":
            return Book.value(self, p, r, t)
        return super().value(p, r, t)

    def exit_signal(self, p, r, t, net):
        if p.kind == "basis":
            if r.f/r.s-1 <= .0005:
                return "converged"
            if t+STEP-p.start >= 24*HOUR:
                return "timeout"
        return super().exit_signal(p, r, t, net)


class BasisOnly(Convergence):
    standalone = True


if __name__ == "__main__":
    import sys
    Convergence.fetch = "--fetch" in sys.argv
    run({40: Convergence, 401: BasisOnly}, (20,), OUT/"p40")
