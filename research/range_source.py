"""Public Binance BTC perpetual 15m history. Frozen UTC sample for comparisons."""
import json
from pathlib import Path
import requests

from range_signal import BAR

FILE = Path("data/range-history.json")
START = 1767225600000
END = 1797379200000


def download():
    data = {}
    for path, start in (("klines", START), ("fundingRate", START-86400000)):
        series = []
        while start < END:
            params = dict(symbol="BTCUSDT", limit=1000, startTime=start, endTime=END-1)
            if path == "klines":
                params["interval"] = "15m"
            response = requests.get("https://fapi.binance.com/fapi/v1/"+path, params=params, timeout=25)
            response.raise_for_status()
            batch = response.json()
            for item in batch:
                row = ([int(item[0]), *map(float, item[1:6])] if path == "klines" else
                       [int(item["fundingTime"]), float(item["fundingRate"])])
                if not start <= row[0] < END:
                    raise ValueError("nonmonotonic timestamp")
                start = row[0]+1
                series.append(row)
            if len(batch)<1000:
                break
        data[path] = series
    if [b[0] for b in data["klines"]] != list(range(START, END, BAR)):
        raise ValueError("missing bars")
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(data, allow_nan=False))


if __name__ == "__main__":
    download()
