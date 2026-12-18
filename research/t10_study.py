"""Reproduce the quarterly T10 benchmark, then vary one component at a time."""
import json
from statistics import mean

from research.archive14 import ROOT, SYMBOLS
from research.execution_cost import Costs
from research.path_edge import PathGate
from research.smart_limit import simulate
from research.split_export import save
from research.walk_stress import boundary, chain

CASES = dict(T10={}, Maker=dict(passive=True), Trend=dict(trend=True,offset=5),
             Smart=dict(trend=True,offset=None), Both=dict(trend=True,offset=None,passive=True),
             Edge=dict(trend=True,offset=None,passive=True,filtered=True),
             EdgeOnly=dict(filtered=True))
STRESS = dict(base={}, deep=dict(depth=5), costly=dict(costs=Costs(2.5,6.25,6.25)),
              combined=dict(depth=5,costs=Costs(2.5,6.25,6.25)), half=dict(fraction=.5))


def load():
    periods = [{k:[] for k in SYMBOLS} for _ in range(13)]
    for k in SYMBOLS:
        i = 0
        with (ROOT/f"{k}.jsonl").open() as f:
            for line in f:
                row = json.loads(line)
                if row[0]<boundary(0):
                    continue
                if row[0]>=boundary(i+1):
                    i += 1
                periods[i][k].append(row)
    for i,batch in enumerate(periods):
        for bars in batch.values():
            a = boundary(i)
            if len(bars)*900000!=boundary(i+1)-a or any(r[0]!=a+j*900000 for j,r in enumerate(bars)):
                raise ValueError("invalid fold")
    return periods


def evaluate(periods, *, filtered=False, **params):
    previous = {k:[] for k in SYMBOLS}
    curves, trades, checks = [], [], []
    orders = 0
    for i,batch in enumerate(periods):
        runs = []
        for coin,bars in batch.items():
            run = simulate(coin,bars,**params)
            if filtered:
                gate = PathGate(previous[coin]+run["trades"])
                previous[coin] = run["trades"]
                if i:
                    run = simulate(coin,bars,gate=gate,**params)
                    checks.extend(dict(coin=coin,**x) for x in gate.log)
            if i:
                runs.append(run)
                trades.extend(dict(fold=i,**x) for x in run["trades"])
                orders += run["orders"]
        if i:
            curves.append(list(map(sum,zip(*(r["curve"] for r in runs),strict=True))))
    stats = chain(curves)
    n = len(trades)
    stats.update(trades=n, orders=orders, stops=sum(x["reason"]=="stop" for x in trades),
                 maker=sum(x["reason"]=="maker" for x in trades),
                 positive=sum(c[-1]>3000 for c in curves),
                 markout_bp=mean(x["markout_bp"] for x in trades) if n else None,
                 rejected=sum(not x["allowed"] for x in checks))
    for name in ("gross","entry_fee","exit_fee","slip","funding","pnl"):
        stats[name] = sum(x[name] for x in trades)
    if abs(stats["pnl"]-sum(c[-1]-3000 for c in curves))>1e-6:
        raise ValueError("ledger mismatch")
    stats.update({f"Q{i+1}":(c[-1]/3000-1)*100 for i,c in enumerate(curves)})
    return stats,trades,checks


def main():
    periods = load()
    dest = ROOT/"phase17"
    dest.mkdir(exist_ok=True)
    results, journal, decisions = [], [], []
    for scenario,stress in STRESS.items():
        for name,params in CASES.items():
            stats,trades,checks = evaluate(periods,**params,**stress)
            if name=="T10" and scenario=="base":
                if abs(stats["ret"]-3.2076184687)>1e-7 or stats["trades"]!=1974:
                    raise ValueError("baseline mismatch")
            results.append(dict(scenario=scenario,strategy=name,**stats))
            if scenario=="base":
                journal.extend(dict(strategy=name,**x) for x in trades)
                decisions.extend(dict(strategy=name,**x) for x in checks)
            print(scenario,name,round(stats["ret"],3),stats["trades"],flush=True)
    save(dest/"summary.csv",results)
    fields = ("fold coin regime side signal start end entry price margin fraction offset_bp "
              "markout_bp reason gross entry_fee exit_fee slip cost funding pnl roi cash").split()
    save(dest/"journal.csv",[dict(strategy=x["strategy"],**{k:x[k] for k in fields}) for x in journal])
    save(dest/"decisions.csv",decisions)


if __name__=="__main__":
    main()
