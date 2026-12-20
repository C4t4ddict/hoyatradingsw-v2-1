"""Replay the archived 908 trades and compare exits with an unchanged entry screen."""
import csv
import json
from bisect import bisect_right
from pathlib import Path

from compound_sizing import account, plan
from maker_entry import crossed
from profit_trail import net_roi, advance
from range_signal import BAR, regime_entry, signal
from research.regime_journal import stamp

ROOT = Path("data/quarter")
COINS = ("BTC", "XRP", "ETH")


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def prepare(data, small):
    rows, fees = data["klines"], data["fundingRate"]
    times = [x[0] for x in fees]
    assert len(rows) == 8832 and len(small) == 26208
    assert times[0] <= rows[96][0] and times[-1] >= rows[-1][0]-43200000
    assert all(0 < b-a <= 43200000 for a, b in zip(times, times[1:]))
    bars = []
    for i in range(96, len(rows)):
        t, o, h, low, c, _ = rows[i]
        sub = small[3*(i-96):3*(i-95)]
        assert [x[0] for x in sub] == [t, t+300000, t+600000]
        assert [o,h,low,c] == [sub[0][1], max(x[2] for x in sub), min(x[3] for x in sub), sub[-1][4]]
        j = bisect_right(times, t)
        s = signal(rows[i-96:i], t)
        if abs(o/s["close"]-1) >= .01:
            s.update(regime="shock", side=0)
        s = regime_entry(s)
        s["entry_funding"] = fees[j-1][1]
        order = plan(s, o, 1000, 1000, 3)
        rate = sum(r for _, r in fees[j:bisect_right(times, t+BAR)])
        bars.append((t, sub, order, s["regime"] == "shock", rate*c))
    return bars


def excursions(coin, bars, ledger):
    index = {stamp(b[0]):i for i,b in enumerate(bars)}
    records = []
    for t in ledger:
        i, j = index[t["진입봉KST"]], index[t["종료봉KST"]]
        side = 1 if t["방향"] == "롱" else -1
        e = float(t["진입가"])
        order = bars[i][2]
        assert order and order["entry"] == e and order["side"] == side and j >= i
        fund = 0.
        points = [0., net_roi(e, side, 3, e)]
        for k in range(i, j+1):
            _, sub, _, _, debit = bars[k]
            if k < j:
                if k == i:
                    # Ignore the fill candle's high/low. Its close is observable.
                    first = next(n for n,b in enumerate(sub) if crossed(order,b[2],b[3]))
                    points.append(net_roi(e, side, 3, sub[first][4], fund))
                    sub = sub[first+1:]
                for b in sub:
                    points.extend(net_roi(e,side,3,x,fund) for x in b[2:4])
            if k < j or t["종료사유"] == "기간종료":
                fund += side*debit/e
        roi = net_roi(e,side,3,float(t["종료가"]),fund)
        assert abs(roi-float(t["증거금수익률%"])) < 1e-7
        points.append(roi)
        recovery = ""
        if t["종료사유"] == "손절" and j+96 < len(bars):
            # Hypothetical continuation after the recorded exit; exclude exit bar.
            future = fund + side*bars[j][4]/e
            best = -float("inf")
            for _, sub, _, _, debit in bars[j+1:j+97]:
                best = max(best, *(net_roi(e,side,3,b[2 if side==1 else 3],future) for b in sub))
                future += side*debit/e
            recovery = best
        records.append(dict(coin=coin, mode=t["전략"], number=t["번호"], start=t["진입봉KST"],
                            end=t["종료봉KST"], side=side, reason=t["종료사유"], roi=roi,
                            mae=-min(points), mfe=max(points), post_stop_24h=recovery))
    return records


def intrabar(p, bar, funding, fixed):
    """Previous protection first. New highs can trigger on a later close only."""
    _, o, h, low, c = bar
    side = p["side"]
    def roi(x):
        return net_roi(p["entry"], side, 3, x, funding)
    bad, good = (low,h) if side == 1 else (h,low)
    floor = p.get("floor_roi", -p["loss"])
    reason = "trail" if "floor_roi" in p else "stop"
    if roi(o) <= floor+1e-9:
        return roi(o), reason
    if fixed and roi(o) >= fixed:
        return roi(o), "target"
    if roi(bad) <= floor+1e-9:
        return floor, reason
    if fixed:
        return (fixed,"target") if roi(good) >= fixed else None
    advance(p,good,funding,threshold=p.get("activation",10.))
    if "floor_roi" in p and roi(c) <= p["floor_roi"]+1e-9:
        return p["floor_roi"], "trail"
    return None


