"""Out-of-time meta-label study on 4h BTC spot candidates, never submits orders."""
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from research.spot_source import CACHE
from research.spot_replay import validate


def label(future, distance, cost=.002):
    entry = future[0][1]
    for _, o, high, low, close, _ in future:
        if low <= entry-distance:
            exit_price = min(o, entry-distance)
            break
        if high >= entry+2*distance:
            exit_price = entry+2*distance
            break
    else:
        exit_price = future[-1][4]
    return exit_price/entry-1-cost


def study(rows):
    closes = np.array([r[4] for r in rows])
    samples = []
    for i in range(1200, len(rows)-7, 6):
        p = closes[i-1200:i+1]
        if p[-1] <= p[-541] or p[-1] <= p.mean():
            continue
        atr = np.mean([max(r[2]-r[3], abs(r[2]-rows[j-1][4]), abs(r[3]-rows[j-1][4]))
                       for j in range(i-13,i+1) for r in [rows[j]]])
        features = [p[-1]/p[-1-n]-1 for n in (6,42,180,540)] + [atr/p[-1], p[-1]/p.mean()-1]
        samples.append((i, features, label(rows[i+2:i+8], 1.5*atr)))
    cutoff = int(len(rows)*.75)
    train = [x for x in samples if x[0]+7 < cutoff]
    test = [x for x in samples if x[0] >= cutoff]
    if len(train) < 50 or len(test) < 10 or len({x[2]>0 for x in train}) < 2:
        raise ValueError("insufficient outcomes")
    model = make_pipeline(StandardScaler(), LogisticRegression())
    model.fit([x[1] for x in train], [x[2]>0 for x in train])
    probabilities = model.predict_proba([x[1] for x in test])[:,1]
    returns = np.array([x[2] for x in test])
    accepted = probabilities >= .5
    return dict(train=len(train), test=len(test), accepted=int(accepted.sum()),
                brier=float(np.mean((probabilities-(returns>0))**2)),
                mean_bps=float(returns.mean()*1e4),
                filtered_per_candidate_bps=float((returns*accepted).mean()*1e4))


if __name__ == "__main__":
    data = json.loads(CACHE.read_bytes())
    validate(data)
    print(json.dumps(study(data["BTC/USDT"])))
