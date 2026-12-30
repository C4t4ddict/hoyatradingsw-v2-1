"""Shared liquidity book with past-only choices from two shadow accounts."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_liquidity import (
    HOUR, LOOKBACK, MONTHS, OUT, PERIODS, STEP, Liquidity, epoch, feature,
    groups, manifest, market, save,
)
from research.carry_liquidity_audit import check
from research.carry_pairs import DAY
from research.regime_journal import stamp

DEST = OUT/"p78"
MODES = ("Trend", "Fade", "Switch", "Inverse", "Adaptive")


def choose(phase, band, trend, fade):
    if phase in ("Trend", "Fade"):
        return phase
    if phase == "Adaptive" and min(len(trend), len(fade)) >= 10:
        a, b = (np.clip(x, -300, 300).mean() for x in (trend, fade))
        if max(a, b) <= 0:
            return "Skip"
        return "Trend" if a >= b else "Fade"
    return "Trend" if (band == "High") != (phase == "Inverse") else "Fade"


def history(log, band, lower, now):
    samples = []
    for x in reversed(log):
        if x["end"] < lower:
            break
        if x["end"] <= now and x["band"] == band:
            samples.append(10000*x["net"]/(x["qty_l"]*x["long_entry"]))
    return samples


def rank(data, bands):
    candidates = []
    for band, members in bands.items():
        for c in members:
            x = data[c]
            if abs(x.change) < max(.03, 2*x.sigma):
                continue
            for h in members:
                if abs(data[h].change) <= .01:
                    candidates.append((-abs(x.change)/x.sigma, c, abs(data[h].change), h, band))
    return sorted(candidates)


class Shared(Liquidity):
    def prepare(self, data, bands, candidates, sides):
        self.data = data
        self.cutoff = (data[bands["High"][-1]].impact+data[bands["Low"][0]].impact)/2
        self.labels = {}
        result = []
        for i, (_, c, _, h, band) in enumerate(candidates):
            side = sides[band]
            if side == "Skip":
                continue
            self.labels[c] = (band, side)
            pair = (c, h) if (data[c].change > 0) == (side == "Trend") else (h, c)
            result.append((len(candidates)-i, *pair))
        return result

    def enter(self, rows, orders, t):
        n = len(self.positions)
        super().enter(rows, orders, t)
        for p in self.positions[n:]:
            entry = self.entries[p.long, p.short]
            band, side = self.labels[entry["leader"]]
            entry.update(band=band, side=side)


def route(books, data, period, t, decisions):
    bands = groups(data)
    candidates = rank(data, bands)
    if not candidates:
        return {}
    now, lower = stamp(t), stamp(t-60*DAY)
    orders = {}
    for bp in (20, 30):
        stats = {}
        for band in bands:
            stats[band] = [history(books[tag, bp].log, band, lower, now) for tag in MODES[:2]]
            a, b = stats[band]
            if any(row[-1] == band for row in candidates):
                decisions.append(dict(period=period, bp=bp, start=now, band=band,
                                      trends=len(a), fades=len(b),
                                      trend_bp=np.clip(a, -300, 300).mean() if a else None,
                                      fade_bp=np.clip(b, -300, 300).mean() if b else None,
                                      choice=choose("Adaptive", band, a, b)))
        for phase in MODES:
            sides = {band: choose(phase, band, *stats[band]) for band in bands}
            orders[phase, bp] = books[phase, bp].prepare(data, bands, candidates, sides)
    return orders


def validate(g, r):
    if not r.safe or (g.net.lt(0) & ~g.pause).any():
        raise ValueError("risk")
    for (band, side), subset in g.groupby(["band", "side"]):
        check(subset, pd.Series(dict(phase=band+side, halted=False)))
        if r.phase != "Adaptive" and choose(r.phase, band, [], []) != side:
            raise ValueError("wrong routing")
    np.testing.assert_allclose(g.long_entry*g.qty_l, g.before*.005*np.where(g.probe, .5, 1.))
    locks = g[g.reason == "lock"]
    if bool(r.halted) != (not locks.empty) or (r.halted and locks.end.min() != g.end.max()):
        raise ValueError("account lock")


def verify_decisions(j, decisions):
    """Rebuild rolling samples from the final journals, independently of replay."""
    for (period, bp, band), d in decisions.groupby(["period", "bp", "band"]):
        now = pd.to_datetime(d.start)
        lower = now-pd.Timedelta(days=60)
        for tag in ("Trend", "Fade"):
            g = j[(j.period == period) & (j.bp == bp) & (j.band == band) & (j.phase == tag)]
            end = pd.to_datetime(g.end).sort_values()
            low, high = end.searchsorted(lower), end.searchsorted(now, side="right")
            returns = (10000*g.net/(g.qty_l*g.long_entry)).loc[end.index].clip(-300, 300)
            total = np.r_[0., returns.cumsum()]
            count = high-low
            np.testing.assert_array_equal(count, d[tag.lower()+"s"])
            mean = (total[high]-total[low])/np.where(count, count, np.nan)
            np.testing.assert_allclose(mean, d[tag.lower()+"_bp"], atol=1e-8)
        fallback = np.where(band == "High", "Trend", "Fade")
        choice = np.where(np.maximum(d.trend_bp, d.fade_bp) <= 0, "Skip",
                          np.where(d.trend_bp >= d.fade_bp, "Trend", "Fade"))
        np.testing.assert_array_equal(d.choice, np.where((d.trends < 10) | (d.fades < 10),
                                                         fallback, choice))


def review(out, decisions):
    audit(out, DEST, MODES, check=validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    j = pd.read_csv(out/"journal.csv")
    verify_decisions(j, decisions)
    keys = ["period", "bp", "start", "band"]
    routed = j[j.phase == "Adaptive"].merge(decisions, on=keys, how="left", validate="many_to_one")
    if not routed.side.eq(routed.choice).all():
        raise ValueError("adaptive mismatch")
    j.groupby(["period", "phase", "bp", "band", "side"]).agg(
        trades=("net", "size"), cost=("cost", "sum"), net=("net", "sum"),
        best=("net", "max")).to_csv(out/"contribution.csv")


def run(out):
    out.mkdir(exist_ok=True)
    universe = manifest()
    results, decisions = [], []
    for period, start, stop in PERIODS:
        books = {(mode, bp): Shared(mode, bp) for mode in MODES for bp in (20, 30)}
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            streams, next_tails, signals = {}, {}, {}
            for c in universe[m]:
                x = market(c, m, end)
                h = x[["open", "close", "volume", "fresh"]]
                if c in tails:
                    h = pd.concat([tails[c], h])
                next_tails[c] = h.tail(LOOKBACK).copy()
                f = feature(h).loc[begin:]
                for r in f[f.index % (4*HOUR) == 0].itertuples():
                    signals.setdefault(r.Index, {})[c] = r
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                orders = route(books, signals[t], period, t, decisions) if t in signals else {}
                for key, b in books.items():
                    b.step(rows, orders.get(key, ()), t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books.values()], flush=True)
        results.extend((period, start, b) for b in books.values())
    save(results, DEST)
    decisions = pd.DataFrame(decisions)
    decisions.to_csv(out/"decisions.csv", index=False)
    review(out, decisions)


if __name__ == "__main__":
    run(Path("../Phase78"))
