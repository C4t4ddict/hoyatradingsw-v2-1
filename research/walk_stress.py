"""Quarterly out-of-sample folds. Reset controls and rebalance equal sleeves."""
from datetime import datetime, timezone
from bisect import bisect_left
import json
from research.archive14 import ROOT, SYMBOLS
from research.scale_out import PLANS, replay, summary


def boundary(i):
    m = 2023*12+5+i*3
    return int(datetime(m//12, m%12+1, 1, tzinfo=timezone.utc).timestamp()*1000)


def select(train):
    return max(train, key=lambda k:train[k]["ret"]-train[k]["dd"])


def chain(folds):
    peak = cash = 3000.
    dd = 0.
    for fold in folds:
        for x in fold:
            nav = cash*x/3000
            peak = max(nav,peak)
            dd = max(dd,100*(1-nav/peak))
        cash = nav
    return dict(ret=100*(cash/3000-1),dd=dd)


def run():
    feeds = {}
    for coin in SYMBOLS:
        with (ROOT/f"{coin}.jsonl").open() as f:
            feeds[coin] = [json.loads(x) for x in f]
    history = {}
    rows = []
    for i in range(13):
        a,b = boundary(i),boundary(i+1)
        batch = {}
        for k,v in feeds.items():
            times = [r[0] for r in v]
            batch[k] = v[bisect_left(times,a):bisect_left(times,b)]
            if any(row[0]!=a+j*900000 for j,row in enumerate(batch[k])) or len(batch[k])*900000!=b-a:
                raise ValueError("incomplete fold")
        winner = select(train) if i else None
        train = {}
        for case,scale,depth in [("base",1.,0.),("double",2.,0.),("depth",1.,.0005)]:
            if not i and case!="base":
                continue
            for mode in PLANS:
                runs = [replay(k,v,mode,scale,depth) for k,v in batch.items()]
                result = summary(runs)
                if case=="base":
                    train[mode] = result
                if i:
                    curve = list(map(sum,zip(*(r["curve"] for r in runs),strict=True)))
                    for strategy in ([mode,"Walk"] if mode==winner else [mode]):
                        key = case+"-"+strategy
                        history.setdefault(key,[]).append(curve)
                        rows.append(dict(key=key,fold=i,start=a,until=b,choice=mode,**result))
        print(i,winner,flush=True)
    totals = {k:chain(v) for k,v in history.items()}
    (ROOT/"results.json").write_text(json.dumps(dict(rows=rows,totals=totals),allow_nan=False))
    print(totals)


if __name__=="__main__":
    run()
