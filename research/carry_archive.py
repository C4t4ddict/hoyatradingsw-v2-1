"""Public spot and mark archives for the monthly universe72 manifest."""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from research.universe72 import ROOT

SPOT = Path("data/spot72")
MARK = Path("data/mark72")


def parts(month):
    return [f"{month}-{d:02}" for d in range(1, 17)] if month == "2026-12" else [month]


def fetch(job):
    coin, date, interval, spot = job
    name = f"{coin}USDT-{interval}-{date}.zip"
    path = (SPOT if spot else MARK)/name
    if path.exists():
        return
    kind = "monthly" if len(date) == 7 else "daily"
    folder = f"spot/{kind}/klines" if spot else f"futures/um/{kind}/markPriceKlines"
    url = f"https://data.binance.vision/data/{folder}/{coin}USDT/{interval}/{name}"
    with requests.Session() as client:
        client.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1,
                                                               status_forcelist=[429, 500, 503])))
        response = client.get(url, timeout=30)
        if response.status_code == 404:
            print("absent", name, flush=True)
            return
        response.raise_for_status()
        if ZipFile(io.BytesIO(response.content)).testzip() is not None:
            raise ValueError(name)
        path.write_bytes(response.content)


if __name__ == "__main__":
    SPOT.mkdir(exist_ok=True)
    MARK.mkdir(exist_ok=True)
    jobs = []
    for m, coins in json.loads((ROOT/"monthly.json").read_text()).items():
        for c in coins:
            if c[0].isdigit():
                continue
            for t in parts(m):
                jobs.extend([(c, t, "5m", True), (c, t, "5m", False)])
            for day in ["2023-11-10", "2026-06-29"]:
                if day.startswith(m):
                    jobs.append((c, day, "1m", False))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, jobs))
