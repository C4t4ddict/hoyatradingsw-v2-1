"""Replay fixed sleeves separately from the portfolio experiment."""
import csv
import json
from research.phase7 import ROOT as RECENT, prepare
from research.t10_study import SYMBOLS, ROOT, evaluate, load, save
from research.regime_range import separate
from research.regime_journal import stamp

DEST = ROOT/"phase20"
EXITS = dict(T10={},EdgeOnly=dict(filtered=True),ATR=dict(policy="atr"),
             Swing=dict(policy="swing"),Time=dict(policy="time"),
             Break=dict(policy="break"),Steps=dict(policy="steps"),Trend=dict(trend=True))


def recent():
    return {k:prepare(*(json.loads((RECENT/(k+s)).read_bytes())
                        for s in (".json",".5m.json"))) for k in SYMBOLS}


def collect(rows,journal,period,name,stats,trades):
    n = len(trades)
    stops = sum(x["reason"]=="stop" for x in trades)
    rows.append(dict(period=period,strategy=name,ret=stats["ret"],dd=stats["dd"],trades=n,
                     stops=stops,stop_pct=100*stops/n if n else 0,
                     losses=sum(x["pnl"] < -1e-8 for x in trades),
                     positive=stats["positive"],orders=stats["orders"],
                     **{f"Q{i}":stats.get(f"Q{i}","") for i in range(1,13)}))
    fields = ("fold coin regime side entry price before margin loss reason gross "
              "entry_fee exit_fee slip funding pnl roi cash").split()
    for j,x in enumerate(trades,1):
        journal.append(dict(period=period,strategy=name,number=j,entry_kst=stamp(x["start"]),
                            exit_kst=stamp(x["end"]),target=x.get("fixed","T10"),
                            **{k:x[k] for k in fields}))


def main():
    DEST.mkdir(exist_ok=True)
    history = load()
    rows,journal = [],[]
    for period,data in [("3Y",history),("91D",[history[-1],recent()])]:
        with (ROOT/"phase17"/("summary.csv" if period=="3Y" else "recent.csv")).open(encoding="utf-8-sig") as f:
            ref = {x["strategy"]:x for x in csv.DictReader(f) if x.get("scenario","base")=="base"}
        for name,params in EXITS.items():
            stats,trades,_ = evaluate(data,**params)
            if name in ("T10","EdgeOnly"):
                for key in ("ret","dd","trades","stops"):
                    if abs(stats[key]-float(ref[name][key]))>1e-7:
                        raise ValueError((period,name,key))
            collect(rows,journal,period,name,stats,trades)
        for name in ("Range","Regime"):
            split = [{k:separate(v,only=name=="Range") for k,v in period_data.items()}
                     for period_data in data]
            stats,trades,_ = evaluate(split)
            collect(rows,journal,period,name,stats,trades)
    save(DEST/"independent.csv",rows)
    save(DEST/"independent_journal.csv",journal)


if __name__=="__main__":
    main()
