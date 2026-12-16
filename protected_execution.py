"""Spot adapter for confirmed engine orders or authenticated webhooks."""
import hashlib
import math
import os

from live_controls import get_live_control_store


def from_paper(ex, order, price, stop, target, *, dry_run=True):
    if order.get("status") != "pending" or not order["risk"]["allowed"]:
        raise ValueError("no approved order")
    return execute_spot(ex, order["symbol"], order["side"], order["notional"]/price,
                        price, stop, target, order["order_id"], dry_run=dry_run)


def execute_spot(ex, symbol, side, qty, price, stop, target, key, *, dry_run=True):
    if dry_run:
        return dict(dry_run=True, symbol=symbol, side=side, amount=qty, stop=stop, target=target)
    if (os.getenv("DRY_RUN", "true").lower() != "false" or not key or ex.id != "binance"
            or side not in ("buy", "sell") or not symbol.endswith("/USDT")
            or not all(math.isfinite(x) and x > 0 for x in (qty, price, stop, target))):
        raise ValueError("invalid execution context")
    ex.load_markets()
    market = ex.market(symbol)
    quote = float(ex.fetch_ticker(symbol)["last"])
    if not market["spot"] or not abs(quote/price-1) <= .002 or ex.fetch_open_orders(symbol):
        raise ValueError("market discrepancy or pending order")
    free = ex.fetch_balance()["free"]
    amount = float(ex.amount_to_precision(symbol, qty))
    needed = amount*quote*1.002 if side == "buy" else amount
    if not 0 < needed <= free["USDT" if side == "buy" else market["base"]]:
        raise ValueError("insufficient funds")
    if not get_live_control_store().authorize_order(amount*quote)["allowed"]:
        raise PermissionError("live control")
    if side == "buy" and not stop < quote < target:
        raise ValueError("invalid protective prices")
    ref = "ht-" + hashlib.sha256(str(key).encode()).hexdigest()[:26]
    fill = ex.create_order(symbol, "market", side, amount, params={"newClientOrderId":ref})
    if side == "sell":
        return fill
    net = float(fill["filled"]) - sum(f["cost"] for f in fill.get("fees", []) if f["currency"] == market["base"])
    size = ex.amount_to_precision(symbol, net)
    try:
        ack = ex.request("orderList/oco", "private", "POST", dict(
            symbol=market["id"], side="SELL", quantity=size, listClientOrderId=ref+"-oco",
            aboveType="LIMIT_MAKER", abovePrice=ex.price_to_precision(symbol, target),
            belowType="STOP_LOSS", belowStopPrice=ex.price_to_precision(symbol, stop)))
        if len(ack.get("orders", [])) != 2:
            raise RuntimeError("unconfirmed OCO")
        return dict(fill=fill, protection=ack)
    except Exception:
        if not ex.fetch_open_orders(symbol):
            ex.create_order(symbol, "market", "sell", float(size))
        raise
