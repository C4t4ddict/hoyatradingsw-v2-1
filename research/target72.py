"""Measure rolling 72h equity and replay the cross-sectional alternatives."""
import json
from collections import defaultdict
from math import isclose

import numpy as np

from research.controls72 import controls
from research.execution_cost import Costs
from research.market72 import BAR, RECENT, END, market, variant
from research.multi_compound import portfolio
from research.regime_journal import stamp
from research.split_export import save
from research.universe72 import ROOT, MONTHS, epoch, history

WINDOW = 288
CASES = dict(Breakout={}, Hour=dict(hour=True), Rotate=dict(rotation=True),
             Adaptive=dict(dynamic=True), Full=dict(hour=True,rotation=True,dynamic=True))


def measure(curve):
    v = np.asarray(curve,dtype=float)
    if len(v)<=WINDOW or not np.isfinite(v).all() or (v<=0).any():
        raise ValueError("invalid equity series")
    r = (v[WINDOW:]/v[:-WINDOW]-1)*100
    fixed = r[::WINDOW]
    return dict(ret=(v[-1]/v[0]-1)*100,dd=100*(1-v/np.maximum.accumulate(v)).max(),
                windows=len(r),hits=int((r>=5).sum()),hit_pct=100*(r>=5).mean(),
                best=r.max(),worst=r.min(),avg=r.mean(),negative_pct=100*(r<0).mean(),
                blocks=len(fixed),block_hits=int((fixed>=5).sum()))


class Results:
    def __init__(self):
        self.books = defaultdict(lambda:dict(nav=[3000.],trades=[]))

    def append(self,period,name,t,curve,trades):
        account = self.books[period,name]
        nav = account["nav"]
        begin = account.setdefault("begin",t)
        if t!=begin+(len(nav)-1)*BAR:
            raise ValueError("nonconsecutive equity")
        cash = nav[-1]
        scale = cash/(curve[-1]-sum(x["pnl"] for x in trades))
        for trade in trades:
            x = {k:trade[k]*scale for k in ("margin","gross","entry_fee","exit_fee","slip","funding","pnl")}
            cash += x["pnl"]
            if not isclose(cash,trade["cash"]*scale,abs_tol=1e-6):
                raise ValueError("ledger mismatch")
            account["trades"].append(dict(period=period,strategy=name,coin=trade["coin"],
                side=trade["side"],entry_kst=stamp(trade["start"]),exit_kst=stamp(trade["end"]),
                entry=trade["entry"],exit=trade["price"],loss=trade["loss"],
                activation=trade.get("activation",10),reason=trade["reason"],
                roi=trade["roi"],**x,cash=cash))
        nav.extend(x*scale for x in curve)

    def export(self, dest=ROOT):
        rows,journal,blocks = [],[],[]
        for (period,name),book in self.books.items():
            nav,trades = book["nav"],book["trades"]
            if len(nav)!=(1096 if period=="3Y" else 91)*96+1:
                raise ValueError("period length")
            stops = sum(x["reason"]=="stop" for x in trades)
            rows.append(dict(period=period,strategy=name,**measure(nav),trades=len(trades),
                             stops=stops,stop_pct=100*stops/len(trades) if trades else None,
                             coins=len({x["coin"] for x in trades}),
                             losses=sum(x["pnl"]<0 for x in trades)))
            for i in range(WINDOW,len(nav),WINDOW):
                blocks.append(dict(period=period,strategy=name,end_kst=stamp(book["begin"]+i*BAR),
                                   equity=nav[i],ret=100*(nav[i]/nav[i-WINDOW]-1)))
            journal.extend(trades)
            np.save(dest/f"{period}_{name}.npy",np.array(nav))
        for key,data in (("summary",rows),("journal",journal),("blocks",blocks)):
            save(dest/(key+".csv"),data)


def run():
    result = Results()
    for args in controls():
        result.append(*args)
    data = history()
    monthly = json.loads((ROOT/"monthly.json").read_text())
    daily = []
    for i,m in enumerate(MONTHS):
        if i%3==0 and i<=36:
            accounts = defaultdict(dict)
        period = "3Y" if i<36 else "91D"
        begin = epoch(m) if i!=36 else RECENT
        end = epoch(MONTHS[i+1]) if i<39 else END
        feeds,days = market(m,begin,end,monthly[m],data)
        daily.extend(dict(day_utc=str(t//86400000),day_kst=stamp(t),top8=" ".join(names),
                          liquid=" ".join(monthly[m])) for t,names in days.items())
        for name,options in CASES.items():
            subset = variant(feeds,**options)
            for stress in (False,True):
                key = name+("_stress" if stress else "")
                params = dict(costs=Costs(2.5,6.25,6.25),depth=5) if stress else {}
                curve,trades,_,_ = portfolio(subset,ledger=accounts[key],**params)
                result.append(period,key,begin,curve,trades)
            if name in ("Breakout","Hour","Adaptive"):
                key = name+"3"
                small = {k:subset[k] for k in ("BTC","ETH","XRP")}
                curve,trades,_,_ = portfolio(small,ledger=accounts[key])
                result.append(period,key,begin,curve,trades)
        print(m,flush=True)
    save(ROOT/"selection.csv",daily)
    result.export()


if __name__=="__main__":
    run()
