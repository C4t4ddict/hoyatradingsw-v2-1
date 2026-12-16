"""Closed signal, next open proxy. Stop wins on ambiguous bars."""
import json
from bisect import bisect_right

from compound_sizing import COST, MIN_NET_BPS, account, hit, plan
from range_signal import BAR, signal
from range_worker import exit_reason
from research.range_source import FILE


def replay(data, leverage=3, gate=None, *, min_net_bps=MIN_NET_BPS, estimates=None):
    rows, funding = data["klines"], data["fundingRate"]
    ts = [x[0] for x in funding]
    if len(rows)<97 or not ts or ts[0]>rows[96][0] or ts[-1]<rows[-1][0]-43200000 or any(
            not 0 < b-a <= 43200000 for a,b in zip(ts, ts[1:])):
        raise ValueError("insufficient funding coverage")
    cash = high_water = 1000.
    state = {}
    p = None
    trades = []
    dd = 0.
    for i in range(96,len(rows)):
        now, o, high, low, close, _ = rows[i]
        s = signal(rows[i-96:i], now)
        if abs(o/s["close"]-1) >= .01:
            s.update(regime="shock", side=0)
        j = bisect_right(ts, now)
        allowed = account(state, cash, now)
        price = None
        if p:
            if exit_reason(p, o, s, now):
                price = o
        elif allowed and (gate is None or gate(s, now, funding[j-1])):
            s.update(entry_funding=funding[j-1][1], min_net_bps=min_net_bps)
            metrics = {}
            p = plan(s, o, cash, cash, leverage, metrics=metrics)
            if metrics and estimates is not None:
                estimates.append(metrics)
            if p:
                p.update(opened=now, funding=0.)
        if not p:
            continue
        if price is None:
            price = hit(p,o,high,low)
        if price is None and i == len(rows)-1:
            price = close
        if price is None:
            for _, rate in funding[j:bisect_right(ts, now+BAR)]:
                p["funding"] += p["side"]*rate*p["qty"]*close
        else:
            pnl = p["qty"]*((price-p["entry"])*p["side"]-COST*(price+p["entry"]))-p["funding"]
            trades.append(dict(**p, exit=price, pnl=pnl, ended=now))
            cash += pnl
            state["losses"] = state["losses"]+1 if pnl<0 else 0
            p = None
        nav = cash if not p else cash+p["side"]*(close-p["entry"])*p["qty"]-p["funding"]
        high_water = max(high_water, nav)
        dd = max(dd, 1-nav/high_water)
    return dict(leverage=leverage, cash=cash, return_pct=(cash/1000-1)*100,
                drawdown_pct=100*dd, count=len(trades), trades=trades)


if __name__ == "__main__":
    print({k:v for k,v in replay(json.loads(FILE.read_bytes())).items() if k != "trades"})
