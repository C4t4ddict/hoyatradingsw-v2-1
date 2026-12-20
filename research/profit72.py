"""Set a net margin-ROI trigger at entry, without changing position size."""
from math import isfinite


def trigger(atr):
    if not isfinite(atr) or atr<=0:
        raise ValueError("invalid prior ATR")
    return min(10.,max(2.,900*atr))
