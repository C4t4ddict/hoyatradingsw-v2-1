"""One-bar, post-only entry. Never chase a missed order."""
import time


MAKER_COST = .0002
OFFSET = .0002


def limit_price(mark, side):
    return mark*(1-side*OFFSET)


def crossed(order, high, low):
    return low < order["entry"] if order["side"] == 1 else high > order["entry"]


def post_only(ex, symbol, pair, order, qty, client_id):
    price = ex.price_to_precision(symbol, order["entry"])
    if (float(price)-order["entry"])*order["side"] > 0:
        # Do not round toward the market.
        tick = float(ex.market(symbol)["precision"]["price"])
        price = ex.price_to_precision(symbol, order["entry"]-order["side"]*tick)
    if not float(price) > 0 or (float(price)-order["entry"])*order["side"] > 0:
        raise ValueError("unsafe limit rounding")
    params = dict(symbol=pair, origClientOrderId=client_id)
    end = order["expires"]
    if time.time()*1000 >= end:
        return None
    result = {}
    try:
        result = ex.request("order", "fapiPrivate", "POST", dict(
            symbol=pair, type="LIMIT", timeInForce="GTX", price=price, quantity=qty,
            side="BUY" if order["side"] == 1 else "SELL",
            newClientOrderId=client_id, newOrderRespType="RESULT"))
        while result["status"] == "NEW" and time.time()*1000 < end:
            time.sleep(.5)
            result = ex.request("order", "fapiPrivate", "GET", params)
    except (Exception, KeyboardInterrupt):
        # Resolve by client ID. Never retry the write after a lost response.
        result = {}
    if result.get("status") in (None, "NEW", "PARTIALLY_FILLED"):
        try:
            ex.request("order", "fapiPrivate", "DELETE", params)
        except Exception:
            pass  # A fill can race the cancellation.
        result = ex.request("order", "fapiPrivate", "GET", params)
    if result["status"] not in ("FILLED", "CANCELED", "EXPIRED", "EXPIRED_IN_MATCH"):
        raise RuntimeError("maker order unresolved")
    filled = float(result["executedQty"])
    if not 0 <= filled <= float(qty):
        raise RuntimeError("unexpected maker size")
    return result if filled else None
