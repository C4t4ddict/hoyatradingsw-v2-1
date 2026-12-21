"""Replay Hour under alternate execution prices for fees, holding triggers fixed."""
import csv
import json
from collections import defaultdict
from math import isfinite

from research.execution_cost import Costs
from research.market72 import RECENT, END, market, variant
from research.multi_compound import portfolio
from research.split_export import save
from research.target72 import Results
from research.universe72 import ROOT, MONTHS, epoch, history

OUT = ROOT/"phase22"


def fees(bp):
    if not isfinite(bp) or bp<0:
        raise ValueError("invalid bp")
    return Costs(bp/6,5*bp/12,5*bp/12)


def fixed_limit(trades):
    gross = sum(float(t["gross"]) for t in trades)
    funding = sum(float(t["funding"]) for t in trades)
    friction = sum(float(t[k]) for t in trades for k in ("entry_fee","exit_fee","slip"))
    if friction<=0:
        raise ValueError("no positive observed cost")
    limit = 12*(gross-funding)/friction
    return dict(gross=gross,funding=funding,friction=friction,
                net=gross-funding-friction,limit_bp=limit,feasible=limit>=0)


def months():
    data = history()
    names = json.loads((ROOT/"monthly.json").read_text())
    for i,m in enumerate(MONTHS):
        begin = epoch(m) if i!=36 else RECENT
        end = epoch(MONTHS[i+1]) if i<39 else END
        feeds,_ = market(m,begin,end,names[m],data)
        yield i,m,"3Y" if i<36 else "91D",begin,variant(feeds,hour=True)


def run():
    dest = OUT/"cost"
    dest.mkdir(parents=True,exist_ok=True)
    with (ROOT/"journal.csv").open(encoding="utf-8-sig") as f:
        trades = [t for t in csv.DictReader(f) if t["strategy"]=="Hour"]
    limits = [dict(period=p,**fixed_limit([t for t in trades if t["period"]==p]))
              for p in ("3Y","91D")]
    save(dest/"limits.csv",limits)
    result = Results()
    for i,m,period,begin,feeds in months():
        if i<=36 and i%3==0:
            accounts = defaultdict(dict)
        for bp in range(13):
            curve,closed,_,_ = portfolio(feeds,ledger=accounts[bp],costs=fees(bp))
            result.append(period,f"Cost{bp}",begin,curve,closed)
        print(m,flush=True)
    for p in ("3Y","91D"):
        import numpy as np
        old = np.load(ROOT/f"{p}_Hour.npy",allow_pickle=False)
        np.testing.assert_allclose(result.books[p,"Cost12"]["nav"],old,rtol=1e-10)
    result.export(dest)


if __name__=="__main__":
    run()
