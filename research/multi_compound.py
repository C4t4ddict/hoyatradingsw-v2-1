"""Shared paper ledger. Candidates ranked before inspecting this bar's fills."""
from collections import Counter, deque
from statistics import correlation, StatisticsError

from compound_sizing import account
from research.adaptive_exit import configure
from research.execution_cost import Costs, advance_bar
from research.regime_range import set_target
from research.scale_out import start
from research.timeframe72 import fill


def blocked(p, reserved, equity, returns):
    total = [*reserved,p]
    if sum(x["margin"] for x in total)>.20*equity+1e-9:
        return "margin"
    if sum(x["margin"]*x["loss"]/100 for x in total)>.005*equity+1e-9:
        return "risk"
    for other in reserved:
        a,b = returns[other["coin"]],returns[p["coin"]]
        if min(len(a),len(b))<96:
            return "warmup"
        try:
            if correlation(a,b)*other["side"]*p["side"]>=.8:
                return "correlated"
        except StatisticsError:
            return "flat"
    return None


def portfolio(feeds, *, gates=None, swing=False, trend=False, costs=Costs(), depth=0, ledger=None,
              risk=.0015):
    if not 0 < risk <= .0015:
        raise ValueError("invalid risk budget")
    state = {} if ledger is None else ledger
    initial = cash = nav = state.get("cash",3000.)
    positions,prev = {},{}
    returns = {k:deque(maxlen=96) for k in feeds}
    curve,trades = [],[]
    reasons = Counter()
    size = len(next(iter(feeds.values())))
    orders = 0
    last = state.get("last")
    for i,group in enumerate(zip(*feeds.values(),strict=True)):
        t = group[0][0]
        if any(x[0]!=t for x in group) or (last is not None and t-last!=900000):
            raise ValueError("unaligned portfolio")
        last = t
        equity = min(nav,cash)
        candidates = []
        if account(state,nav,t):
            for k,bar in zip(feeds,group):
                order = bar[2]
                if k in positions or not order or bar[3] or (trend and order["regime"]=="range"):
                    continue
                score = order.get("net_bps",0.)
                if gates:
                    if not gates[k](t,order):
                        reasons["edge"] += 1
                        continue
                    score = gates[k].log[-1]["net_bp"]
                candidates.append((-score,k,order))
        reserved = list(positions.values())
        for _,k,order in sorted(candidates):
            rule = (5,1.) if "activation" in order and k not in ("BTC","XRP") else None
            p = start(order,k,"T10",equity,t,risk,rule=rule)
            if "activation" in order:
                p["activation"] = order["activation"]
            if swing and order["regime"]!="range":
                configure(p,feeds[k][max(0,i-16):i],"swing")
            set_target(p,order)
            p["margin"] = min(p["margin"],100*risk*equity/p["loss"])
            reason = blocked(p,reserved,equity,returns)
            if reason:
                reasons[reason] += 1
                continue
            orders += 1
            reserved.append(p)
        for p in reserved[len(positions):]:
            k = p["coin"]
            ts = fill(feeds[k][i][1],p["side"],p["entry"],depth)
            if ts is not None:
                p["start"] = ts
                positions[k] = p
        completed = []
        unrealized = 0.
        for k,bar in zip(feeds,group):
            c = bar[1][-1][4]
            if k in prev:
                returns[k].append(c/prev[k]-1)
            prev[k] = c
            if k in positions:
                p = positions[k]
                done = advance_bar(p,bar,costs,last=i==size-1)
                if done:
                    completed.append(done)
                    del positions[k]
                else:
                    unrealized += costs.settle(p,c)["pnl"]
        for trade in sorted(completed,key=lambda x:(x["end"],x["coin"])):
            cash += trade["pnl"]
            trades.append(dict(trade,cash=cash))
            state["losses"] = state["losses"]+1 if trade["pnl"] < -1e-9 else 0
        nav = cash+unrealized
        curve.append(nav)
    if positions or abs(cash-initial-sum(x["pnl"] for x in trades))>1e-7:
        raise ValueError("invalid final balance")
    state.update(cash=cash,last=last)
    return curve,trades,orders,reasons
