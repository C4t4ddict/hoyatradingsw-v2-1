"""Replay the first-hour relative move with a matched BTC hedge."""
from collections import namedtuple
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_early import DEST, PERIODS
from research.carry_early_feed import BARS, HOUR, STEP
from research.carry_pairs import Pairs, save
from research.regime_journal import stamp

MODES = {"Follow3": (1, 3), "Follow6": (1, 6), "Fade3": (-1, 3), "Fade6": (-1, 6)}
Row = namedtuple("Row", "open close volume high low rate fresh", defaults=[True])


class Early(Pairs):
    size = .005
    equal_units = False

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= MODES[self.phase][1]*HOUR else ""


def signal(a, b):
    return a[11, 1]/a[0, 0]-b[11, 1]/b[0, 0]


def legs(coin, move, phase):
    return (coin, "BTC") if move*MODES[phase][0] > 0 else ("BTC", coin)


def idle(books, gap):
    for b in books:
        if b.positions or gap < 0 or gap % STEP:
            raise ValueError("invalid idle interval")
        b.nav.extend([b.cash]*(gap//STEP))


def run(out):
    signals = pd.read_csv(DEST/"signals.csv", keep_default_na=False)
    results, directions = [], {}
    for period, start, stop in PERIODS:
        books = [Early(m, bp, STEP) for bp in (20, 30) for m in MODES]
        cursor = start
        for r in signals[signals.period == period].itertuples():
            data = {c: np.load(BARS/f"{c}-{r.t}.npz")["data"] for c in (r.coin, "BTC")}
            if any(x.shape != (84, 6) or (x[:13, 2] <= 0).any() for x in data.values()):
                raise ValueError(("incomplete trading day", r.coin, r.t))
            move = signal(data[r.coin], data["BTC"])
            entry = r.t+HOUR
            directions[stamp(entry)] = (r.coin, move)
            if abs(move) < .005:
                continue
            idle(books, entry-cursor)
            for i in range(12, 84):
                rows = {c: Row(*x[i]) for c, x in data.items()}
                for b in books:
                    orders = [(abs(move), *legs(r.coin, move, b.phase))] if i == 12 else []
                    count = len(b.log)
                    b.step(rows, orders, r.t+i*STEP)
                    if len(b.log) > count and any(x.volume <= 0 for x in rows.values()):
                        raise ValueError("exit without volume")
            cursor = r.t+7*HOUR
        idle(books, stop-cursor)
        results.extend((period, start, b) for b in books)
    save(results, DEST)

    def check(g, s):
        for trade in g.itertuples():
            coin, move = directions[trade.start]
            if abs(move) < .005 or legs(coin, move, s.phase) != (trade.long, trade.short):
                raise ValueError("entry mismatch")
            held = pd.Timestamp(trade.end)-pd.Timestamp(trade.start)
            if not pd.Timedelta(0) < held <= pd.Timedelta(hours=MODES[s.phase][1]):
                raise ValueError("holding duration")

    audit(out, DEST, MODES, check)
    signals["entry_kst"] = list(directions)
    signals["relative"] = [x[1] for x in directions.values()]
    signals.to_csv(out/"signals.csv", index=False)
    copyfile(DEST/"screen.csv", out/"screen.csv")


if __name__ == "__main__":
    run(Path("../Phase56"))