def simulate(bars, loss, fixed, gap, cautious=False, *, curve=None, audit=None):
    state, p, trades = {}, None, []
    peak = cash = 1000.
    dd = 0.
    for i,(t, sub, order, shock, debit) in enumerate(bars):
        allowed = account(state,cash,t)
        event = None
        if p:
            if shock:
                event = (net_roi(p["entry"],p["side"],3,sub[0][1],p["fund"]), "shock")
        elif allowed and order:
            n = next((n for n,b in enumerate(sub) if crossed(order,b[2],b[3])), None)
            if audit is not None:
                audit.append(dict(sent=t, order=order, filled=n is not None))
            if n is not None:
                p = dict(leverage=3,side=order["side"],entry=order["entry"],loss=loss,trail_gap=gap,
                         margin=cash*.25/loss, start=sub[n][0],fund=0.)
                bad = sub[n][3 if p["side"] == 1 else 2]
                if net_roi(p["entry"],p["side"],3,bad) <= -loss:
                    event = (-loss, "stop")
                sub = sub[n:]
        if not p:
            if curve is not None:
                curve.append(cash)
            continue
        for b in sub:
            if event:
                break
            if p["start"] != b[0]:
                was_armed = "peak_roi" in p
                event = intrabar(p,b,p["fund"],fixed)
                if cautious and not was_armed and "peak_roi" in p:
                    adverse = b[3] if p["side"] == 1 else b[2]
                    if net_roi(p["entry"],p["side"],3,adverse,p["fund"]) <= 10:
                        event = (10., "ambiguous")
            if event:
                break
        if not event:
            p["fund"] += p["side"]*debit/p["entry"]
            if i == len(bars)-1:
                event = (net_roi(p["entry"],p["side"],3,b[-1],p["fund"]), "end")
        if event:
            roi, reason = event
            cash += roi*p["margin"]/100
            state["losses"] = state["losses"]+1 if roi < 0 else 0
            trades.append(dict(start=stamp(p["start"]),end=stamp(b[0]),side=p["side"],roi=roi,
                               reason=reason,peak=p.get("peak_roi",""),cash=cash))
            if audit is not None:
                audit[-1].update(position=p, result=trades[-1])
            p = None
        nav = cash if not p else cash+p["margin"]*net_roi(p["entry"],p["side"],3,b[-1],p["fund"])/100
        if curve is not None:
            curve.append(nav)
        peak = max(peak,nav)
        dd = max(dd,100*(1-nav/peak))
    return dict(ret=(cash-1000)/10,dd=dd,n=len(trades),
                armed=sum(t["peak"]!="" for t in trades),
                below=sum(t["peak"]!="" and t["roi"]<10-1e-8 for t in trades),
                stops=sum(t["reason"]=="stop" for t in trades)), trades


def main():
    out = ROOT/"phase7"
    out.mkdir(exist_ok=True)
    all_records, grid, journal, picks = [], [], [], []
    for coin in COINS:
        bars = prepare(json.loads((ROOT/f"{coin}.json").read_bytes()),
                       json.loads((ROOT/f"{coin}.5m.json").read_bytes()))
        with (Path("../Stops-20261217")/f"{coin}.csv").open(encoding="utf-8-sig") as f:
            records = excursions(coin,bars,csv.DictReader(f))
        all_records.extend(records)
        print(coin,len(records),len(set((r["start"],r["side"]) for r in records)),flush=True)
        for part, sample in [("train",bars[:5760]),("test",bars[5760:]),("full",bars)]:
            for loss in (3,5,7,10):
                for fixed,gap in [(x,0) for x in (5,7,10,12,15)]+[(0,x) for x in (.5,1,2)]:
                    stats,trades = simulate(sample,loss,fixed,gap)
                    key = dict(coin=coin,part=part,loss=loss,fixed=fixed,gap=gap)
                    grid.append(dict(**key,**stats))
                    journal.extend(dict(**key,**t) for t in trades)
        for trailing in (False,True):
            choices = [r for r in grid if r["coin"]==coin and r["part"]=="train"
                       and bool(r["gap"])==trailing]
            best = max(choices,key=lambda r:r["ret"]-r["dd"])
            params = [best[k] for k in ("loss","fixed","gap")]
            for part,sample in [("train",bars[:5760]),("test",bars[5760:]),("full",bars)]:
                stats,_ = simulate(sample,*params)
                cautious,_ = simulate(sample,*params,cautious=True)
                picks.append(dict(coin=coin,part=part,loss=params[0],fixed=params[1],
                                  gap=params[2],**stats,cautious=cautious["ret"]))
    write(out/"picks.csv", picks)
    assert len(all_records)==908
    for name,rows in [("excursions",all_records),("grid",grid),("journal",journal)]:
        write(out/f"{name}.csv",rows)


if __name__ == "__main__":
    main()
