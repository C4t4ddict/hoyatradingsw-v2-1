"""Fixed-slot ex-post diagnostics, isolated from causal trading decisions."""
import numpy as np

from research.carry_pairs import HOUR
from research.carry_feed import STEP


def best_legs(opening, close, rate, fee=.001):
    """Independent best exits. Drop any adverse leg and ignore pairing constraints."""
    valid = np.isfinite(opening) & (opening > 0) & np.isfinite(close) & (close > 0) & np.isfinite(rate)
    usable = np.logical_and.accumulate(valid, axis=0)
    entry = np.where(valid[0], opening[0], 1.)
    funding = np.zeros_like(close, dtype=float)
    funding[1:] = np.cumsum(opening[1:]*rate[1:], axis=0)
    pnl = (close-entry-funding)/entry
    cost = (1+close/entry)*fee

    def top(side):
        gains = np.where(usable, np.maximum(side*pnl-cost, 0.), 0.)
        return np.sort(gains.max(axis=0))[-4:].sum()

    return top(1)+top(-1)


def slots(frames, begin, end, start):
    markets = [f.loc[begin:end-1] for f in frames.values()]
    prices = [np.column_stack([f[k].to_numpy() for f in markets]) for k in ("open", "close", "rate")]
    for hours in (1, 4, 12):
        width = hours*HOUR
        for t in range(begin+(start-begin) % width, end, width):
            cut = slice((t-begin)//STEP, (min(t+width, end)-begin)//STEP)
            yield hours, t, best_legs(*(x[cut] for x in prices))
