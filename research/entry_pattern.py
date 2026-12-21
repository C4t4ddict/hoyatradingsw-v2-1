"""Forecast signed net basis points with a monthly as-of ridge model."""
from dataclasses import dataclass
from math import log
from statistics import mean

import numpy as np

from research.hour_cost import OUT, months
from research.market72 import BAR
from research.multi_compound import portfolio
from research.split_export import save
from research.target72 import Results
from research.universe72 import DAY

FIELDS = ("log_volume","funding_bp","relative_bp","atr_bp","market_bp","side")


def features(order):
    side = order["side"]
    return (log(order["net_bps"]), side*order["funding"]*10000,
            side*(order["move"]-order["benchmark"])*10000,
            order["atr"]*10000,side*order["benchmark"]*10000,side)


@dataclass
class Model:
    center: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float

    def predict(self,x):
        return self.intercept+float(((np.asarray(x)-self.center)/self.scale)@self.weights)


def fit(samples,t):
    prior = [x for x in samples if t-180*DAY<=x["end"]<t and x["reason"]!="end"]
    if len(prior)<100:
        return None
    matrix = np.array([[x[k] for k in FIELDS] for x in prior],dtype=float)
    y = np.array([x["net_bp"] for x in prior])
    if not np.isfinite(matrix).all() or not np.isfinite(y).all():
        raise ValueError("invalid feature")
    center,scale = matrix.mean(0),matrix.std(0)
    scale[scale<1e-9] = 1
    z = (matrix-center)/scale
    w = np.linalg.solve(z.T@z+100*np.eye(len(FIELDS)),z.T@(y-y.mean()))
    return Model(center,scale,w,float(y.mean()))


def screen(feeds,model,log_rows):
    result = {}
    for coin,bars in feeds.items():
        subset = []
        for t,sub,order,shock,debit in bars:
            if order:
                x = features(order)
                estimate = model.predict(x) if model else None
                allowed = estimate is None or estimate>0
                log_rows.append(dict(t=t,coin=coin,estimate_bp=estimate,allowed=allowed,
                                     **dict(zip(FIELDS,x))))
                if not allowed:
                    order = None
            subset.append([t,sub,order,shock,debit])
        result[coin] = subset
    return result


def screened():
    samples,decisions = [],[]
    for i,m,period,begin,feeds in months():
        if i<=36 and i%3==0:
            state = {}
        model = fit(samples,begin)
        subset = screen(feeds,model,decisions)
        curve,trades,_,_ = portfolio(feeds,ledger=state)
        for trade in trades:
            order = feeds[trade["coin"]][(int(trade["start"])-begin)//BAR][2]
            x = features(order)
            samples.append(dict(period=period,month=m,coin=trade["coin"],start=trade["start"],
                                end=trade["end"],reason=trade["reason"],
                                net_bp=trade["pnl"]*10000/(3*trade["margin"]),
                                **dict(zip(FIELDS,x))))
        yield i,m,period,begin,feeds,subset,curve,trades
    save(OUT/"samples.csv",samples)
    save(OUT/"decisions.csv",decisions)
    groups = []
    for p in ("3Y","91D"):
        for win in (True,False):
            rows = [x for x in samples if x["period"]==p and (x["net_bp"]>0)==win]
            groups.append(dict(period=p,positive=win,n=len(rows),
                               **{k:mean(x[k] for x in rows) for k in (*FIELDS,"net_bp")}))
    save(OUT/"patterns.csv",groups)


def run():
    dest = OUT/"filter"
    dest.mkdir(exist_ok=True,parents=True)
    result = Results()
    for i,m,p,t,_,subset,curve,trades in screened():
        if i<=36 and i%3==0:
            state = {}
        result.append(p,"Hour",t,curve,trades)
        nav,closed,_,_ = portfolio(subset,ledger=state)
        result.append(p,"Pattern",t,nav,closed)
        print(m,flush=True)
    result.export(dest)


if __name__=="__main__":
    run()
