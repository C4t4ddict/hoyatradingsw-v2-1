"""Public Binance futures daily metrics for retrospective inventory diagnostics."""
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from zipfile import ZipFile

import requests

from research.carry_broad_archive import candidates, MONTH, manifest
from research.carry_replay import OUT

CACHE = OUT/"p82"
DATES = ("2026-08-15", "2026-08-18")


def path(coin, date):
    return CACHE/f"{coin}USDT-metrics-{date}.zip"


def fetch(coin):
    for day in DATES:
        file = path(coin, day)
        if file.exists():
            continue
        url = f"https://data.binance.vision/data/futures/um/daily/metrics/{coin}USDT/{file.name}"
        for i in range(3):
            try:
                with requests.get(url, timeout=15) as r:
                    if r.status_code in (418, 429):
                        raise RuntimeError("rate limit")
                    if r.status_code == 404:
                        break
                    r.raise_for_status()
                    tmp = file.with_suffix(".part")
                    tmp.write_bytes(r.content)
                    with ZipFile(tmp) as z:
                        if len(z.namelist()) != 1 or z.testzip() is not None:
                            raise ValueError(file.name)
                    tmp.replace(file)
                    break
            except requests.RequestException:
                if i == 2:
                    print("missing", file.name, flush=True)
                sleep(i+1)


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        for i, _ in enumerate(pool.map(fetch, manifest()[MONTH]+candidates()), 1):
            if i % 50 == 0:
                print(i, flush=True)
