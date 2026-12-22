"""Long spot and short a rich perpetual only when the premium covers both legs."""
from research.carry_rank import Book, HOUR, STEP


def premium(r, fee):
    # Prior close confirms the signal. Reject a gap through the minimum fill spread.
    hurdle = 4*fee + .0015
    if not (r.v7 >= 0 and hurdle <= r.basis <= .03):
        return None
    spread = r.fo/r.so-1
    if hurdle <= spread <= .03:
        return spread - 4*fee
    return None


class BasisBook(Book):
    def scheduled(self, t):
        return True

    def signals(self, r, t):
        score = premium(r, self.fee)
        return [] if score is None else [(score, "basis")]

    def exit_signal(self, p, r, t, net):
        if r.f/r.s-1 <= .0005:
            return "converged"
        if t+STEP-p.start >= 24*HOUR:
            return "timeout"
        return ""


if __name__ == "__main__":
    from research.carry_replay import run
    run({23: Book, 24: BasisBook})
