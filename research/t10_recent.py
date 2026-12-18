"""Same 5m execution resolution as the three-year test."""
import json
from research.phase7 import ROOT as RECENT, prepare
from research.t10_study import CASES, ROOT, SYMBOLS, evaluate, load, save


def main():
    previous = load()[-1]
    bars = {k:prepare(*(json.loads((RECENT/(k+s)).read_bytes()) for s in (".json",".5m.json")))
            for k in SYMBOLS}
    rows = []
    for name,params in CASES.items():
        stats,_,_ = evaluate([previous,bars],**params)
        rows.append(dict(strategy=name,**stats))
    dest = ROOT/"phase17"
    dest.mkdir(exist_ok=True)
    save(dest/"recent.csv",rows)


if __name__=="__main__":
    main()
