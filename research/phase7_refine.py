"""Refine just the activation and following hour, without reselecting parameters."""
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import requests

from research.phase7 import COINS, ROOT, prepare, simulate, write
from research.regime_journal import stamp


def fetch(pair):
    coin,t = pair
    path = ROOT/f"{coin}-{t}.minutes.json"
    if not path.exists():
        r = requests.get("https://fapi.binance.com/fapi/v1/klines", timeout=20,
                         params=dict(symbol=coin+"USDT",interval="1m",startTime=t,limit=65))
        r.raise_for_status()
        path.write_text(json.dumps([[int(x[0]),*map(float,x[1:5])] for x in r.json()]))
    return json.loads(path.read_bytes())


def main():
    out = ROOT/"phase7"
    with (out/"picks.csv").open(encoding="utf-8-sig") as f:
        picks = list(csv.DictReader(f))
    with (out/"journal.csv").open(encoding="utf-8-sig") as f:
        journal = list(csv.DictReader(f))
    summary, ledger = [], []
    for coin in COINS:
        opt = next(r for r in picks if r["part"]=="train" and r["coin"]==coin and float(r["gap"]))
        loss, gap = int(opt["loss"]), float(opt["gap"])
        bars = prepare(json.loads((ROOT/f"{coin}.json").read_bytes()),
                       json.loads((ROOT/f"{coin}.5m.json").read_bytes()))
        ts = {stamp(x[0]):x[0] for _,sub,*_ in bars for x in sub}
        # Fixed 10% exits identify first touches for the same entry screen.
        windows = sorted({ts[r["end"]] for r in journal if r["coin"]==coin
                          and r["loss"]==str(loss) and r["fixed"]=="10" and r["reason"]=="target"})
        with ThreadPoolExecutor(4) as pool:
            batch = pool.map(fetch,[(coin,t) for t in windows])
            minutes = {b[0]:b for rows in batch for b in rows}
        refined = []
        for t,sub,*rest in bars:
            path = []
            for x in sub:
                if x[0] not in minutes:
                    path.append(x)
                    continue
                seq = [minutes[x[0]+i*60000] for i in range(5)]
                assert x[1:] == [seq[0][1],max(z[2] for z in seq),min(z[3] for z in seq),seq[-1][4]]
                path.extend(seq)
            refined.append((t,path,*rest))
        for period,sample in [("full",refined),("test",refined[5760:])]:
            for fixed,dist in [(10,0),(0,gap)]:
                stats,trades = simulate(sample,loss,fixed,dist)
                cautious,_ = simulate(sample,loss,fixed,dist,cautious=True)
                summary.append(dict(coin=coin,part=period,fixed=fixed,gap=dist,
                                    **stats,cautious=cautious["ret"]))
                ledger.extend(dict(coin=coin,part=period,loss=loss,fixed=fixed,gap=dist,
                                   **r) for r in trades)
    write(out/"minute.csv",summary)
    write(out/"minute_trades.csv",ledger)


if __name__=="__main__":
    main()
