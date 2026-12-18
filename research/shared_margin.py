"""Synchronized virtual margin ledger. No exchange write capability."""
from statistics import correlation, StatisticsError

from research.dynamic_budget import adjust
from compound_sizing import account
from maker_entry import crossed
from research.scale_out import start, update, mark


def initial(coins, cash=3000.):
    return dict(cash=cash,high=cash,positions={},closes={k:[] for k in coins},
                orders=0,blocked={},last=None)


def correlated(a,b):
    if min(len(a),len(b))<97:
        return True
    def returns(prices):
        return [y/x-1 for x,y in zip(prices,prices[1:])]
    try:
        return correlation(returns(a),returns(b)) >= .8
    except StatisticsError:
        return True


def reject(candidate, reserved, cash, closes):
    if sum(x["margin"] for x in reserved)+candidate["margin"] > .2*cash+1e-9:
        return "margin"
    if sum(x["margin"]*x["loss"]/100 for x in [*reserved,candidate]) > .005*cash+1e-9:
        return "risk"
    for x in reserved:
        if x["side"]==candidate["side"] and correlated(closes[candidate["coin"]],closes[x["coin"]]):
            return "correlation"
    return None


def step(state, batch, mode, *, last=False, budget=.0025, scale=1., adaptive=False):
    t = next(iter(batch.values()))[0]
    if (set(batch)!=set(state["closes"]) or any(b[0]!=t for b in batch.values())
            or state["last"] is not None and t-state["last"]!=900000):
        raise ValueError("misaligned batch")
    if not 0 <= budget <= .0025:
        raise ValueError("invalid risk budget")
    if adaptive:
        budget *= state.get("factor", 1.)
    positions = state["positions"]
    reserved = list(positions.values())
    submitted = []
    cash = state["cash"]
    if account(state,cash,t) and budget:
        for coin in sorted(batch):
            order=batch[coin][2]
            if coin in positions or not order:
                continue
            p=start(order,coin,mode,cash,t,budget)
            reason=reject(p,reserved,cash,state["closes"])
            if reason:
                state["blocked"][reason]=state["blocked"].get(reason,0)+1
                continue
            reserved.append(p)
            submitted.append(p)
            state["orders"]+=1
    # Do not use intrabar fills when allocating simultaneous signals.
    for p in submitted:
        sub=batch[p["coin"]][1]
        fill=next((b for b in sub if crossed(p,b[2],b[3])),None)
        if fill:
            p["start"]=fill[0]
            positions[p["coin"]]=p
    completed=[]
    unrealized=0.
    for coin in sorted(batch):
        bar=batch[coin]
        close=bar[1][-1][4]
        state["closes"][coin]=(state["closes"][coin]+[close])[-97:]
        if coin in positions:
            p=positions[coin]
            done=update(p,bar,last,scale)
            if done:
                completed.append(done)
                del positions[coin]
            else:
                unrealized+=mark(p,close,scale)
    for trade in sorted(completed,key=lambda x:x["end"]):
        state["cash"]+=trade["pnl"]
        trade["cash"]=state["cash"]
        state["losses"]=state["losses"]+1 if trade["pnl"] < -1e-9 else 0
    state["last"]=t
    if adaptive:
        adjust(state,t,state["cash"]+unrealized,completed)
    return completed,state["cash"]+unrealized


def portfolio(feeds,mode,*,scale=1.,adaptive=False):
    state=initial(feeds)
    curve,trades=[],[]
    size=len(next(iter(feeds.values())))
    for i,bars in enumerate(zip(*feeds.values(),strict=True)):
        done,nav=step(state,dict(zip(feeds,bars)),mode,last=i==size-1,scale=scale,adaptive=adaptive)
        curve.append(nav)
        trades.extend(done)
    return dict(state=state,trades=trades,curve=curve)
