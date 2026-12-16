"""Risk budget in USDT. No increase after losses."""
import math

COST = .001  # per side including estimated slippage


def account(state, equity, now):
    if not math.isfinite(equity) or equity <= 0:
        raise ValueError("invalid equity")
    day = now // 86400000
    if state.get("day") != day:
        state.update(day=day, opening=equity, losses=0)
    state["peak"] = max(state.get("peak", equity), equity)
    return equity > max(.99*state["opening"], .95*state["peak"]) and state["losses"] < 3


def plan(s, price, equity, free, leverage):
    if leverage not in (3, 4, 5) or not all(math.isfinite(v) and v > 0 for v in (price, equity, free)):
        raise ValueError("invalid sizing input")
    side = s["side"]
    if side not in (-1, 1) or s["regime"] != "range" or abs(price/s["close"]-1) > .002:
        return None
    distance = max(.003*price, 1.5*s["atr"])
    reward = side*(s["mid"]-price)
    if distance > .012*price or reward < 1.2*distance + 2*COST*price:
        return None
    notional = min(.20*equity*leverage, .9*free*leverage, .0025*equity/(distance/price + 2*COST))
    return dict(side=side, entry=price, qty=notional/price, margin=notional/leverage,
                stop=price-side*distance, target=s["mid"], leverage=leverage)
