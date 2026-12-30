"""Realize temporary discounts inside a Phase 38 carry holding."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_integrated import Combined, OUT, Pair, STEP, main, ms
from research.carry_integrated_audit import run, verify
from research.regime_journal import stamp

DEST = OUT/"p83"
MODES = {k: (k, 4) for k in ("Hold", "Exit", "Cycle", "Confirm")}


class Discount(Combined):
    def __init__(self, phase, bp):
        super().__init__("Trend4", bp)
        self.phase = self.signal = phase
        self.waiting = {}
        self.meta = {}

    def enter(self, rows, offers, t):
        if self.halted:
            return
        for c, (qty, parent, earliest, ready) in list(self.waiting.items()):
            if not ready or t < self.resume.get(c, 0) or len(self.positions) >= 4:
                continue
            spot, future = "spot:"+c, c
            a, b = rows[spot].open, rows[future].open
            if not (0 < a < np.inf and 0 < b < np.inf):
                continue
            equity = min(self.nav[-1], self.cash)
            used = sum(p.qty_l*rows[p.long].open+p.qty_s*rows[p.short].open for p in self.positions)
            probe = c in self.probe
            cap = min(equity*(.01 if probe else .02), (.2*equity-used)/2)
            q = min(qty, cap/max(a, b))
            if q*min(a, b) < 10:
                continue
            self.positions.append(Pair(t, spot, c, a, b, q, q, equity, 0., probe))
            self.meta[c] = (parent, True)
            self.decisions.append((t, "carry", spot, c, "fill"))
            del self.waiting[c]
            self.max_used = max(self.max_used, (used+q*(a+b))/equity)
            self.max_pairs = max(self.max_pairs, len(self.positions))
        n = len(self.positions)
        super().enter(rows, offers, t)
        for p in self.positions[n:]:
            self.meta[p.short] = (stamp(t), False)

    def exit_signal(self, p, rows, t, net):
        reason = super().exit_signal(p, rows, t, net)
        if reason or self.phase == "Hold":
            return reason
        if hasattr(p, "trigger"):
            return "discount"
        basis = rows[p.short].close/rows[p.long].close-1
        hit = basis <= -(2*self.bp+15)/10000 and net > 0
        p.streak = getattr(p, "streak", 0)+1 if hit else 0
        if p.streak >= (2 if self.phase == "Confirm" else 1):
            p.trigger = t+STEP
            self.meta[p.short] += (stamp(p.trigger), basis, net)
        return ""

    def replay(self, t, rows, trend, tickets, closing, boundary):
        old = len(self.log)
        super().replay(t, rows, trend, tickets, closing, boundary)
        for x in self.log[old:]:
            c = x["short"]
            parent, reopened, *trigger = self.meta.pop(c)
            x.update(parent=parent, reopened=reopened)
            if trigger:
                x.update(trigger=trigger[0], basis=trigger[1], signal_net=trigger[2])
            if x["reason"] == "discount" and self.phase in ("Cycle", "Confirm"):
                self.waiting[c] = (x["qty_l"], parent, t+STEP, False)
        for c, (qty, parent, earliest, _) in list(self.waiting.items()):
            if c in closing:
                del self.waiting[c]
            elif t >= earliest:
                s = rows["spot:"+c].close
                ready = s > 0 and abs(rows[c].close/s-1) <= .001
                self.waiting[c] = (qty, parent, earliest, ready)


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES, maker_credit=np.where(g.reopened, 0., .0008))
    for _, group in g.groupby(["short", "parent"]):
        if group.iloc[0].reopened or group.qty_l.diff().gt(1e-9).any():
            raise ValueError("increased position")
        if len(group) > 1 and not group.reason.iloc[:-1].eq("discount").all():
            raise ValueError("invalid reentry")
    take = g[g.reason == "discount"]
    if len(take) and (not (take.end.map(ms)-take.trigger.map(ms)).eq(STEP).all()
                      or not take.signal_net.gt(0).all()
                      or take.basis.gt(-(2*r.bp+15)/10000+1e-12).any()):
        raise ValueError("discount timing")


def review(out):
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    s = pd.read_csv(out/"summary.csv").query("bp == 20")
    keys = ["ret", "cost", "dd", "trades", "stops", "best72", "min72"]
    control = s[s.phase == "38"].set_index("period")
    hold = s[s.phase == "Hold"].set_index("period")
    np.testing.assert_allclose(control[keys], hold.loc[control.index, keys], atol=1e-8)
    j = pd.read_csv(out/"journal.csv")
    j.groupby(["period", "phase", "bp", "short", "parent"]).agg(
        fills=("net", "size"), gross=("gross", "sum"), funding=("funding", "sum"),
        cost=("cost", "sum"), net=("net", "sum")).to_csv(out/"cycles.csv")


if __name__ == "__main__":
    main(DEST, MODES, Discount)
    review(Path("../Phase83"))
