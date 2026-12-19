"""Audit the delivered CSVs independently of the simulation state."""
import csv
from collections import defaultdict
from math import isclose, prod

from research.exit_study import DEST
from research.split_export import save


def check(x,y):
    if not isclose(float(x),float(y),abs_tol=1e-7):
        raise ValueError((x,y))


def audit(group):
    independent = group=="independent"
    balances, totals, assets = {}, {}, {}
    quarterly = defaultdict(float)
    with (DEST/(group+"_journal.csv")).open(encoding="utf-8-sig") as f:
        for x in csv.DictReader(f):
            key = x["period"],x["strategy"]
            fold = (*key,int(x["fold"]))
            ledger = (*fold,x["coin"] if independent else "shared")
            pnl = float(x["gross"])-sum(float(x[k]) for k in ("entry_fee","exit_fee","slip","funding"))
            check(pnl,x["pnl"])
            old = balances.get(ledger,1000 if independent else 3000)
            check(old+pnl,x["cash"])
            balances[ledger] = old+pnl
            quarterly[fold] += pnl
            for index,k in ((totals,key),(assets,(*key,x["coin"]))):
                row = index.setdefault(k,dict(n=0,stops=0,pnl=0,cost=0))
                row["n"] += 1
                row["stops"] += x["reason"]=="stop"
                row["pnl"] += pnl
                row["cost"] += sum(float(x[a]) for a in ("entry_fee","exit_fee","slip"))
    with (DEST/(group+".csv")).open(encoding="utf-8-sig") as f:
        for s in csv.DictReader(f):
            key = s["period"],s["strategy"]
            total = totals.pop(key)
            check(total["n"],s["trades"])
            check(total["stops"],s["stops"])
            growth = []
            for i in range(1,13 if key[0]=="3Y" else 2):
                v = quarterly[(*key,i)]/3000
                check(v*100,s[f"Q{i}"])
                growth.append(1+v)
            check((prod(growth)-1)*100,s["ret"])
    if totals:
        raise ValueError("unknown journal strategy")
    return [dict(account=group,period=p,strategy=s,coin=c,**x) for (p,s,c),x in assets.items()]


if __name__=="__main__":
    save(DEST/"by_coin.csv",audit("independent")+audit("shared"))
