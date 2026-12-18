"""As-of estimates from a separate, unfiltered shadow account."""
from statistics import mean

from research.scale_out import replay


def estimate(completed, t, order, *, lookback_days=90):
    past = [x for x in completed if t-lookback_days*86400000 <= x["end"] < t
            and x["reason"] != "end"]
    same = [x["roi"] for x in past if x["side"] == order["side"]
            and x["regime"] == order["regime"]]
    prior = mean(x["roi"] for x in past) if past else 0.
    edge = (sum(same)+8*prior)/(len(same)+8)
    return dict(samples=len(same),expected_roi=edge,allowed=len(same)<8 or edge>0)


def filter_bars(bars, shadow):
    output, checks = [], []
    for t,sub,order,shock,debit in bars:
        if order:
            result = estimate(shadow,t,order)
            checks.append(dict(t=t,**result))
            if not result["allowed"]:
                order = None
        output.append((t,sub,order,shock,debit))
    return output,checks


def evaluate(coin, bars, mode):
    shadow = replay(coin,bars,mode)
    filtered,checks = filter_bars(bars,shadow["trades"])
    return replay(coin,filtered,mode),checks
