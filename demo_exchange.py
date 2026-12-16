"""Explicit isolated Binance demo connection, never reads production credentials."""
import os
from urllib.parse import urlsplit

import ccxt

HOST = "https://demo-fapi.binance.com"


class DemoExchange(ccxt.binanceusdm):
    @staticmethod
    def enabled():
        return os.getenv("HOYA_DEMO_ENABLED") == "true"

    def fetch(self, url, *args, **kwargs):
        parts = urlsplit(url)
        if not self.enabled() or parts.scheme != "https" or parts.netloc != "demo-fapi.binance.com" or not parts.path.startswith("/fapi/"):
            raise PermissionError("demo host required")
        return super().fetch(url, *args, **kwargs)


def connect_demo():
    if not DemoExchange.enabled():
        raise PermissionError("demo disabled")
    ex = DemoExchange(dict(apiKey=os.environ["BINANCE_DEMO_KEY"], secret=os.environ["BINANCE_DEMO_SECRET"],
                           options=dict(fetchCurrencies=False, fetchMarkets={"types":["linear"]})))
    ex.urls["api"] = {"fapi"+kind+suffix: HOST+"/fapi/v"+version
                      for kind in ("Private","Public") for suffix,version in (("", "1"),("V2","2"),("V3","3"))}
    ex.check_required_credentials()
    ex.load_markets()
    return ex
