"""Public futures metrics for only the 96 fixed order dates."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from research.carry_depth import download, schedule
from research.carry_replay import OUT

METRICS = OUT/"metrics"


def path(c, t):
    day = pd.Timestamp(t, unit="ms").date()
    name = f"{c}USDT-metrics-{day}.zip"
    return METRICS/name, f"https://data.binance.vision/data/futures/um/daily/metrics/{c}USDT/{name}"


if __name__ == "__main__":
    METRICS.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(download, [path(r.coin, r.ms) for r in schedule().itertuples()]))
