"""Dedicated one-way BTCUSDT isolated account. No automatic retries of writes."""
import os
import time

from maker_entry import post_only
from demo_exchange import DemoExchange
from compound_sizing import account, plan, target_price
from exchange import get_exchange
from live_controls import get_live_control_store

PAIR = "BTCUSDT"
SYMBOL = "BTC/USDT:USDT"


def connect():
    if (os.getenv("DRY_RUN", "true").lower() != "false"
            or os.getenv("BINANCE_TESTNET", "true").lower() != "false"
            or os.getenv("EXCHANGE", "binance") != "binance"):
        raise RuntimeError("live mode disabled")
    ex = get_exchange(market_type="swap")
    ex.load_markets()
    ex.check_required_credentials()
    return ex


def flatten(ex, side, qty):
    ex.request("order", "fapiPrivate", "POST", dict(symbol=PAIR, type="MARKET",
               side="SELL" if side == 1 else "BUY", quantity=qty, reduceOnly="true",
               newOrderRespType="RESULT"))


def enter(ex, order, state, save):
    side = order["side"]
    qty = ex.amount_to_precision(SYMBOL, order["qty"])
    notional = float(qty)*order["entry"]
    if not 0 < float(qty) <= order["qty"]:
        raise ValueError("invalid quantity")
    limits = ex.market(SYMBOL)["limits"]
    if (notional < (limits["cost"]["min"] or 0)
            or float(qty) < (limits["amount"]["min"] or 0)):
        return "below_minimum"
    if isinstance(ex, DemoExchange):
        if not ex.enabled() or notional > 500:
            return "blocked"
    elif not get_live_control_store().authorize_order(notional)["allowed"]:
        return "blocked"
    triggers = [ex.price_to_precision(SYMBOL, order[k]) for k in ("stop", "target")]
    if abs(float(triggers[0])-order["entry"])/order["entry"] > .0121:
        return "stop_too_far"
    state.update(intent=True, position=dict(order, qty=qty, guards=[]))
    save("intent")
    client_id = "range-" + str(state["last"])
    if order.get("maker"):
        fill = post_only(ex, SYMBOL, PAIR, order, qty, client_id)
        if fill is None:
            state.update(intent=False, position=None)
            save("cancel")
            return "cancel"
        qty = fill["executedQty"]
        state["position"].update(qty=qty, opened=int(time.time()*1000))
    try:
        if not order.get("maker"):
            fill = ex.request("order", "fapiPrivate", "POST", dict(symbol=PAIR, type="MARKET",
                          side="BUY" if side == 1 else "SELL", quantity=qty,
                          newClientOrderId="range-" + str(state["last"]), newOrderRespType="RESULT"))
        if ((not order.get("maker") and fill["status"] != "FILLED")
                or float(fill["executedQty"]) != float(qty) or not float(fill["avgPrice"]) > 0):
            raise RuntimeError("incomplete fill")
        state["position"]["entry"] = float(fill["avgPrice"])
        if order.get("target_pct"):
            p = state["position"]
            p["margin"] = float(qty)*p["entry"]/p["leverage"]
            p["target"] = target_price(p["entry"], side, p["leverage"], p["target_pct"],
                                       p["funding_reserve"])
            triggers[1] = ex.price_to_precision(SYMBOL, p["target"])
        kinds = ("STOP_MARKET",) if order.get("trail_gap") else ("STOP_MARKET", "TAKE_PROFIT_MARKET")
        for kind, trigger in zip(kinds, triggers):
            ack = ex.request("algoOrder", "fapiPrivate", "POST", dict(
                symbol=PAIR, algoType="CONDITIONAL", type=kind, workingType="MARK_PRICE",
                side="SELL" if side == 1 else "BUY", quantity=qty, reduceOnly="true", triggerPrice=trigger))
            state["position"]["guards"].append(str(ack["algoId"]))
            save("guard")
            if ack.get("algoStatus") != "NEW":
                raise RuntimeError("unconfirmed guard")
        state["intent"] = False
        save("protected")
        return "enter"
    except BaseException:
        state["intent"] = True
        flatten(ex, side, qty)
        raise


