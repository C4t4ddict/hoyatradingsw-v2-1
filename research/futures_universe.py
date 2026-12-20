"""Discover archived USDT pairs as well as listed perpetuals; no signed requests."""
import json
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path("data/target72")
DAY = 86400000
END = 1797433200000
API = "https://fapi.binance.com/fapi/v1/"


def discover():
    ROOT.mkdir(parents=True, exist_ok=True)
    info = ROOT/"info.json"
    if not info.exists():
        response = requests.get(API+"exchangeInfo",timeout=25)
        response.raise_for_status()
        info.write_bytes(response.content)
    names = set()
    excluded = set()
    for row in json.loads(info.read_text())["symbols"]:
        symbol = row["symbol"]
        if symbol.endswith("USDT"):
            if row["underlyingType"]=="COIN" and row["contractType"]=="PERPETUAL":
                names.add(symbol)
            else:
                excluded.add(symbol)
    params = dict(delimiter="/",prefix="data/futures/um/monthly/klines/")
    while True:
        r = requests.get("https://s3-ap-northeast-1.amazonaws.com/data.binance.vision",
                         params=params,timeout=30)
        r.raise_for_status()
        xml = ET.fromstring(r.content)
        for item in xml.findall("{*}CommonPrefixes/{*}Prefix"):
            symbol = item.text.split("/")[-2]
            if symbol.endswith("USDT") and symbol.isalnum():
                names.add(symbol)
        if xml.findtext("{*}IsTruncated")!="true":
            break
        marker = xml.findtext("{*}NextMarker")
        if not marker or marker==params.get("marker"):
            raise ValueError("listing pagination")
        params["marker"] = marker
    return sorted(names-excluded)


def daily(symbol):
    path = ROOT/(symbol+".json")
    if path.exists():
        return
    try:
        r = requests.get(API+"klines",params=dict(symbol=symbol,interval="1d",
                         endTime=END-1,limit=1300),timeout=25)
        r.raise_for_status()
        rows = [[x[0],float(x[7]),float(x[2])/float(x[3])-1]
                for x in r.json() if x[0]+DAY<=END and float(x[3])>0]
        path.write_text(json.dumps(rows,allow_nan=False))
    except (ValueError,requests.RequestException) as exc:
        print(symbol,exc,flush=True)


if __name__=="__main__":
    symbols = discover()
    (ROOT/"symbols.json").write_text(json.dumps(symbols))
    print(len(symbols),flush=True)
    with ThreadPoolExecutor(8) as pool:
        jobs = []
        for name in symbols:
            if not (ROOT/(name+".json")).exists():
                jobs.append(pool.submit(daily,name))
                time.sleep(.29)
        for job in jobs:
            job.result()
