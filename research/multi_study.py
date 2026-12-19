"""Equal starting capital, synchronized 3 and 8 symbol comparisons."""
import json
from collections import Counter
from itertools import islice

from research.exit_study import DEST, collect, recent
from research.fetch20 import EXTRA
from research.multi_compound import portfolio
from research.regime_range import separate
from research.t10_study import PathGate, ROOT, SYMBOLS, load, simulate, save
from research.walk_stress import chain

MODES = ("T10","EdgeOnly","Swing","Trend","Regime","TrendSwing","RegimeSwing")


def batches():
    history = load()
    first = 1682985600000
    for i,data in enumerate([*history,recent()]):
        start = next(iter(data.values()))[0][0]
        n = len(next(iter(data.values())))
        for coin in EXTRA:
            pos = (start-first)//900000
            with (ROOT/f"{coin}.jsonl").open() as f:
                bars = [json.loads(x) for x in islice(f,pos,pos+n)]
            if len(bars)!=n or bars[0][0]!=start:
                raise ValueError("missing bars")
            data[coin] = bars
        yield i,data
        for coin in EXTRA:
            del data[coin]


def main():
    DEST.mkdir(exist_ok=True)
    history,results,journal = {},[],[]
    previous = {k:[] for k in (*SYMBOLS,*EXTRA)}
    for i,data in batches():
        gates = {}
        for k,v in data.items():
            shadow = simulate(k,v)["trades"]
            gates[k] = PathGate(previous[k]+shadow)
            previous[k] = shadow
        if not i:
            continue
        split = {k:separate(v) for k,v in data.items()}
        period = "3Y" if i<=12 else "91D"
        for coins in (SYMBOLS,(*SYMBOLS,*EXTRA)):
            for mode in MODES:
                source = split if mode.startswith("Regime") else data
                curve,trades,orders,reasons = portfolio(
                    {k:source[k] for k in coins}, gates=gates if mode=="EdgeOnly" else None,
                    swing=mode.endswith("Swing"),trend=mode.startswith("Trend"))
                key = period,f"{mode}-{len(coins)}"
                bucket = history.setdefault(key,dict(curves=[],trades=[],orders=0,reasons=Counter()))
                bucket["curves"].append(curve)
                bucket["trades"].extend(dict(x,fold=i if i<=12 else 1) for x in trades)
                bucket["orders"] += orders
                bucket["reasons"].update(reasons)
        print("fold",i,flush=True)
    for (period,name),bucket in history.items():
        curves = bucket["curves"]
        stats = chain(curves)
        stats.update(orders=bucket["orders"],positive=sum(x[-1]>3000 for x in curves))
        stats.update({f"Q{i+1}":(x[-1]/3000-1)*100 for i,x in enumerate(curves)})
        collect(results,journal,period,name,stats,bucket["trades"])
        results[-1].update({r:bucket["reasons"][r] for r in
                            ("risk","margin","correlated","edge","warmup","flat")})
    save(DEST/"shared.csv",results)
    save(DEST/"shared_journal.csv",journal)


if __name__=="__main__":
    main()
