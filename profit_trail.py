"""All thresholds are percentage points on initial margin, net of costs."""
from math import isfinite

from compound_sizing import COST, target_price
from maker_entry import MAKER_COST


def net_roi(entry, side, leverage, price, funding_ratio=0.):
    ratio = price / entry
    return 100 * leverage * (side*(ratio-1) - MAKER_COST - COST*ratio - funding_ratio)


def advance(p, price, funding_ratio=0., *, threshold=10.):
    """Arm without exiting on first touch. A later observation may trigger."""
    if not isfinite(threshold) or not 2 <= threshold <= 10:
        raise ValueError("invalid activation threshold")
    gap = p["trail_gap"]
    if not isfinite(gap) or gap <= 0:
        raise ValueError("invalid trailing gap")
    entry, side, leverage = p["entry"], p["side"], p["leverage"]
    roi = net_roi(entry, side, leverage, price, funding_ratio)
    if not isfinite(roi):
        raise ValueError("invalid return")
    previous = p.get("peak_roi")
    if previous is None and roi < threshold-1e-9:
        return False
    peak = max(threshold, roi, previous or 0.)
    floor = max(threshold, peak-gap)
    p.update(peak_roi=peak, floor_roi=floor,
             trail_price=target_price(entry, side, leverage, floor, funding_ratio))
    return previous is not None and roi <= floor+1e-9
