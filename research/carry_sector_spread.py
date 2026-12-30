"""Compare frozen baskets with a same-size deterministic regrouping."""
from pathlib import Path
from shutil import copyfile
from statistics import median

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_funding_shock import Shock, check
from research.carry_pairs import save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_sector import BASKETS, BLOCK, candles
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p66"
MODES = ("Sector", "SectorShare", "Control", "ControlShare")


class Rotation(Shock):
    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= BLOCK else ""


def regroup(groups):
    coins = sorted(groups[0] | groups[1])
    ordered = coins[::2]+coins[1::2]
    n = len(groups[0])
    return set(ordered[:n]), set(ordered[n:])


def signals(move, past, now):
    valid = {c for c in move.keys() if past[c] >= 1e7 and now[c] > 0 and
             np.isfinite([move[c], past[c], now[c]]).all()}
    groups = [g & valid for g in BASKETS]
    if min(map(len, groups)) < 2:
        return {}
    result = {}
    for mode, pair in (("Sector", groups), ("Control", regroup(groups))):
        a, b = [sorted(g, key=lambda c: (-past[c], c)) for g in pair]
        spread = median(move[c] for c in a)-median(move[c] for c in b)
        if abs(spread) < .01:
            continue
        long, short = (a, b) if spread > 0 else (b, a)

        def share(vol):
            return sum(vol[c] for c in long)/sum(vol[c] for c in long+short)

        old, new = share(past), share(now)
        orders = [(abs(spread), l, s) for l, s in zip(long[:2], short[:2])]
        result[mode] = (orders, old, new, spread)
        if new > old:
            result[mode+"Share"] = result[mode]
    return result


def schedule(frames):
    bars = {}
    for c, f in frames.items():
        if f.index[0] % BLOCK or not np.all(np.diff(f.index) == STEP):
            raise ValueError("bar alignment")
        bars[c] = candles(f.where(f.open.gt(0) & f.close.gt(0) & f.volume.gt(0), axis=0))
    move = pd.DataFrame({c: v.move for c, v in bars.items()})
    now = pd.DataFrame({c: v.turn for c, v in bars.items()})
    past = now.shift().rolling(6).sum()
    return {(i+1)*BLOCK: signals(move.loc[i], past.loc[i], now.loc[i]) for i in now.index[6:]}


def verify(g, r):
    check(g, r)
    duration = (pd.to_datetime(g.end)-pd.to_datetime(g.start)).dt.total_seconds()
    if duration.gt(BLOCK/1000).any() or g.groupby("start").size().max() > 2:
        raise ValueError("rotation limit")


def run(out):
    names = manifest()
    results, log = [], []
    for period, start, stop in PERIODS:
        books = [Rotation(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            frames = {c: market(c, m, end) for c in names[m] if any(c in g for g in BASKETS)}
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            events = schedule(frames)
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                event = events.get(t, {}) if t+BLOCK <= end else {}
                for mode, (offers, old, new, spread) in event.items():
                    for score, l, s in offers:
                        log.append(dict(period=period, phase=mode, start=stamp(t), long=l, short=s,
                                        spread=spread, past_share=old, current_share=new))
                for b in books:
                    offers = event[b.phase][0] if b.phase in event else ()
                    b.step(rows, offers, t, frames.keys() if t+STEP == end else ())
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    audit(out, DEST, MODES, check=verify)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    offers = pd.DataFrame(log)
    trades = pd.read_csv(out/"journal.csv")
    keys = ["period", "phase", "start", "long", "short"]
    if trades.merge(offers, on=keys, validate="many_to_one").shape[0] != len(trades):
        raise ValueError("order absent from signals")
    offers.to_csv(out/"signals.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase66"))
