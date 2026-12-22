"""Download only public depth and one-minute files for the fixed Phase 23 order schedule."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from research.carry_replay import OUT

CACHE = OUT/"depth"


def schedule():
    j = pd.read_csv(OUT/"journal.csv")
    s = j.query("phase==23 and bp==20")[["period", "coin", "start"]].copy()
    s["ms"] = pd.to_datetime(s.start).dt.tz_localize("Asia/Seoul").map(lambda t: t.value//10**6)
    if s.empty or s.duplicated().any():
        raise ValueError("missing or duplicate Phase 23 signals")
    return s.sort_values(["ms", "coin"])


def files(c, t):
    d = pd.Timestamp(t, unit="ms").date()
    for market, kind in [("futures/um", "bookDepth"), ("futures/um", "klines"), ("spot", "klines")]:
        stem = "bookDepth" if kind == "bookDepth" else "1m"
        name = f"{c}USDT-{stem}-{d}.zip"
        folder = f"{kind}/{c}USDT" + ("/1m" if kind == "klines" else "")
        yield CACHE/(market.split("/")[0]+name), f"https://data.binance.vision/data/{market}/daily/{folder}/{name}"


def download(pair):
    from io import BytesIO
    from zipfile import ZipFile
    import requests
    from requests.adapters import HTTPAdapter
    path, url = pair
    if path.exists():
        return
    with requests.Session() as client:
        client.mount("https://", HTTPAdapter(max_retries=3))
        res = client.get(url, timeout=25)
        if res.status_code == 404:
            print(path.name, "not archived", flush=True)
            return
        res.raise_for_status()
        if ZipFile(BytesIO(res.content)).testzip():
            raise ValueError(url)
        path.write_bytes(res.content)


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(download, [a for r in schedule().itertuples() for a in files(r.coin, r.ms)]))
