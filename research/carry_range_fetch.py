"""Read-only public futures bars for the final incomplete UTC date."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

from research.futures_universe import API, END, DAY
from research.universe72 import ROOT, history

START = END//DAY*DAY
HOUR = 3600000
PATH = ROOT/"carry/p55/final"


def download(c):
    out = PATH/(c+".json")
    if out.exists():
        return
    for attempt in range(3):
        try:
            r = requests.get(API+"klines", params=dict(symbol=c+"USDT", interval="1h",
                            startTime=START, endTime=END-1, limit=15), timeout=12)
            if r.status_code in (418, 429):
                raise RuntimeError("exchange rate limit")
            r.raise_for_status()
            rows = [[x[0], float(x[2]), float(x[3]), float(x[7])] for x in r.json()]
            out.write_text(json.dumps(rows, allow_nan=False))
            return
        except (ValueError, requests.RequestException) as exc:
            if attempt == 2:
                print(c, str(exc)[:80], flush=True)
            time.sleep(1+attempt)


if __name__ == "__main__":
    PATH.mkdir(parents=True, exist_ok=True)
    names = history()
    print(datetime.fromtimestamp(START/1000, timezone.utc), len(names), flush=True)
    with ThreadPoolExecutor(5) as pool:
        work = []
        for c in names:
            if not (PATH/(c+".json")).exists():
                work.append(pool.submit(download, c))
                time.sleep(.13)
            for f in work[-12:]:
                if f.done():
                    f.result()
        for f in work:
            f.result()
