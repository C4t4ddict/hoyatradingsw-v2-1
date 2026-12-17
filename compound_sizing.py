"""Risk budget in USDT. No increase after losses."""
import math

from range_signal import BAR
from maker_entry import MAKER_COST, limit_price

MIN_NET_BPS = 10.0

COST = .001  # per side including estimated slippage


def account(state, equity, now):
    if not math.isfinite(equity) or equity <= 0:
        raise ValueError("invalid equity")
    day = now // 86400000
    if state.get("day") != day:
        state.update(day=day, opening=equity, losses=0)
    state["peak"] = max(state.get("peak", equity), equity)
    return equity > max(.99*state["opening"], .95*state["peak"]) and state["losses"] < 3


def hit(p, o, high, low):
    long = p["side"] == 1
    if (low <= p["stop"] if long else high >= p["stop"]):
        return min(o,p["stop"]) if long else max(o,p["stop"])
    if (high >= p["target"] if long else low <= p["target"]):
        return p["target"]


def net_expectancy(s, price, distance):
    """Return mean net return on notional across completed two-hour paths."""
    bars = s.get("history")
    funding = s.get("entry_funding")
    if not bars or len(bars) != 96 or funding is None or not math.isfinite(funding):
        return None
    # signal() validates OHLCV. Never include the entry bar in path estimates.
    if any(row[0] != s["bar"] - (96-i)*BAR for i, row in enumerate(bars)):
        return None
    side = s["side"]
    returns = []
    for i in range(89):
        entry = bars[i][1]
        trade = dict(side=side, stop=entry*(1-side*distance/price),
                     target=entry*s["mid"]/price)
        for _, o, high, low, close, _ in bars[i:i+8]:
            end = hit(trade, o, high, low)
            if end is not None:
                break
        else:
            end = close
        ratio = end/entry
        returns.append(side*(ratio-1) - (MAKER_COST if s.get("maker") else COST) - COST*ratio)
    return math.fsum(returns)/len(returns) - max(0., side*funding)


def target_price(entry, side, leverage, pct, funding_ratio=0.):
    """Solve net PnL / initial margin = pct/100, including exit notional."""
    return entry*(side + pct/(100*leverage) + MAKER_COST + funding_ratio)/(side-COST)


def plan(s, price, equity, free, leverage, *, metrics=None):
    if leverage not in (3, 4, 5) or not all(math.isfinite(v) and v > 0 for v in (price, equity, free)):
        raise ValueError("invalid sizing input")
    side = s["side"]
    pct = s.get("target_pct")
    if pct is not None:
        if pct not in (5, 10) or not s.get("maker"):
            raise ValueError("invalid maker target")
        if s["regime"] not in ("range", "up" if side == 1 else "down"):
            return None
    elif s["regime"] != "range":
        return None
    if side not in (-1, 1) or abs(price/s["close"]-1) > .002:
        return None
    if s.get("maker"):
        price = limit_price(price, side)
    if pct:
        rate = s.get("entry_funding")
        if rate is None or not math.isfinite(rate):
            return None
        target = target_price(price, side, leverage, pct, max(0., side*rate))
        s = dict(s, mid=target)
    distance = max(.003*price, 1.5*s["atr"])
    reward = side*(s["mid"]-price)
    if distance > .012*price or reward < 1.2*distance + 2*COST*price:
        return None
    minimum = s.get("min_net_bps", MIN_NET_BPS)
    if not math.isfinite(minimum) or minimum <= 0:
        raise ValueError("minimum net basis points must be positive")
    expected = net_expectancy(s, price, distance)
    if expected is None or not math.isfinite(expected):
        return None
    if metrics is not None:
        metrics.update(bar=s["bar"], side=side, net_bps=expected*10000, min_net_bps=minimum)
    if expected*10000 < minimum:
        return None
    reserve = max(0., side*s["entry_funding"])
    stop_cost = COST*(2-side*distance/price)
    risk = distance/price + max(2*COST, stop_cost) + reserve
    notional = min(.20*equity*leverage, .9*free*leverage, .0025*equity/risk)
    return dict(trail_gap=s.get("trail_gap") if pct == 10 else None,
                target_pct=pct, reversal=s.get("reversal", False), regime=s["regime"],
                maker=bool(s.get("maker")), expires=s["bar"]+BAR, net_bps=expected*10000, min_net_bps=minimum, funding_reserve=reserve,
                side=side, entry=price, qty=notional/price, margin=notional/leverage,
                stop=price-side*distance, target=s["mid"], leverage=leverage)
