"""An explicit trailing estimate. No fitted thresholds or unverified ML score."""
from functools import lru_cache
from math import isfinite

import pandas as pd

from research.carry_metrics import path
from research.carry_partial import Partial


@lru_cache(None)
def metrics(c, t):
    file, _ = path(c, t)
    if not file.exists():
        return None
    x = pd.read_csv(file)
    ts = pd.to_datetime(x.create_time)
    end = pd.Timestamp(t, unit="ms")
    past = x.loc[(ts < end) & (ts >= pd.Timestamp(t-3600000, unit="ms"))].sort_values("create_time")
    if len(past) < 4 or (end-pd.Timestamp(past.create_time.iloc[-1])).total_seconds() > 900:
        return None
    oi = past.sum_open_interest
    ratio = past.count_long_short_ratio.iloc[-1]
    if not all(isfinite(v) and v > 0 for v in (oi.iloc[0], oi.iloc[-1], ratio)):
        return None
    return oi.iloc[-1]/oi.iloc[0]-1, ratio


def persistence(r, info):
    if info is None or not all(isfinite(v) for v in (r.v30, r.v14, r.v7, r.v1, r.positive,
                                                      r.latest, r.accel, r.flow, r.basis)):
        return 0.
    oi, ratio = info
    if r.latest <= 0 or r.v1 <= 0 or r.positive < .6:
        return 0.
    # Thirty-day equivalent; cap extrapolation of short-lived extremes.
    base = .4*r.v30 + .3*r.v14*30/14 + .2*r.v7*30/7 + .1*r.v1*30
    haircut = .75 if oi < -.03 or ratio > 4 or r.flow < .25 else 1.
    if r.accel < -.5*r.latest:
        haircut *= .8
    return max(0., min(1.25*r.v30, base)*r.positive*haircut - max(0., -r.basis))


class Persistent(Partial):
    def forecast(self, c, r, t):
        info = metrics(c, t)
        forecast = persistence(r, info)
        self.events[-1].update(oi=info[0] if info else None, ratio=info[1] if info else None,
                               positive=r.positive, last_rate=r.latest, accel=r.accel, flow=r.flow,
                               basis=r.basis, payback_days=120*self.fee/forecast if forecast else None)
        return forecast


if __name__ == "__main__":
    from research.carry_stages import run
    run({31: Persistent})
