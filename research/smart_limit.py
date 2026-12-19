"""T10 replay with one-interval passive orders. Distances in basis points."""
from math import isfinite
from statistics import mean

from compound_sizing import account
from research.adaptive_exit import configure, early_exit
from research.execution_cost import Costs, advance_bar
from research.scale_out import start
from research.regime_range import set_target


def distance(history, side, book=None, now=None):
    if len(history)<15:
        return None
    closes = [x[1][-1][4] for x in history]
    ranges = [max(prev, max(b[2] for b in row[1]))-min(prev, min(b[3] for b in row[1]))
              for prev,row in zip(closes[-15:-1],history[-14:])]
    atr = 10000*mean(ranges)/closes[-1]
    offset = 3 if atr<20 else 5 if atr<40 else 10
    if book is not None:
        ts,bid,ask,bids,asks = book
        if (now is None or not 0<=now-ts<=1000 or not 0<bid<ask
                or not all(isfinite(x) and x>0 for x in (bid,ask,bids,asks))):
            return None
        spread = 10000*(ask/bid-1)
        imbalance = side*(bids-asks)/(bids+asks)
        if spread>5 or imbalance<-.7:
            return None
        offset += spread/2 + max(0,-imbalance)*5
    return offset


def simulate(coin, bars, *, offset=2, trend=False, passive=False, costs=Costs(),
             depth=0, fraction=1., gate=None, books=None, policy="fixed"):
    if not (0<fraction<=1 and 0<=depth<10000 and
            (offset is None or 0<offset<10000)):
        raise ValueError("invalid fill assumptions")
    state, curve, trades = {}, [], []
    orders = rejected = 0
    cash, p = 1000., None
    for i,bar in enumerate(bars):
        t,sub,order,shock,_ = bar
        allowed = account(state,cash,t)
        if p is None and allowed and order and not (trend and order["regime"]=="range"):
            side = order["side"]
            dist = offset
            if offset is None:
                book = None if books is None else books.get(t)
                dist = distance(bars[max(0,i-15):i],side,book,t)
                if books is not None and book is None:
                    dist = None
            price = sub[0][1]*(1-side*(dist or 0)/10000)
            if (dist is None or (books is not None and offset is None and
                    (price>=book[2] if side==1 else price<=book[1]))
                    or (gate and not gate(t,order))):
                rejected += 1
            else:
                orders += 1
                for ts,_,h,low,c in sub:
                    if side*(price-(low if side==1 else h)) > price*depth/10000:
                        p = start(dict(order,entry=price),coin,"T10",cash,ts)
                        configure(p,bars[max(0,i-16):i],policy)
                        set_target(p,order)
                        p["margin"] *= fraction
                        p.update(offset_bp=dist, fraction=fraction, signal=t,
                                 markout_bp=10000*side*(c/price-1))
                        break
        nav = cash
        if p:
            early = early_exit(p,bars[max(0,i-16):i],t) if p["start"]<t else None
            done = advance_bar(p,bar,costs,early=early,last=i==len(bars)-1,passive=passive,depth=depth)
            if done:
                nav = cash = cash+done["pnl"]
                trades.append(dict(done,cash=cash))
                state["losses"] = state["losses"]+1 if done["pnl"] < -1e-9 else 0
                p = None
            else:
                nav += costs.settle(p,sub[-1][4])["pnl"]
        curve.append(nav)
    return dict(curve=curve,trades=trades,orders=orders,rejected=rejected)
