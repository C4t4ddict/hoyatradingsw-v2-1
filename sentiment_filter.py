"""Optional entry filter. Fear & Greed Index by Alternative.me."""
import math
import requests


def permits(side, now, funding, sentiment, *, historical=False):
    ts, rate = funding
    published, index = sentiment
    delay = 86400000 if historical else 0
    if not (0 <= now-ts <= 43200000 and delay <= now-published <= delay+129600000
            and 0 <= index <= 100 and math.isfinite(rate)):
        return False
    return 15 < index < 85 and side*rate < .0005


def read(url, **params):
    r = requests.get(url, params=params, timeout=4)
    r.raise_for_status()
    return r.json()


def fear(limit=1):
    return sorted((int(x["timestamp"])*1000, int(x["value"]))
                  for x in read("https://api.alternative.me/fng/", limit=limit)["data"])


def filter_entry(s, now):
    try:
        item = read("https://fapi.binance.com/fapi/v1/fundingRate", symbol="BTCUSDT", limit=1)[0]
        funding = int(item["fundingTime"]), float(item["fundingRate"])
        sentiment = fear()[-1]
        ok = permits(s["side"], now, funding, sentiment)
        return dict(s, side=s["side"] if ok else 0, fear=sentiment[1], funding=funding[1],
                    filter_status="allowed" if ok else "blocked")
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
        return dict(s, side=0, filter_status="unavailable")
