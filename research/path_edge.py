"""Estimate expected net bp on entry notional using an unfiltered T10 ledger."""
from statistics import mean


class PathGate:
    def __init__(self, trades, minimum=0., samples=12):
        self.trades = sorted(trades,key=lambda x:x["end"])
        self.minimum = minimum
        self.samples = samples
        self.log = []

    def __call__(self,t,order):
        prior = [x for x in self.trades if t-90*86400000 <= x["end"] < t
                 and x["reason"]!="end"]
        def net(x):
            return x["pnl"]*10000/(3*x["margin"])
        same = [net(x) for x in prior if x["side"]==order["side"]
                and x["regime"]==order["regime"]]
        base = mean(map(net,prior)) if prior else 0.
        estimate = (sum(same)+8*base)/(len(same)+8)
        allowed = len(same)>=self.samples and estimate>self.minimum
        self.log.append(dict(time=t,regime=order["regime"],side=order["side"],
                             count=len(same),net_bp=estimate,allowed=allowed))
        return allowed
