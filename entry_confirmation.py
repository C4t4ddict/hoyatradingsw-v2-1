"""Optional Phase 8 screen. It never modifies exits or pending orders."""
import math
from statistics import median

import requests

from timeframe_entry import HISTORY, context, forecast

FIVE = 300_000


def confirmation(rows, five, end, side, funding):
    result = context(rows, end, side)
    ts, o, high, low, close = five
    if (ts != end-FIVE or not all(map(math.isfinite, (o,high,low,close)))
            or not 0 < low <= min(o,close) <= max(o,close) <= high
            or close != rows[-1][4] or funding is None or not math.isfinite(funding)):
        raise ValueError("invalid confirmation inputs")
    ratio = rows[-1][5]/median(x[5] for x in rows[-25:-1])
    direction = side*(close-o) > 0
    liquid = .5 <= ratio <= 3
    affordable = side*funding < .0005
    result.update(volume_ratio=ratio, five_ok=direction, volume_ok=liquid,
                  funding_ok=affordable, confirmed=result["trend_ok"] and direction
                  and liquid and affordable)
    result.update(forecast(rows, side))
    result["allowed"] = result["confirmed"] and result["path_ok"]
    return result


def screen(s, demo=False, stage="full"):
    flag = {"trend":"trend_ok","confirm":"confirmed","full":"allowed"}[stage]
    base = "https://fapi.binance.com"
    if demo:
        from demo_exchange import HOST
        base = HOST

    def fetch(interval, limit):
        response = requests.get(base+"/fapi/v1/klines", timeout=3, params=dict(
            symbol="BTCUSDT", endTime=s["bar"]-1, interval=interval, limit=limit))
        response.raise_for_status()
        return response.json()

    try:
        rows = [[int(r[0]), *map(float,r[1:6])] for r in fetch("15m", HISTORY)]

        if rows[-96:] != s["history"]:
            raise ValueError("context changed")
        if stage == "trend":
            result = context(rows, s["bar"], s["side"])
        else:
            bar = fetch("5m",1)[0]
            five = [int(bar[0]), *map(float,bar[1:5])]
            result = confirmation(rows, five, s["bar"], s["side"], s.get("entry_funding"))
    except (requests.RequestException, ValueError, IndexError, TypeError, KeyError):
        result = dict(confirmed=False, allowed=False, unavailable=True)
    result.update(stage=stage, accepted=bool(result.get(flag)))
    return dict(s, side=s["side"] if result["accepted"] else 0,
                confirmation=dict(result, bar=s["bar"]))
