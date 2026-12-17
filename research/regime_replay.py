"""Run one-bar maker orders on confirmed 15m history, with optional regime holding."""
import json
from bisect import bisect_right
from pathlib import Path

from compound_sizing import COST, account, hit, plan, target_price
from maker_entry import MAKER_COST, crossed
from range_signal import BAR, regime_entry, signal
from range_worker import exit_reason
from research.range_replay import replay


def simulate(data, pct=10, reversal=False, *, leverage=3):
    rows, funding = data["klines"], data["fundingRate"]
    ts = [x[0] for x in funding]
    if (len(rows) < 97 or not ts or ts[0] > rows[96][0] or ts[-1] < rows[-1][0]-43200000
            or any(not 0 < b-a <= 43200000 for a, b in zip(ts, ts[1:]))
            or any(b[0]-a[0] != BAR for a, b in zip(rows, rows[1:]))):
        raise ValueError("incomplete history")
    cash = peak = 1000.
    dd = 0.
    state, trades, orders, curve = {}, [], [], []
    p = None
    for i in range(96, len(rows)):
        now, o, high, low, close, _ = rows[i]
        s = signal(rows[i-96:i], now)
        if abs(o/s["close"]-1) >= .01:
            s.update(regime="shock", side=0)
        j = bisect_right(ts, now)
        permitted = account(state, cash, now)
        reason = price = None
        if p:
            if pct:
                p["target"] = target_price(p["entry"], p["side"], leverage, pct,
                                           p["funding"]/(p["entry"]*p["qty"]))
            reason = exit_reason(p, o, s, now)
            if reason:
                price = o
        elif permitted:
            if pct:
                s = regime_entry(s, pct, reversal)
            s.update(maker=True, entry_funding=funding[j-1][1])
            order = plan(s, o, cash, cash, leverage)
            if order:
                filled = crossed(order, high, low)
                orders.append(dict(order, sent=now, filled=filled))
                if filled:
                    p = dict(order, opened=now, funding=0.)
                    if pct:
                        p["target"] = target_price(p["entry"], p["side"], leverage, pct)
        if p and price is None:
            price = hit(p, o, high, low)
            if price == p["target"] and p["opened"] == now:
                price = None  # Intrabar high/low may predate the entry.
            if price is not None:
                reason = "target" if price == p["target"] else "stop"
        if p and price is None:
            for _, rate in funding[j:bisect_right(ts, now+BAR)]:
                p["funding"] += p["side"]*rate*p["qty"]*close
            if i == len(rows)-1:
                price, reason = close, "end"
        if price is not None:
            cost = p["qty"]*(MAKER_COST*p["entry"]+COST*price)
            gross = p["qty"]*(price-p["entry"])*p["side"]
            pnl = gross-cost-p["funding"]
            cash += pnl
            trades.append(dict(p, exit=price, ended=now, reason=reason, gross=gross,
                               cost=cost, pnl=pnl, roi=100*pnl/p["margin"], cash=cash))
            state["losses"] = state["losses"]+1 if pnl < 0 else 0
            p = None
        nav = cash if not p else cash+p["side"]*(close-p["entry"])*p["qty"]-p["funding"]-MAKER_COST*p["entry"]*p["qty"]
        curve.append(nav)
        peak = max(peak, nav)
        dd = max(dd, 1-nav/peak)
    return dict(cash=cash, drawdown_pct=100*dd, trades=trades, orders=orders, curve=curve)


def compare(data):
    result = {"baseline": replay(data), "maker": simulate(data, None)}
    for pct in (5, 10):
        for reverse in (False, True):
            name = str(pct) + ("R" if reverse else "")
            result[name] = simulate(data, pct, reverse)
    return result


if __name__ == "__main__":
    for coin in ("BTC", "XRP", "ETH"):
        source = Path("data/quarter")/(coin+".json")
        results = compare(json.loads(source.read_bytes()))
        source.with_suffix(".comparison.json").write_text(json.dumps(results, allow_nan=False))
        for name, r in results.items():
            print(coin, name, len(r.get("orders", [])), len(r["trades"]),
                  round(r["cash"], 3), round(r["drawdown_pct"], 2), flush=True)
