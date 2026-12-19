"""Additional symbols, same Binance public archive and recent cutoff."""
from concurrent.futures import ThreadPoolExecutor
import io
from zipfile import ZipFile

import requests

from research.archive14 import MONTHS, ROOT, download

EXTRA = ("SOL","BNB","LINK","ADA","DOGE")
months = MONTHS+["2026-09","2026-10","2026-11"]


def fetch(item):
    coin, month, kind = item
    if month in months:
        return download(item)
    symbol = coin+"USDT"
    if kind=="fees":
        path = ROOT/f"{coin}-dec.json"
        if not path.exists():
            response = requests.get("https://fapi.binance.com/fapi/v1/fundingRate",
                                    params=dict(symbol=symbol,startTime=1796083200000,
                                                endTime=1797523200000,limit=200),timeout=25)
            response.raise_for_status()
            if len(response.json())<=42:
                raise ValueError("missing December funding")
            path.write_text(response.text)
    else:
        path = ROOT/f"{coin}-{month}-bars.zip"
        if not path.exists():
            url = f"https://data.binance.vision/data/futures/um/daily/klines/{symbol}/5m/{symbol}-5m-{month}.zip"
            response = requests.get(url,timeout=25)
            response.raise_for_status()
            if ZipFile(io.BytesIO(response.content)).testzip() is not None:
                raise ValueError("invalid archive")
            path.write_bytes(response.content)


if __name__=="__main__":
    ROOT.mkdir(exist_ok=True,parents=True)
    keys = [(c,m,k) for c in EXTRA for m in months for k in ("bars","fees")]
    keys += [(c,f"2026-12-{i:02}","bars") for c in EXTRA for i in range(1,17)]
    keys += [(c,"dec","fees") for c in EXTRA]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(fetch,keys))
