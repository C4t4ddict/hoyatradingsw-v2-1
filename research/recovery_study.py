"""Compare matched paper accounts using confirmed 4h bars."""
import hashlib
import json
import subprocess
from pathlib import Path

import pandas as pd

from research.spot_source import CACHE
from research.spot_replay import replay, report


def intervals(mask):
    groups = mask.ne(mask.shift()).cumsum()
    for _, segment in mask[mask].groupby(groups):
        yield segment.index


def diagnostics(frame, key, baseline):
    nav = frame[key]
    waiting = frame[key+"_phase"].eq("waiting")
    inactive = frame[key+"_fills"].eq(0)
    episodes = []
    for index in intervals(waiting):
        first, last = index[0], index[-1]
        # Mark from the decision close until the next decision outside the block.
        end = frame.index[min(frame.index.get_loc(last)+1, len(frame)-1)]
        def change(name):
            return float(frame.at[end, name] / frame.at[first, name] - 1)
        episodes.append(dict(start=str(first), end=str(end), bars=len(index),
                             net_gap_pct_points=100*(change(key)-change(baseline))))
    fills = frame[key+"_fills"]
    probe = frame[key+"_phase"].eq("probe")
    return dict(periods=report(nav), fills=int(fills.sum()), cost_usdt=float(frame[key+"_cost"].sum()),
                waiting_bars=int(waiting.sum()), longest_wait_bars=max((r["bars"] for r in episodes), default=0),
                longest_no_fill_bars=max((len(i) for i in intervals(inactive)), default=0),
                probe_entries=int((probe & ~probe.shift(fill_value=False)).sum()),
                final_phase=frame[key+"_phase"].iloc[-1],
                last_fill_bar_end=str(fills[fills > 0].index.max()),
                delta_usdt=float(nav.iloc[-1]-frame[baseline].iloc[-1]), episodes=episodes)


def main():
    raw = CACHE.read_bytes()
    frame = replay(json.loads(raw), recovery_study=True)
    out = Path("data/recovery")
    out.mkdir(exist_ok=True)
    frame.to_csv(out / "nav.csv")
    result = dict(sha256=hashlib.sha256(raw).hexdigest(),
                  revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  start=str(frame.index[0]), end=str(frame.index[-1]), scenarios={})
    for column in frame.filter(regex="_phase$"):
        key = column.removesuffix("_phase")
        result["scenarios"][key] = diagnostics(frame, key, "paper_" + key[-1])
    (out / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
