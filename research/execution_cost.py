"""T10 research ledger. Stress actual fills against unchanged T10 triggers."""
from dataclasses import dataclass
from math import isfinite

from compound_sizing import target_price
from profit_trail import net_roi
from research.adaptive_exit import protect
from research.phase7 import intrabar


@dataclass(frozen=True)
class Costs:
    # Scenario assumptions in basis points, not authenticated account rates.
    maker: float = 2
    taker: float = 5
    slip: float = 5

    def __post_init__(self):
        if not all(isfinite(x) and 0 <= x < 10000 for x in vars(self).values()):
            raise ValueError("invalid cost")

    @classmethod
    def from_rates(cls, rates, slip):
        return cls(float(rates["makerCommissionRate"])*10000,
                   float(rates["takerCommissionRate"])*10000, slip)

    def settle(self, p, price, passive=False):
        qty = p["margin"]*3/p["entry"]
        entry_fee = qty*p["entry"]*self.maker/10000
        exit_fee = qty*price*(self.maker if passive else self.taker)/10000
        slip = 0. if passive else qty*price*self.slip/10000
        funding = qty*p["entry"]*p["fund"]
        gross = qty*p["side"]*(price-p["entry"])
        cost = entry_fee+exit_fee+slip
        return dict(price=price, entry_fee=entry_fee, exit_fee=exit_fee, slip=slip,
                    funding=funding, gross=gross, cost=cost, pnl=gross-cost-funding)


def advance_bar(p, bar, costs, *, last=False, passive=False, depth=0, early=None):
    """Protect first. A weakening close can post only for the next sub-bar."""
    t, sub, _, shock, debit = bar
    side = p["side"]
    for time, o, high, low, close in sub:
        if time < p["start"]:
            continue
        bad, good = (low, high) if side == 1 else (high, low)
        limit = p.pop("pending", None)
        if time == p["start"]:
            if net_roi(p["entry"], side, 3, bad, p["fund"]) <= -p["loss"]:
                price = target_price(p["entry"], side, 3, -p["loss"], p["fund"])
                reason = "stop"
                break
            continue
        if shock and time == t:
            price, reason = o, "shock"
            break
        if early and time==t:
            price, reason = o, early
            break
        if "guard" in p and "floor_roi" not in p:
            line = target_price(p["entry"],side,3,p["guard"],p["fund"])
            if side*(bad-line)<=0:
                price = o if side*(o-line)<0 else line
                reason = "guard"
                break
        event = intrabar(p, [time,o,high,low,close], p["fund"], p.get("fixed",0))
        if event:
            roi, reason = event
            price = target_price(p["entry"], side, 3, roi, p["fund"])
            break
        protect(p,good)
        if (limit and side*(limit-o)>0 and side*(good-limit)>limit*depth/10000
                and costs.settle(p, limit, True)["pnl"] >= .10*p["margin"]):
            price, reason = limit, "maker"
            break
        if passive and "floor_roi" in p and side*(close-o)<0:
            p["pending"] = close*(1+side*.0002)
    else:
        p["fund"] += side*debit/p["entry"]
        if not last:
            return None
        price, reason = close, "end"
    result = costs.settle(p, price, reason=="maker")
    return dict(**p, **result, end=time, reason=reason, roi=100*result["pnl"]/p["margin"])
