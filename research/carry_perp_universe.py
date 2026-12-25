"""Point-in-time perpetual universe and verified mark prices for missing archives."""
import json

import numpy as np
import pandas as pd

from research.carry_archive import MARK, parts, fetch
from research.carry_replay import OUT, ROOT, MONTHS, STEP, epoch
from research.carry_venues import binance

DEST = OUT/"p44"


def manifest():
    m = json.loads((ROOT/"monthly.json").read_text())
    if set(m) != set(MONTHS) or any(len(coins) != 20 or len(set(coins)) != 20 for coins in m.values()):
        raise ValueError("expected twenty distinct contracts per month")
    return m


def retrieve(coin, month, end, public):
    start = epoch(month)
    cursor = start
    out = []
    while cursor < end:
        stop = min(cursor+1000*STEP, end)
        rows = public("markPriceKlines", symbol=coin+"USDT", interval="5m", startTime=cursor,
                      endTime=stop-1, limit=1000)
        if [int(r[0]) for r in rows] != list(range(cursor, stop, STEP)):
            raise ValueError((coin, cursor, "mark gap"))
        out.extend((int(r[0]), float(r[2]), float(r[3])) for r in rows)
        cursor = stop
    x = pd.DataFrame(out, columns=["t", "high", "low"]).set_index("t")
    if not np.isfinite(x.values).all() or (x.low <= 0).any() or (x.high < x.low).any():
        raise ValueError("invalid mark")
    return x


def path(coin, month):
    return DEST/f"{coin}-{month}-mark.csv"


def market(coin, month, end):
    missing = any(not (MARK/f"{coin}USDT-5m-{d}.zip").exists() for d in parts(month))
    source = None
    if missing:
        source = pd.read_csv(path(coin, month), index_col="t")
        if not np.array_equal(source.index, np.arange(epoch(month), end, STEP)):
            raise ValueError("mark coverage")
    return binance(coin, month, end, mark_frame=source)


def fetch_missing():
    from functools import partial
    from research.carry_monitor import public, FUTURE
    from research.market72 import END
    DEST.mkdir(exist_ok=True)
    fetch(("1000PEPE", "2023-11-10", "1m", False))
    names = manifest()
    for i, month in enumerate(MONTHS):
        end = epoch(MONTHS[i+1]) if i+1 < len(MONTHS) else END
        for c in names[month]:
            if any(not (MARK/f"{c}USDT-5m-{d}.zip").exists() for d in parts(month)):
                target = path(c, month)
                if not target.exists():
                    frame = retrieve(c, month, end, partial(public, FUTURE))
                    frame.to_csv(target.with_suffix(".tmp"))
                    target.with_suffix(".tmp").replace(target)
                    print(c, month, len(frame))


if __name__ == "__main__":
    fetch_missing()
