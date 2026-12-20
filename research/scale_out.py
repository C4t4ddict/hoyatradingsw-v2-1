"""Closed-bar, paper-only execution. Each leg pays proportional costs once."""
import json
from compound_sizing import COST, account, target_price
from maker_entry import MAKER_COST, crossed
from profit_trail import net_roi
from research.phase7 import ROOT, COINS, prepare, intrabar
from research.phase8 import RULE, classify, paths
from research.regime_journal import stamp

LADDER = ((3,.25),(5,.25),(7,.25))
PLANS = {"T10":(), "S3":((3,.5),), "S5":((5,.5),), "S7":((7,.5),),
         "Ladder":LADDER, "Protect":LADDER}


def quarter(coin):
    data,small,warm = [json.loads((ROOT/(coin+s)).read_bytes())
                       for s in (".json",".5m.json",".warm.json")]
    bars = prepare(data,small)
    return paths(coin,bars,classify(coin,data,small,bars,warm))


def start(order, coin, mode, equity, time, budget=.0025, *, rule=None):
    loss,gap = rule or ((5,1.) if coin in ("SOL","BNB","LINK","ADA","DOGE") else RULE[coin])
    margin = min(equity*.2, equity*budget*100/loss)
    return dict(coin=coin,mode=mode,start=time,entry=order["entry"],side=order["side"],
                regime=order["regime"],leverage=3,loss=loss,trail_gap=gap,margin=margin,
                before=equity,fund=0.,left=1.,legs=[],protect=False)


def leg(p, time, roi, fraction, reason, scale):
    price = target_price(p["entry"],p["side"],3,roi,p["fund"])
    qty = p["margin"]*3*fraction/p["entry"]
    cost = qty*(p["entry"]*MAKER_COST + price*COST)
    funding = qty*p["entry"]*p["fund"]
    gross = qty*p["side"]*(price-p["entry"])
    pnl = gross-cost*scale-funding
    p["legs"].append(dict(time=time,price=price,fraction=fraction,qty=qty,reason=reason,
                          cost=cost*scale,funding=funding,gross=gross,pnl=pnl))
    p["left"] -= fraction


def update(p, bar, last=False, scale=1.):
    t,sub,_,shock,debit = bar
    side = p["side"]
    def roi(x):
        return net_roi(p["entry"],side,3,x,p["fund"])
    event = None
    for time,o,h,low,c in sub:
        if time < p["start"]:
            continue
        bad,good = (low,h) if side==1 else (h,low)
        if time == p["start"]:
            if roi(bad) <= -p["loss"]:
                event = (-p["loss"],"stop")
                break
            continue
        if shock and time == t:
            event = (roi(o),"shock")
            break
        if p["protect"] and "floor_roi" not in p and roi(bad) <= 0:
            event = (min(0.,roi(o)),"protect")
            break
        event = intrabar(p,[time,o,h,low,c],p["fund"],0)
        if event and event[1]=="stop":
            break
        # Respect a previously armed trailing stop before any new levels.
        for level,part in PLANS[p["mode"]][len(p["legs"]):]:
            if roi(good) < level-1e-9:
                break
            leg(p,time,max(level,roi(o)),part,"partial",scale)
            if p["mode"]=="Protect":
                p["protect"]=True
        if event:
            break
    if not event:
        p["fund"] += side*debit/p["entry"]
        if not last:
            return None
        event = (roi(c),"end")
    leg(p,time,event[0],p["left"],event[1],scale)
    pnl = sum(x["pnl"] for x in p["legs"])
    return dict(**p,end=time,reason=event[1],pnl=pnl,roi=100*pnl/p["margin"])


def mark(p, price, scale=1.):
    remaining = p["margin"]*p["left"]
    roi = net_roi(p["entry"],p["side"],3,price,p["fund"])
    extra = remaining*3*(scale-1)*(MAKER_COST+COST*price/p["entry"])
    return sum(x["pnl"] for x in p["legs"])+remaining*roi/100-extra


def replay(coin, bars, mode, scale=1., penetration=0.):
    cash = 1000.
    state, trades, curve, sent = {}, [], [], 0
    p = None
    for i,bar in enumerate(bars):
        t,sub,order,_,_ = bar
        allowed = account(state,cash,t)
        if not p and allowed and order:
            sent += 1
            fill = next((b for b in sub if crossed(order,b[2]-penetration*order["entry"],b[3]+penetration*order["entry"])),None)
            if fill:
                p = start(order,coin,mode,cash,fill[0])
        if p:
            done = update(p,bar,i==len(bars)-1,scale)
            if done:
                cash += done["pnl"]
                trades.append(dict(done,cash=cash))
                state["losses"] = state["losses"]+1 if done["pnl"] < -1e-9 else 0
                p = None
        curve.append(cash+(mark(p,sub[-1][4],scale) if p else 0))
    return dict(curve=curve,trades=trades,orders=sent)


def summary(runs,capital=None):
    peak = initial = capital or 1000*len(runs)
    dd = 0.
    for nav in map(sum,zip(*(r["curve"] for r in runs), strict=True)):
        peak = max(peak,nav)
        dd = max(dd,100*(1-nav/peak))
    trades = [t for r in runs for t in r["trades"]]
    n = len(trades)
    stops = sum(t["reason"]=="stop" for t in trades)
    legs = [leg for t in trades for leg in t["legs"]]
    assert abs(nav-initial-sum(t["pnl"] for t in trades))<1e-6
    return dict(ret=100*(nav/initial-1),cash=nav,n=n,stops=stops,
                freq=100*stops/n if n else None,dd=dd,losses=sum(t["pnl"] < -1e-8 for t in trades),
                protect=sum(t["reason"]=="protect" for t in trades),legs=len(legs),
                cost=sum(x["cost"] for x in legs),funding=sum(x["funding"] for x in legs))


if __name__=="__main__":
    import csv
    out = ROOT/"split"
    out.mkdir(exist_ok=True)
    with (ROOT/"phase8"/"summary.csv").open(encoding="utf-8-sig") as f:
        baseline = {x["coin"]:x for x in csv.DictReader(f) if x["mode"]=="P7"}
    runs = {}
    for coin in COINS:
        bars = quarter(coin)
        runs[coin] = {m:replay(coin,bars,m) for m in PLANS}
        check = summary([runs[coin]["T10"]])
        assert all(abs(check[k]-float(baseline[coin][k]))<1e-7 for k in ("ret","dd","stops","n"))
    (out/"runs.json").write_text(json.dumps(runs,allow_nan=False))
    for m in PLANS:
        print(m,summary([runs[k][m] for k in COINS]))
