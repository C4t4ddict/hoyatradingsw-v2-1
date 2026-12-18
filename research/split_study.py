"""One-factor comparisons on the same quarterly signals."""
import json
from research.scale_out import COINS, ROOT, PLANS, quarter, summary
from research.conditional_edge import evaluate
from research.shared_margin import portfolio


def study(feeds, mode):
    runs, checks = zip(*(evaluate(k,v,mode) for k,v in feeds.items()))
    result = dict(edge=summary(runs), rejected=sum(not x["allowed"] for group in checks for x in group))
    for key in ("shared","adaptive"):
        run = portfolio(feeds,mode,adaptive=key=="adaptive")
        result[key] = summary([run],capital=3000.)
        result[key]["blocked"] = run["state"]["blocked"]
        result[key]["changes"] = run["state"].get("changes",[])
    return result


if __name__ == "__main__":
    feeds = {k:quarter(k) for k in COINS}
    out = ROOT/"split"
    out.mkdir(exist_ok=True)
    (out/"controls.json").write_text(json.dumps({m:study(feeds,m) for m in PLANS},allow_nan=False))