def raise_guard(ex, p, price, save):
    """Never cancel the last stop before confirming its replacement."""
    if "trail_price" not in p:
        return
    side = p["side"]
    trigger = ex.price_to_precision(SYMBOL, p["trail_price"])
    level = float(trigger)
    if (level-p["stop"])*side <= 0 or (price-level)*side <= 0:
        # An exact first touch cannot have a stop on the current mark.
        return
    old, = p["guards"]
    ack = ex.request("algoOrder", "fapiPrivate", "POST", dict(
        symbol=PAIR, algoType="CONDITIONAL", type="STOP_MARKET", workingType="MARK_PRICE",
        side="SELL" if side == 1 else "BUY", quantity=p["qty"], reduceOnly="true",
        triggerPrice=trigger))
    if ack.get("algoStatus") != "NEW" or str(ack["algoId"]) == old:
        raise RuntimeError("unconfirmed trailing guard")
    p["guards"].append(str(ack["algoId"]))
    save("guard_overlap")
    ex.request("algoOrder", "fapiPrivate", "DELETE", {"algoId": old})
    p["guards"].remove(old)
    p["stop"] = level
    save("guard_raised")


def live(ex, state, now, s, price, leverage, save, exit_reason):
    if state.get("intent"):
        raise RuntimeError("unresolved order: reconcile account")
    positions = ex.request("positionRisk", "fapiPrivateV2", "GET", {"symbol": PAIR})
    if len(positions) != 1 or positions[0]["positionSide"] != "BOTH":
        raise RuntimeError("one-way mode required")
    pos = positions[0]
    size = float(pos["positionAmt"])
    p = state.get("position")
    if size and (not p or size != p["side"]*float(p["qty"])):
        raise RuntimeError("unmanaged position")
    guards = ex.request("openAlgoOrders", "fapiPrivate", "GET", {"symbol": PAIR})
    ids = {str(g["algoId"]) for g in guards}
    if size:
        if p.get("trail_gap"):
            due = p.get("next_funding")
            if (due and p["opened"] < due <= now and s.get("next_funding", 0) > now
                    and "entry_funding" in s):
                p["funding"] += p["side"]*float(p["qty"])*price*s["entry_funding"]
                p["next_funding"] = s["next_funding"]
        reason = exit_reason(p, price, s, now)
        liquidation = float(pos["liquidationPrice"])
        required = 1 if p.get("trail_gap") else 2
        if (reason or len(p["guards"]) != required or not set(p["guards"]) <= ids
                or abs(price-liquidation)/price < .10 or pos["marginType"] != "isolated"):
            flatten(ex, p["side"], p["qty"])
            return "closing"
        if p.get("trail_gap"):
            try:
                raise_guard(ex, p, price, save)
            except BaseException:
                flatten(ex, p["side"], p["qty"])
                raise
        return "protected"
    wallet = next(b for b in ex.request("balance", "fapiPrivateV3", "GET", {}) if b["asset"] == "USDT")
    cash = float(wallet["balance"])
    state["cash"] = cash
    if p:
        for algo in ids.intersection(p["guards"]):
            ex.request("algoOrder", "fapiPrivate", "DELETE", {"algoId": algo})
        pnl = cash-p["before"]
        account(state, cash, now)
        state.update(position=None, losses=state["losses"]+1 if pnl < 0 else 0,
                     last=s["bar"], trade=dict(**p, pnl=pnl))
        return "exit"
    if (not account(state, cash, now) or state.get("last") == s["bar"] or not s["side"]
            or ids or now-s["bar"] >= 90000):
        return "hold"
    if (pos["marginType"] != "isolated" or int(pos["leverage"]) != leverage
            or str(pos["isAutoAddMargin"]).lower() != "false"
            or ex.request("openOrders", "fapiPrivate", "GET", {"symbol": PAIR})):
        raise RuntimeError("check isolated leverage, auto margin and open orders")
    order = plan(s, price, cash, float(wallet["availableBalance"]), leverage, metrics=state.setdefault("last_estimate", {}))
    if not order or not 0 <= time.time()*1000-now < 10000:
        return "hold"
    state["last"] = s["bar"]
    if order.get("trail_gap"):
        order.update(funding=0., next_funding=s.get("next_funding"))
    return enter(ex, dict(order, opened=now, before=cash), state, save)

