"""Compare fixed risk budgets without rescaling P&L by leverage."""
import hashlib
import json
from pathlib import Path
from research.range_replay import replay
from research.range_source import FILE


def compare(data, gate=None):
    results = []
    for leverage in (3, 4, 5):
        result = replay(data, leverage, gate)
        trades = result.pop("trades")
        result.update(peak_margin=max((p["margin"] for p in trades), default=0),
                      wins=sum(p["pnl"]>0 for p in trades),
                      funding_paid=sum(p["funding"] for p in trades))
        results.append(result)
    return results


if __name__ == "__main__":
    raw = FILE.read_bytes()
    result = dict(sha256=hashlib.sha256(raw).hexdigest(), results=compare(json.loads(raw)))
    Path("research/output/range_comparison.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(result)
