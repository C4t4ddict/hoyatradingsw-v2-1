"""BTC perpetual 15-minute closed bars, chronological UTC milliseconds."""
import math
from statistics import mean, pstdev

BAR = 900_000


def signal(rows, now):
    end = now // BAR * BAR
    if len(rows) < 96:
        raise ValueError("insufficient bars")
    bars = rows[-96:]
    for i, (ts, o, h, low, c, v) in enumerate(bars):
        if (ts != end - (96-i)*BAR or not all(map(math.isfinite, (o, h, low, c, v)))
                or not 0 < low <= min(o, c) <= max(o, c) <= h or v <= 0):
            raise ValueError("invalid or stale bars")
    closes = [r[4] for r in bars]
    price = closes[-1]
    atr = mean(max(h-low, abs(h-prev), abs(low-prev))
               for (_, _, h, low, _, _), prev in zip(bars[-14:], closes[-15:-1]))
    drift = mean(closes[-16:])/mean(closes[-96:]) - 1
    mid = mean(closes[-26:-2])
    sd = pstdev(closes[-26:-2])
    shock = max(bars[-1][2]-bars[-1][3], abs(price-closes[-2])) / price
    side = 0
    if shock >= .015 or atr / price >= .009:
        regime = "shock"
    elif abs(drift) >= .006:
        regime = "up" if drift > 0 else "down"
    else:
        regime = "range"
        if sd and closes[-2] < mid - 1.8*sd and closes[-2] < price < mid:
            side = 1
        elif sd and closes[-2] > mid + 1.8*sd and closes[-2] > price > mid:
            side = -1
    return dict(history=bars, bar=end, regime=regime, side=side, close=price, mid=mid, atr=atr)


def regime_entry(s, target_pct=10, reversal=False):
    """Confirmed pullback reversal in trend, existing band re-entry in range."""
    if target_pct not in (5, 10):
        raise ValueError("unsupported margin target")
    side = s["side"] if s["regime"] == "range" else 0
    if s["regime"] in ("up", "down"):
        trend = 1 if s["regime"] == "up" else -1
        closes = [r[4] for r in s["history"][-16:]]
        a, b, c = closes[-3:]
        if (trend*(a-b) > 0 and trend*(c-b) > 0 and trend*(c-mean(closes)) > 0):
            side = trend
    return dict(s, side=side, maker=True, target_pct=target_pct, reversal=reversal)
