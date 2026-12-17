"""Fetch public 5m history aligned to the existing three-month sample."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def fetch(coin):
    root = Path("data/quarter")
    series = json.loads((root/f"{coin}.json").read_bytes())["klines"][96:]
    start, end = series[0][0], series[-1][0]+900000
    rows = []
    with requests.Session() as api:
        api.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503])))
        for t in range(start, end, 300000*1000):
            r = api.get("https://fapi.binance.com/fapi/v1/klines", timeout=20,
                        params=dict(symbol=coin+"USDT", interval="5m", startTime=t,
                                    endTime=end-1, limit=1000))
            r.raise_for_status()
            rows.extend([[int(x[0]), *map(float, x[1:5])] for x in r.json()])
    assert [x[0] for x in rows] == list(range(start, end, 300000))
    (root/f"{coin}.5m.json").write_text(json.dumps(rows))
    print(coin, len(rows), flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch, ["BTC", "XRP", "ETH"]))
