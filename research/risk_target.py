"""Lagged quarterly selection with a 15 bp cap on planned equity risk."""
from collections import defaultdict

import numpy as np

from research.audit72 import audit, rolling_csv
from research.controls72 import controls
from research.entry_pattern import screened
from research.hour_cost import OUT, ROOT, fees
from research.market72 import RECENT
from research.multi_compound import portfolio
from research.split_export import save
from research.target72 import Results, measure

CANDIDATES = {(mode if bp==15 else f"{mode}{bp}"): (mode,bp)
              for mode in ("Hour","Pattern") for bp in (5,10,15)}
DEST = OUT/"risk"


def score(stats):
    return (stats["ret"]-stats["dd"]+stats["worst"]+stats["hit_pct"]
            -.02*stats["negative_pct"])


def choose(curves):
    if not curves:
        return "Hour10",[]
    scores = []
    for name,curve in curves.items():
        stats = measure(curve)
        scores.append(dict(candidate=name,score=score(stats),**stats))
    return max(scores,key=lambda x:x["score"])["candidate"],scores


def main():
    DEST.mkdir(parents=True,exist_ok=True)
    results = Results()
    for args in controls():
        results.append(*args)
    curves = {}
    decisions = []
    for i,month,period,t,raw,filtered,base,closed in screened():
        if i%3==0 and i<=36:
            winner,ranks = choose(curves)
            decisions.extend(dict(start=month,choice=winner,**row) for row in ranks)
            accounts = defaultdict(dict)
            curves = {k:[3000.] for k in CANDIDATES}
        for key,(mode,bp) in CANDIDATES.items():
            feeds = filtered if mode=="Pattern" else raw
            if key=="Hour":
                nav,trades = base,closed
            else:
                nav,trades,_,_ = portfolio(feeds,ledger=accounts[key],risk=bp/10000)
            results.append(period,key,t,nav,trades)
            curves[key].extend(nav)
            if key==winner:
                results.append(period,"Walk",t,nav,trades)
        for key,source,cost,depth in (("WalkStress",winner,15,5),
                                      ("PatternStress","Pattern",15,5),
                                      ("Pattern10bpCost","Pattern",10,0)):
            mode,bp = CANDIDATES[source]
            feeds = filtered if mode=="Pattern" else raw
            nav,trades,_,_ = portfolio(feeds,ledger=accounts[key],risk=bp/10000,
                                       costs=fees(cost),depth=depth)
            results.append(period,key,t,nav,trades)
        print(month,winner,flush=True)
    for (period,name),book in results.books.items():
        if name in ("T10","TrendSwing","EdgeOnly","Hour","Pattern"):
            root = OUT/"filter" if name=="Pattern" else ROOT
            np.testing.assert_allclose(book["nav"],np.load(root/f"{period}_{name}.npy"),
                                       rtol=1e-10)
    save(DEST/"decisions.csv",decisions)
    results.export(DEST)
    audit(DEST)
    for period,start in [("3Y",1693526400000),("91D",RECENT)]:
        rolling_csv(period,start,DEST)


if __name__=="__main__":
    main()
