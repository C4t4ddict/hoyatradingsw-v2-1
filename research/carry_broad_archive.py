"""Public monthly archives for a retrospective capacity test only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
from zipfile import ZipFile

import requests

from research.carry_perp_universe import manifest
from research.universe72 import DAY, epoch, history

MONTH = "2026-08"
START = epoch(MONTH)
DEST = Path("data/target72/carry/p63")
URL = "https://data.binance.vision/data/futures/um/monthly/"


def candidates():
    return sorted(c for c, h in history().items() if c not in manifest()[MONTH]
                  and any(h.get(t, (0, 0))[0] > 0 for t in range(START, START+31*DAY, DAY)))


def fetch(c):
    symbol = c+"USDT"
    for tag, folder in (("1h", "klines/"+symbol+"/1h"), ("fundingRate", "fundingRate/"+symbol)):
        name = f"{symbol}-{tag}-{MONTH}.zip"
        path = DEST/name
        if path.exists():
            continue
        for n in range(3):
            try:
                r = requests.get(URL+folder+"/"+name, timeout=20)
                if r.status_code in (418, 429):
                    raise RuntimeError("rate limit")
                r.raise_for_status()
                tmp = path.with_suffix(".part")
                tmp.write_bytes(r.content)
                with ZipFile(tmp) as z:
                    if z.testzip() is not None:
                        raise ValueError(name)
                tmp.replace(path)
                break
            except requests.RequestException as e:
                time.sleep(1+n)
                if n == 2:
                    print(name, e, flush=True)


if __name__ == "__main__":
    DEST.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        for i, _ in enumerate(pool.map(fetch, candidates()), 1):
            if i % 50 == 0:
                print(i, flush=True)
