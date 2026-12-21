"""Reconcile the exported 72h results using realized cash and raw NAV."""
import csv
from collections import Counter, defaultdict
from math import isclose

import numpy as np

from research.universe72 import ROOT
from research.split_export import save


def read(name, root=ROOT):
    with (root/(name+".csv")).open(encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def audit(root=ROOT):
    cash = defaultdict(lambda:3000.)
    counts,stops = Counter(),Counter()
    coins = defaultdict(list)
    for x in read("journal",root):
        key = x["period"],x["strategy"]
        counts[key] += 1
        stops[key] += x["reason"]=="stop"
        pnl = float(x["gross"])-sum(float(x[j]) for j in ("entry_fee","exit_fee","slip","funding"))
        cash[key] += pnl
        if abs(pnl-float(x["pnl"]))>1e-7 or abs(cash[key]-float(x["cash"]))>1e-6:
            raise ValueError("invalid journal")
        coins[key+(x["coin"],)].append(pnl)
    for x in read("summary",root):
        key = x["period"],x["strategy"]
        nav = np.load(root/("_".join(key)+".npy"),allow_pickle=False)
        if (abs(cash[key]-nav[-1])>1e-6 or counts[key]!=int(x["trades"])
                or stops[key]!=int(x["stops"])):
            raise ValueError("ledger totals")
        hits = sum(100*(b/a-1)>=5 for a,b in zip(nav,nav[288:]))
        if (hits!=int(x["hits"]) or len(nav)-288!=int(x["windows"])
                or not isclose(100*(cash[key]/3000-1),float(x["ret"]),abs_tol=1e-6)):
            raise ValueError("equity mismatch")
    save(root/"coins.csv",[dict(period=k[0],strategy=k[1],coin=k[2],trades=len(v),
                                net_pnl=sum(v)) for k,v in coins.items()])
    print(sum(counts.values()),"positions reconciled")


def rolling_csv(period,begin,root=ROOT):
    names = [x["strategy"] for x in read("summary",root) if x["period"]==period]
    series = []
    for name in names:
        nav = np.load(root/f"{period}_{name}.npy",allow_pickle=False)
        series.append(100*(nav[288:]/nav[:-288]-1))
    from research.regime_journal import stamp
    with (root/f"rolling_{period}.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["end_kst",*names])
        for i,row in enumerate(zip(*series,strict=True),288):
            writer.writerow([stamp(begin+i*900000),*(f"{v:.7f}" for v in row)])


if __name__=="__main__":
    audit()
    rolling_csv("3Y",1693526400000)
    rolling_csv("91D",1789570800000)
