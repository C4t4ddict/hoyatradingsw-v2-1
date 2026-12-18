"""Public warm-up history only. Leave the frozen quarter untouched."""
import json
import requests
from range_signal import BAR
from research.phase7 import COINS, ROOT
from timeframe_entry import HISTORY, validate


def download(coin):
    frozen = json.loads((ROOT/f"{coin}.json").read_bytes())["klines"]
    end = frozen[96][0]
    response = requests.get("https://fapi.binance.com/fapi/v1/klines", timeout=25,
                            params=dict(symbol=coin+"USDT", interval="15m", limit=HISTORY,
                                        startTime=end-HISTORY*BAR, endTime=end-1))
    response.raise_for_status()
    rows = [[int(x[0]), *map(float,x[1:6])] for x in response.json()]
    validate(rows, end)
    if rows[-96:] != frozen[:96]:
        raise ValueError("warm-up differs from frozen history")
    (ROOT/f"{coin}.warm.json").write_text(json.dumps(rows))
    print(coin, len(rows))


if __name__ == "__main__":
    for symbol in COINS:
        download(symbol)
