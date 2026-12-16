"""Lag daily index one full day to avoid same-day publication assumptions."""
import json
from bisect import bisect_right
from research.range_replay import replay
from research.range_source import FILE
from sentiment_filter import fear, permits


if __name__ == "__main__":
    series = fear(500)
    dates = [x[0] for x in series]

    def gate(s, now, funding):
        i = bisect_right(dates, now-86400000)
        return i > 0 and permits(s["side"], now, funding, series[i-1], historical=True)

    result = replay(json.loads(FILE.read_bytes()), gate=gate)
    result.pop("trades")
    print("Fear & Greed Index by Alternative.me", result)
