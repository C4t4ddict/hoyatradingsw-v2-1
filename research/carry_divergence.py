"""Paired perpetual dislocations, evaluated in both directions without parameter search."""
import numpy as np
import pandas as pd

from research.carry_pairs import HOUR, Pairs, save
from research.carry_replay import OUT, MONTHS, STEP, epoch
from research.carry_venues import PERIODS, binance

DEST = OUT/"p42"


def crossings(history):
    """Last row is the signal close, all earlier rows define the reference."""
    if len(history) != 121:
        return []
    x = history.to_numpy(dtype=float)
    valid = np.isfinite(x).all(axis=0) & (x > 0).all(axis=0)
    if valid.sum() < 2:
        return []
    names = history.columns[valid]
    log = np.log(x[:, valid])
    base = log[:-1]
    returns = np.diff(base, axis=0)
    vol = returns.std(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        corr = np.corrcoef(returns.T)
    pairs = []
    for i, j in zip(*np.where(np.triu(corr >= .75, 1))):
        if not (0 < vol[i] and .8*vol[i] <= vol[j] <= 1.25*vol[i]):
            continue
        ratio = base[:, i]-base[:, j]
        center, sigma = ratio.mean(), ratio.std()
        gap = log[-1, i]-log[-1, j]-center
        if not (.03 <= abs(gap) <= .12 and abs(ratio[-1]-center) < 2.5*sigma <= abs(gap)):
            continue
        weak, strong = (j, i) if gap > 0 else (i, j)
        pairs.append((abs(gap)*corr[i, j], names[weak], names[strong]))
    return pairs


class Divergence(Pairs):
    equal_units = False
    size = .005

    def exit_signal(self, p, rows, t, net):
        if net >= .00025*p.before:
            return "target"
        if t+STEP-p.start >= 24*HOUR:
            return "timeout"
        return ""


def main():
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    results = []
    for period, start, stop in PERIODS:
        books = [Divergence(mode, bp, STEP) for mode in ("reverse", "follow") for bp in (20, 30)]
        prior = pd.DataFrame()
        for i, month in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(month), start)
            if begin >= end:
                continue
            coins = coverage[(coverage.month == month) & (coverage.status == "loaded")].coin
            frames = {c: binance(c, month, end) for c in coins}
            close = pd.DataFrame({c: f.close.iloc[11::12] for c, f in frames.items()})
            close = pd.concat([prior.reindex(columns=close.columns), close])
            prior = close.tail(121)
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            keep = set()
            if end < stop:
                keep = set(coverage[(coverage.month == MONTHS[i+1]) &
                                    (coverage.status == "loaded")].coin)
            removed = set(frames)-keep
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                signals = []
                if t % HOUR == 0 and t+24*HOUR <= stop:
                    history = close.loc[:t-STEP].tail(121)
                    signals = [(w, a, b) for w, a, b in crossings(history)
                               if rows[a].fresh and rows[b].fresh]
                opposite = [(w, b, a) for w, a, b in signals]
                for book in books:
                    book.step(rows, signals if book.phase == "reverse" else opposite,
                              t, removed if t+STEP == end else ())
            print(month, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
