"""Phase 43: hourly trend, pullback and confirmation with fixed four-hour slots."""
import numpy as np
import pandas as pd

from research.carry_pairs import DAY, HOUR, Pairs, save
from research.carry_replay import OUT, MONTHS, STEP, epoch, stamp
from research.carry_venues import PERIODS, binance

DEST = OUT/"p43"


def candidates(history, volume):
    if len(history) != 53:
        return []
    x = history.to_numpy(dtype=float)
    valid = np.isfinite(x).all(axis=0) & (x > 0).all(axis=0)
    x = x[:, valid]
    names = history.columns[valid]
    trend = x[-5]/x[0]-1
    dip = x[-1]/x[-5]-1
    turn = x[-1]/x[-2]-1
    vol = np.diff(np.log(x), axis=0).std(axis=0)
    liquid = np.array([volume.get(c, 0.) >= 10_000_000 for c in names], dtype=bool)
    good = (vol > 0) & (vol <= .03) & liquid
    longs = np.flatnonzero(good & (trend > .03) & (dip <= -.005) & (turn > 0))
    shorts = np.flatnonzero(good & (trend < -.03) & (dip >= .005) & (turn < 0))
    return [(trend[i]-trend[j], names[i], names[j]) for i in longs for j in shorts
            if .67 <= vol[i]/vol[j] <= 1.5]


class Pullback(Pairs):
    size = .005
    equal_units = False

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= 4*HOUR else ""


def run(phase, destination, universe, load_market, diagnostics=False):
    from research.carry_opportunity import slots
    checks = []
    results, ceilings = [], []
    for period, start, stop in PERIODS:
        books = [Pullback(phase, bp, STEP) for bp in (20, 30)]
        prior = pd.DataFrame()
        prior_volume = pd.DataFrame()
        for i, month in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(month), start)
            if begin >= end:
                continue
            coins = universe[month]
            frames = {c: load_market(c, month, end) for c in coins}
            for c, f in frames.items():
                sample = f.loc[begin:end-1]
                usable = sample.open.notna() & sample.close.notna()
                bad = (~np.isfinite(sample.high) | ~np.isfinite(sample.low)
                       | (sample.low <= 0) | (sample.high < sample.low))
                checks.append(dict(month=month, coin=c, bars=len(sample),
                                   missing=int((~usable).sum()), bad_marks=int((bad & usable).sum())))
            close = pd.DataFrame({c: f.close.iloc[11::12] for c, f in frames.items()})
            close = pd.concat([prior.reindex(columns=close.columns), close])
            prior = close.tail(53)
            volume = pd.DataFrame({c: f.volume for c, f in frames.items()})
            volume = pd.concat([prior_volume.reindex(columns=volume.columns), volume])
            prior_volume = volume.tail(288)
            liquid = volume.rolling(288).sum().shift()
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                offers = []
                if (t-start) % (4*HOUR) == 0:
                    history = close.loc[:t-STEP].tail(53)
                    offers = [(w, a, b) for w, a, b in candidates(history, liquid.loc[t])
                              if rows[a].fresh and rows[b].fresh]
                for book in books:
                    book.step(rows, offers, t, rows if t+STEP == end else ())
            if diagnostics:
                ceilings.extend(dict(period=period, hours=h, start=stamp(t), day=(t-start)//DAY, gain=g)
                                for h, t, g in slots(frames, begin, end, start))
            print(month, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, destination)
    pd.DataFrame(checks).to_csv(destination/"market_checks.csv", index=False)
    if diagnostics:
        pd.DataFrame(ceilings).to_csv(destination/"slots.csv", index=False)


def main():
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    universe = coverage[coverage.status == "loaded"].groupby("month").coin.agg(list)
    run(43, DEST, universe, binance, diagnostics=True)


if __name__ == "__main__":
    main()
