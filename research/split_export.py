"""Export closed positions and individual reductions with a common key."""
import csv
import json
from research.scale_out import COINS, PLANS, ROOT, stamp, summary
from research.archive14 import ROOT as WALK


def save(path, rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def export(db, dest):
    journal, fills, stats = [], [], []
    for mode in PLANS:
        runs = [db[k][mode] for k in COINS]
        stats.append(dict(mode=mode,coin="ALL",**summary(runs)))
        for coin,run in zip(COINS,runs):
            stats.append(dict(mode=mode,coin=coin,**summary([run])))
            for i,p in enumerate(run["trades"],1):
                key = dict(id=f"{coin}-{mode}-{i:03}",coin=coin,mode=mode,
                           direction="LONG" if p["side"]==1 else "SHORT")
                legs = p["legs"]
                if abs(sum(x["fraction"] for x in legs)-1)>1e-8 or abs(p["cash"]-p["before"]-p["pnl"])>1e-7:
                    raise ValueError("unbalanced trade")
                journal.append(dict(**key,regime=p["regime"],entry_kst=stamp(p["start"]),
                                    end_kst=stamp(p["end"]),entry=p["entry"],margin=p["margin"],
                                    stop_pct=p["loss"],trail_gap_pp=p["trail_gap"],exits=len(legs),
                                    reason=p["reason"],before=p["before"],roi_pct=p["roi"],
                                    pnl=p["pnl"],cash=p["cash"],
                                    **{k:sum(x[k] for x in legs) for k in ("cost","funding","gross")}))
                for j,x in enumerate(legs,1):
                    fills.append(dict(**key,leg=j,exit_kst=stamp(x["time"]),**x))
    save(dest/"journal.csv",journal)
    save(dest/"fills.csv",fills)
    save(dest/"summary.csv",stats)


if __name__=="__main__":
    dest = ROOT/"split"
    export(json.loads((dest/"runs.json").read_text()),dest)
    save(dest/"folds.csv",json.loads((WALK/"results.json").read_text())["rows"])
