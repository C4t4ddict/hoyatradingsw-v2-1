"""Phase 64: compare opposing responses to relative 8h funding changes."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p64"
MODES = ("Follow", "Fade")
SPAN = 8*HOUR


class Shock(Pairs):
    size = .0035
    equal_units = False

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= SPAN else ""


def changes(frame):
    if not np.all(np.diff(frame.index) == STEP):
        raise ValueError("missing bar")
    n = SPAN//STEP
    r = frame.rate.where(frame.fresh & frame.close.gt(0) & frame.volume.gt(0))
    observed = r.fillna(0).ne(0).rolling(n).sum().gt(0)
    return r.rolling(n).sum().where(observed).diff(n)


def offer(delta):
    rel = (delta.drop("BTC")-delta["BTC"]).dropna().sort_index()
    if rel.empty or rel.abs().max() < .001:
        return []
    coin = rel.abs().idxmax()
    v = rel[coin]
    return [(abs(v), coin, "BTC") if v > 0 else (-v, "BTC", coin)]


def check(g, r):
    cap = g.before*Shock.size*np.where(g.probe, .5, 1.)
    if (g.qty_l*g.long_entry > cap+1e-8).any():
        raise ValueError("size")
    hours = (pd.to_datetime(g.end)-pd.to_datetime(g.start)).dt.total_seconds()/3600
    if not (hours.gt(0) & hours.le(8)).all():
        raise ValueError("holding time")


def run(out):
    names = manifest()
    results, signals = [], []
    for period, start, stop in PERIODS:
        books = [Shock(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            frames = {c: market(c, m, end) for c in names[m]}
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            delta = pd.DataFrame({c: changes(f) for c, f in frames.items()})
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                follow = []
                if t % SPAN == STEP and t+SPAN <= end:
                    follow = offer(delta.loc[t-STEP])
                    for score, long, short in follow:
                        signals.append(dict(period=period, start=stamp(t), score=score,
                                            follow_long=long, follow_short=short))
                fade = [(score, s, l) for score, l, s in follow]
                for b in books:
                    b.step(rows, follow if b.phase == "Follow" else fade, t,
                           frames.keys() if t+STEP == end else ())
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    audit(out, DEST, MODES, check=check)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    pd.DataFrame(signals).to_csv(out/"signals.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase64"))
