"""Download closed Binance spot bars and settled BTC funding, UTC milliseconds."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BAR = 14_400_000
START = 1609459200000
CACHE = Path("data/spot-replay.json")


def fetch(symbol, end):
    funding = symbol == "funding"
    url = ("https://fapi.binance.com/fapi/v1/fundingRate" if funding else
           "https://data-api.binance.vision/api/v3/klines")
    params = dict(symbol="BTCUSDT" if funding else symbol.replace("/", ""), limit=1000)
    if not funding:
        params["interval"] = "4h"
    cursor = START
    rows = []
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1,
                                                               status_forcelist=[429, 502, 503, 504])))
        while cursor < end:
            response = session.get(url, params=dict(params, startTime=cursor, endTime=end-1), timeout=30)
            response.raise_for_status()
            batch = response.json()
            if not batch:
                break
            for item in batch:
                row = ([int(item["fundingTime"]), float(item["fundingRate"])] if funding else
                       [int(item[0]), *map(float, item[1:6])])
                if not cursor <= row[0] < end:
                    raise ValueError((symbol, cursor, row[0]))
                cursor = row[0] + (1 if funding else BAR)
                rows.append(row)
            if len(batch) < 1000:
                break
    if not funding and len(rows) != (end - START) // BAR:
        raise ValueError((symbol, len(rows), end))
    print(symbol, len(rows), flush=True)
    return rows


def download():
    end = int(time.time()*1000) // BAR * BAR
    keys = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "funding"]
    with ThreadPoolExecutor(4) as pool:
        data = dict(zip(keys, pool.map(lambda key: fetch(key, end), keys)))
    CACHE.parent.mkdir(exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(end=end, **data), allow_nan=False))
    tmp.replace(CACHE)


if __name__ == "__main__":
    download()
