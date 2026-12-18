"""Compare unchanged Phase 7 exits across cumulative entry screens."""
from bisect import bisect_right
import csv
import json

from compound_sizing import COST, target_price
from entry_confirmation import confirmation
from maker_entry import MAKER_COST
from research.phase7 import COINS, ROOT, prepare, simulate, write
from research.phase7_refine import fetch
from research.regime_journal import REGIME, stamp
from timeframe_entry import HISTORY

OUT = ROOT/"phase8"
MODES = ("P7","Trend","Confirm","P8")
RULE = {"BTC":(3,.5), "XRP":(3,.5), "ETH":(5,1.)}


def classify(coin, data, small, bars, warm):
    history = warm + data["klines"][96:]
    if len(warm) != HISTORY or warm[-96:] != data["klines"][:96]:
        raise ValueError("missing warm-up")
    fees = data["fundingRate"]
    times = [row[0] for row in fees]
    decisions = {}
    for i,(t,_,order,_,_) in enumerate(bars):
        if not order:
            continue
        # The missing first 5m bar cannot be inferred from the first evaluation candle.
        if not i:
            raise ValueError("need one earlier 5m candle")
        rate = fees[bisect_right(times,t)-1][1]
        result = confirmation(history[i:i+HISTORY],small[3*i-1],t,order["side"],rate)
        decisions[t] = dict(coin=coin,time=stamp(t),side=order["side"],funding=rate,**result)
    return decisions


def screened(bars, decisions, mode):
    flag = dict(Trend="trend_ok", Confirm="confirmed", P8="allowed").get(mode)
    return [(t,sub,order if not order or not flag or decisions[t][flag] else None,shock,debit)
            for t,sub,order,shock,debit in bars]


def refine(bars, minutes):
    result = []
    for t,sub,*rest in bars:
        path = []
        for b in sub:
            if b[0] not in minutes:
                path.append(b)
                continue
            seq = [minutes[b[0]+60000*j] for j in range(5)]
            if b[1:] != [seq[0][1],max(x[2] for x in seq),min(x[3] for x in seq),seq[-1][4]]:
                raise ValueError("minute mismatch")
            path.extend(seq)
        result.append((t,path,*rest))
    return result


def paths(coin, bars, checks):
    loss,gap = RULE[coin]
    windows = set()
    index = {stamp(b[0]):b[0] for _,sub,*_ in bars for b in sub}
    with (ROOT/"phase7"/"journal.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r["coin"]==coin and r["loss"]==str(loss) and r["fixed"]=="10"
                    and r["reason"]=="target"):
                windows.add(index[r["end"]])
    original = set(windows)
    for mode in MODES:
        _,trades = simulate(screened(bars,checks,mode),loss,10,0)
        windows.update(index[r["end"]] for r in trades if r["reason"]=="target")
    print(coin,"minute windows",len(original),len(windows),flush=True)
    cache = {t:fetch((coin,t)) for t in sorted(windows)}
    def expand(keys):
        return refine(bars,{r[0]:r for t in keys for r in cache[t]})
    baseline,_ = simulate(expand(original),loss,0,gap)
    with (ROOT/"phase7"/"minute.csv").open(encoding="utf-8-sig") as f:
        ref = next(r for r in csv.DictReader(f) if r["coin"]==coin and r["part"]=="full"
                   and r["fixed"]=="0")
    assert all(abs(baseline[k]-float(ref[k]))<1e-8 for k in ("n","ret","dd","stops"))
    return expand(windows)


def summarize(coin, mode, curve, trades, sent, capital):
    peak = capital
    dd = 0.
    for equity in curve:
        peak = max(peak,equity)
        dd = max(dd,100*(1-equity/peak))
    n = len(trades)
    stops = sum(t["reason"]=="stop" for t in trades)
    return dict(coin=coin,mode=mode,ret=100*(curve[-1]/capital-1),n=n,stops=stops,
                freq=100*stops/n if n else None,dd=dd,cash=curve[-1],orders=sent,
                wins=sum(t["roi"]>0 for t in trades),
                trail=sum(t["reason"]=="trail" for t in trades),
                cost=sum(t["cost"] for t in trades),funding=sum(t["funding"] for t in trades))


def ledger(coin, mode, audit):
    cash = 1000.
    records = []
    for a in audit:
        if not a["filled"]:
            continue
        p, trade = a["position"], a["result"]
        price = target_price(p["entry"],p["side"],3,trade["roi"],p["fund"])
        qty = p["margin"]*3/p["entry"]
        cost = qty*(MAKER_COST*p["entry"]+COST*price)
        paid = p["fund"]*qty*p["entry"]
        gross = qty*p["side"]*(price-p["entry"])
        pnl = gross-cost-paid
        assert abs(cash+pnl-trade["cash"]) < 1e-7
        cash = trade["cash"]
        records.append(dict(coin=coin,mode=mode,number=len(records)+1,
                            signal=stamp(a["sent"]),regime=REGIME[a["order"]["regime"]],
                            entry=p["entry"],exit=price,qty=qty,margin=p["margin"],
                            gross=gross,cost=cost,funding=paid,pnl=pnl,**trade))
    return records


def main():
    OUT.mkdir(exist_ok=True)
    checks, summary, journal, orders = [], [], [], []
    curves, sensitivity = {}, []
    for coin in COINS:
        data,small,warm = [json.loads((ROOT/(coin+suffix)).read_bytes())
                           for suffix in (".json",".5m.json",".warm.json")]
        bars = prepare(data,small)
        decisions = classify(coin,data,small,bars,warm)
        checks.extend(decisions.values())
        common = paths(coin,bars,decisions)
        loss,gap = RULE[coin]
        curves[coin] = {}
        for mode in MODES:
            simple, _ = simulate(screened(bars,decisions,mode),loss,0,gap)
            sensitivity.append(dict(coin=coin,mode=mode,**simple))
            audit, curve = [], []
            stats,trades = simulate(screened(common,decisions,mode),loss,0,gap,
                                    audit=audit,curve=curve)
            records = ledger(coin,mode,audit)
            assert len(curve)==8736 and len(records)==len(trades)
            curves[coin][mode]=curve
            journal.extend(records)
            orders.extend(dict(coin=coin,mode=mode,sent=stamp(x["sent"]),price=x["order"]["entry"],
                               side=x["order"]["side"],filled=x["filled"]) for x in audit)
            row=summarize(coin,mode,curve,records,len(audit),1000.)
            assert abs(stats["dd"]-row["dd"]) < 1e-8
            summary.append(row)
            print(row,flush=True)
    for mode in MODES:
        curve = [sum(x) for x in zip(*(curves[c][mode] for c in COINS))]
        records = [t for t in journal if t["mode"]==mode]
        row=summarize("ALL",mode,curve,records,sum(o["mode"]==mode for o in orders),3000.)
        summary.append(row)
        print(row)
    write(OUT/"five.csv",sensitivity)
    for name,table in [("summary",summary),("journal",journal),("orders",orders),("checks",checks)]:
        write(OUT/f"{name}.csv",table)
    (OUT/"curves.json").write_text(json.dumps(curves,allow_nan=False))


if __name__=="__main__":
    main()
