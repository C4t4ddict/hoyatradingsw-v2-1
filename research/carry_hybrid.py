"""Use one idle slot for a cash-only rebound, without borrowing or short selling."""
from math import isfinite

from research.carry_basis import BasisBook
from research.carry_rank import Book, HOUR, STEP, carry
from research.carry_replay import run


class Hybrid(Book):
    def scheduled(self, t):
        return t % HOUR == 0

    def signals(self, r, t):
        score = carry(r, t, self.fee)
        if score is not None:
            return [(score, "carry")]
        upside = r.mean/r.so-1
        if (r.v14 > 0 and -3 <= r.z <= -2 and .001 <= r.turn <= .01
                and .01 + 2*self.fee <= upside <= .05 and abs(r.basis) < .002):
            return [(upside, "mean")]
        return []

    def value(self, p, r, t):
        if p.kind != "mean":
            return super().value(p, r, t)
        if not isfinite(r.s) or r.s <= 0:
            raise ValueError("missing spot price")
        gross = p.qty*(r.s-p.spot)
        cost = self.fee*p.qty*(p.spot+r.s)
        reason = ""
        if r.s <= p.spot*.99:
            reason = "stop"
        elif r.s >= p.spot*(1+p.score):
            reason = "mean_target"
        elif t+STEP-p.start >= 6*HOUR:
            reason = "timeout"
        return gross, cost, gross-cost, reason


if __name__ == "__main__":
    run({23: Book, 24: BasisBook, 25: Hybrid})
