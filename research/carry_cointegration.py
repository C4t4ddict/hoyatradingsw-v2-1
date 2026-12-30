"""Daily two-step residual screen with frozen intraday spread parameters."""
from collections import defaultdict
from dataclasses import asdict, dataclass
from math import log
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit, verify
from research.carry_pairs import DAY, HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p77"
MODES = ("Loose", "Equal", "Hedge")
SPAN = 6*HOUR
N = 7*96


@dataclass(frozen=True)
class Signal:
    first: str
    second: str
    alpha: float
    beta: float
    sd: float
    stat: float
    half: float
    z: float

    @property
    def legs(self):
        return (self.first, self.second) if self.z < 0 else (self.second, self.first)


def fit(prices):
    """Columns are log prices. DF regression uses no constant on OLS residuals."""
    if len(prices) != N or not np.isfinite(prices).all():
        raise ValueError("incomplete training window")
    mean = prices.mean(axis=0)
    centered = prices-mean
    i, j = np.triu_indices(len(mean), 1)
    y, x = centered[:, i], centered[:, j]
    with np.errstate(divide="ignore", invalid="ignore"):
        beta = (x*y).sum(axis=0)/(x*x).sum(axis=0)
        e = y-beta*x
        prev, diff = e[:-1], np.diff(e, axis=0)
        ss = (prev*prev).sum(axis=0)
        slope = (prev*diff).sum(axis=0)/ss
        error = diff-slope*prev
        t = slope*np.sqrt(ss*(N-2)/(error*error).sum(axis=0))
        half = -15*log(2)/np.log1p(slope)
        sd = e.std(axis=0)
    good = ((beta >= .75) & (beta <= 1.33) & (half >= 30) & (half <= 360)
            & np.isfinite(t) & (sd > 1e-8))
    alpha = mean[i]-mean[j]*beta
    return zip(*(v[good] for v in (i, j, alpha, beta, sd, t, half)))


def schedule(frames, history, begin, end):
    data = {}
    for c, frame in sorted(frames.items()):
        f = pd.concat([history[c], frame]) if c in history else frame
        if not np.all(np.diff(f.index) == STEP) or f.index[0] % DAY:
            raise ValueError("discontinuous input")
        valid = f.fresh & f.close.gt(0) & f.volume.gt(0)
        block = pd.DataFrame(dict(price=np.log(f.close.where(valid)),
                                  liquid=f.volume.where(valid).rolling(288).sum().ge(1e7),
                                  full=valid.rolling(3).sum().eq(3))).iloc[2::3].copy()
        block.index += STEP
        data[c] = block
    prices = pd.DataFrame({c: x.price.where(x.full) for c, x in data.items()})
    liquid = pd.DataFrame({c: x.liquid for c, x in data.items()})
    events = defaultdict(list)
    for day in range(begin-begin % DAY, end, DAY):
        past = prices.loc[day-7*DAY+3*STEP:day]
        if len(past) != N:
            continue
        cols = past.columns[past.notna().all() & liquid.loc[day].eq(True)]
        future = prices.loc[day:day+DAY, cols]
        values = future.to_numpy()
        for i, j, a, b, sd, stat, half in fit(past[cols].to_numpy()):
            z = (values[:, i]-a-b*values[:, j])/sd
            cross = ((abs(z[:-1]) < 2.5) & (abs(z[1:]) >= 2.5)
                     & (abs(z[1:]) < 4) & (abs(z[1:])*sd >= .01))
            for k in np.flatnonzero(cross)+1:
                t = int(future.index[k])
                if begin <= t and t+SPAN <= end:
                    events[t].append(Signal(cols[i], cols[j], a, b, sd, stat, half, z[k]))
    return events


class Spread(Pairs):
    size = .005
    equal_units = False

    def enter(self, rows, offers, t):
        for s in sorted(offers, key=lambda x: -abs(x.z)*x.sd):
            if self.phase != "Loose" and s.stat > -4.5:
                continue
            old = len(self.positions)
            super().enter(rows, [(abs(s.z)*s.sd, *s.legs)], t)
            if len(self.positions) == old:
                continue
            p = self.positions[-1]
            p.model = s
            if self.phase != "Equal":
                ratio = s.beta if p.long == s.first else 1/s.beta
                p.qty_l /= max(1., ratio)
                p.qty_s *= min(1., ratio)
                if min(p.price_l*p.qty_l, p.price_s*p.qty_s) < 5:
                    self.positions.pop()

    def exit_signal(self, p, rows, t, net):
        if hasattr(p, "scheduled"):
            return p.scheduled
        if t+STEP-p.start >= SPAN:
            return "timeout"
        s = p.model
        z = (log(rows[s.first].close)-s.alpha-s.beta*log(rows[s.second].close))/s.sd
        remaining = z*np.sign(s.z)
        if remaining <= .5:
            p.scheduled = "revert"
        elif remaining >= 4:
            p.scheduled = "break"
        return ""


def validate(g, r, discount):
    ratio = np.where(g.long == g['first'], g.beta, 1/g.beta)
    verify(g, r, discount, short_ratio=1. if r.phase == "Equal" else ratio)
    stops = g[g.reason == "lock"]
    if (bool(r.halted) != (r.dd >= 2) or bool(r.halted) != (not stops.empty)
            or (not stops.empty and stops.end.min() != g.end.max())):
        raise ValueError("drawdown lock")
    minutes = (pd.to_datetime(g.end)-pd.to_datetime(g.start)).dt.total_seconds()/60
    if (not r.safe or minutes.gt(360).any() or (g.net.lt(0) & ~g.pause).any()
            or (r.phase != "Loose" and g.stat.gt(-4.5).any())
            or (g.qty_l*g.long_entry < 5-1e-8).any() or (g.qty_s*g.short_entry < 5-1e-8).any()):
        raise ValueError("spread constraints")
    np.testing.assert_allclose(g.score, abs(g.z)*g.sd)
    np.testing.assert_allclose(np.maximum(g.qty_l*g.long_entry, g.qty_s*g.short_entry),
                               g.before*.005*np.where(g.probe, .5, 1.))


def run(out):
    names = manifest()
    results, signals = [], []
    for period, start, stop in PERIODS:
        books = [Spread(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        history = {}
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            frames = {c: market(c, m, end) for c in names[m]}
            events = schedule(frames, history, begin, end)
            history = {c: f.tail(7*288).copy() for c, f in frames.items()}
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                offers = events.get(t, ())
                for s in offers:
                    signals.append(dict(period=period, start=stamp(t), long=s.legs[0],
                                        short=s.legs[1], **asdict(s)))
                for b in books:
                    b.step(rows, offers, t, frames.keys() if t+STEP == end else ())
            print(m, len(signals), [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    signals = pd.DataFrame(signals)
    path = DEST/"journal.csv"
    j = pd.read_csv(path).merge(signals, on=["period", "start", "long", "short"],
                                how="left", validate="many_to_one")
    if j.beta.isna().any():
        raise ValueError("missing entry signal")
    j.to_csv(path, index=False)
    audit(out, DEST, MODES, verifier=validate)
    j.groupby(["period", "phase", "bp", "reason"]).agg(
        trades=("net", "size"), gross=("gross", "sum"), funding=("funding", "sum"),
        cost=("cost", "sum"), net=("net", "sum")).to_csv(out/"exits.csv")
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    signals.to_csv(out/"signals.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase77"))
