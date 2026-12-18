"""Download monthly public futures data; never touch credentials."""
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path("data/walk14")
MONTHS = [f"{i//12}-{i%12+1:02d}" for i in range(2023*12+4,2026*12+8)]
SYMBOLS = ("BTC","XRP","ETH")


def download(key):
    coin, month, kind = key
    path = ROOT/f"{coin}-{month}-{kind}.zip"
    if path.exists():
        return
    symbol = coin+"USDT"
    folder = f"klines/{symbol}/5m/{symbol}-5m" if kind=="bars" else f"fundingRate/{symbol}/{symbol}-fundingRate"
    url = f"https://data.binance.vision/data/futures/um/monthly/{folder}-{month}.zip"
    with requests.Session() as session:
        session.mount("https://",HTTPAdapter(max_retries=Retry(total=3,backoff_factor=1,status_forcelist=[429,500,502,503])))
        response = session.get(url,timeout=30)
        response.raise_for_status()
        if ZipFile(io.BytesIO(response.content)).testzip() is not None:
            raise ValueError("invalid archive")
        path.write_bytes(response.content)


if __name__=="__main__":
    ROOT.mkdir(exist_ok=True,parents=True)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(download,[(c,m,k) for m in MONTHS for c in SYMBOLS for k in ("bars","fees")]))
