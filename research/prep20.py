"""Convert complete exchange months to a compact replay feed."""
import csv
import io
import json
from zipfile import ZipFile
from research.archive14 import ROOT
from research.fetch20 import EXTRA as SYMBOLS, months
from research.prep14 import generate as convert

END = 1797433200000


def rows(coin,kind):
    for m in months+([f"2026-12-{i:02}" for i in range(1,17)] if kind=="bars" else []):
        with ZipFile(ROOT/f"{coin}-{m}-{kind}.zip") as z, z.open(z.namelist()[0]) as f:
            for r in csv.reader(io.TextIOWrapper(f)):
                if r[0].isdigit():
                    if kind=="bars" and int(r[0])>=END:
                        return
                    yield r


    if kind=="fees":
        for fee in json.loads((ROOT/f"{coin}-dec.json").read_text()):
            yield [fee["fundingTime"],None,fee["fundingRate"]]


def generate(coin):
    convert(coin,source=rows,until=END)


if __name__=="__main__":
    from multiprocessing import Pool
    with Pool(3) as pool:
        pool.map(generate,SYMBOLS)
