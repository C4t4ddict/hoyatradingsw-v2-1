"""One-out, one-in switches. Close first; recheck the replacement at next open."""
from research.carry_rank import DAY, STEP
from research.carry_scan import Scan, estimate
from research.regime_journal import stamp


class Rotation(Scan):
    minimum_hold = 3*DAY
    wait = DAY
    confirmations = 3

    def __init__(self, phase=36, bp=20):
        super().__init__(phase, bp)
        self.switches = []
        self.next_switch = 0
        self.candidate = None
        self.streak = 0
        self.pending = None
        self.outgoing = None

    def eligible(self, c, t):
        return (c not in self.positions and t >= self.pause.get(c, 0)
                and t >= self.cooldown.get(c, 0) and c not in self.departing)

    def enter(self, t, rows):
        self.outgoing = None
        if self.halted:
            return
        if self.pending is not None:
            target = self.pending["incoming"]
            if self.eligible(target, t) and any(c == target for _, c in self.offers):
                allowed = set(self.positions) | {target}
                super().enter(t, {c: rows[c] for c in allowed})
            self.pending["status"] = "filled" if target in self.positions else "cancelled"
            self.pending["checked"] = stamp(t)
            self.pending = None
            return
        # Rank only existing positions for replacement. Never sell a fresh entry.
        if len(self.positions) < 4 or t < self.next_switch or self.departing:
            self.candidate, self.streak = None, 0
            super().enter(t, rows)
            return
        challengers = [(s, c) for s, c in self.offers if self.eligible(c, t)]
        held = []
        for c, p in self.positions.items():
            if t-p.start < self.minimum_hold:
                continue
            r = rows[c]
            keep = estimate(r)*r.positive
            # Value holding the legacy position versus paying to exit and reopen.
            if keep >= 0 and r.v14 > 0 and r.fresh and abs(r.basis) < .002:
                held.append((keep, c))
        if not challengers or not held:
            self.candidate, self.streak = None, 0
            return
        choice = self.compare(held, challengers, rows)
        if choice is None:
            self.candidate, self.streak = None, 0
            return
        advantage, old, new, edge, keep, detail = choice
        if advantage <= 0:
            self.candidate, self.streak = None, 0
            return
        pair = (old, new)
        self.streak = self.streak+1 if pair == self.candidate else 1
        self.candidate = pair
        if self.streak >= self.confirmations:
            self.outgoing = dict(outgoing=old, incoming=new, edge=edge, keep=keep,
                                 advantage=advantage, end=stamp(t+STEP), status="pending", **detail)
            self.candidate, self.streak = None, 0

    def compare(self, held, challengers, rows):
        keep, old = min(held)
        edge, new = challengers[0]
        # Candidate already pays round-trip costs. Also reserve two exit fees
        # and ten basis points for turnover uncertainty.
        advantage = edge - keep - 2*self.fee - .001
        return advantage, old, new, edge, keep, {}

    def exit_signal(self, p, r, t, net):
        why = super().exit_signal(p, r, t, net)
        if not why and self.outgoing and p.coin == self.outgoing["outgoing"]:
            return "rotate"
        return why

    def step(self, t, rows, leaving=()):
        n = len(self.log)
        super().step(t, rows, leaving)
        if any(row["reason"] == "rotate" for row in self.log[n:]):
            self.pending = self.outgoing
            self.switches.append(self.pending)
            self.next_switch = t+STEP+self.wait

if __name__ == "__main__":
    from research.carry_replay import OUT, run
    run({35: Scan, 36: Rotation}, (20, 30), OUT/"rotation")
