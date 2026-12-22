"""Public Bybit data, no API keys or orders. UTC milliseconds."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path("data/venue")
START = 1690848000000
END = 1797433200000
COINS = ("BTC", "ETH", "SOL", "XRP")


def fetch(item):
    coin, name = item
    funding = name == "funding/history"
    step = 3600000
    cursor = END
    data = {}
    while cursor > START:
        path = ROOT/f"{coin}-{name.split('/')[-1]}-{cursor}.json"
        if not path.exists():
            params = dict(category="linear", symbol=coin+"USDT")
            if funding:
                params.update(endTime=cursor-1, limit=200)
            else:
                params.update(interval=60, end=cursor-1, limit=1000)
            for i in range(5):
                try:
                    r = requests.get("https://api.bybit.com/v5/market/"+name, params=params, timeout=25)
                    r.raise_for_status()
                    payload = r.json()
                    if payload["retCode"] != 0 or not payload["result"]["list"]:
                        raise ValueError(str(payload)[:160])
                    rows = payload["result"]["list"]
                    path.write_text(json.dumps(rows))
                    break
                except (ValueError, requests.RequestException):
                    if i == 4:
                        raise
                    time.sleep(2**i)
        rows = json.loads(path.read_text())
        for row in rows:
            t = int(row["fundingRateTimestamp"] if funding else row[0])
            if t >= cursor or t in data:
                raise ValueError((coin, name, t, cursor))
            data[t] = float(row["fundingRate"]) if funding else list(map(float, row[1:5]))
        cursor = min(data)
    if not funding and not all(t in data for t in range(START, END, step)):
        raise ValueError((coin, name, "gap"))
    (ROOT/f"{coin}-{name.split('/')[-1]}.json").write_text(json.dumps(data))
    print(coin, name, len(data), flush=True)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, [(c, k) for k in ("funding/history", "mark-price-kline", "kline") for c in COINS]))
