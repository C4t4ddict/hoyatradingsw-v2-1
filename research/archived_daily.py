"""Daily data fallback for symbols no longer served by REST."""
import csv
import io
import json
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

import requests

from research.futures_universe import ROOT


def restore(symbol):
    path = ROOT/f"{symbol}.json"
    if path.exists() and json.loads(path.read_text()):
        return
    prefix = f"data/futures/um/monthly/klines/{symbol}/1d/"
    r = requests.get("https://s3-ap-northeast-1.amazonaws.com/data.binance.vision",
                     params={"prefix":prefix},timeout=30)
    r.raise_for_status()
    output = []
    for x in ET.fromstring(r.content).findall("{*}Contents/{*}Key"):
        if not x.text.startswith(prefix) or not x.text.endswith(".zip"):
            continue
        if not "2023-08"<=x.text[-11:-4]<="2026-11":
            continue
        res = requests.get("https://data.binance.vision/"+x.text,timeout=30)
        res.raise_for_status()
        with ZipFile(io.BytesIO(res.content)) as z, z.open(z.namelist()[0]) as f:
            for row in csv.reader(io.TextIOWrapper(f)):
                if row[0].isdigit() and float(row[3])>0:
                    output.append([int(row[0]),float(row[7]),float(row[2])/float(row[3])-1])
    path.write_text(json.dumps(output))
    print(symbol,len(output),flush=True)


if __name__=="__main__":
    missing = set(json.loads((ROOT/"symbols.json").read_text()))
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(restore,sorted(missing)))
