"""Dollar neutral relative strength on a point-in-time universe. Research only."""
import json

import numpy as np
import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import DAY, HOUR, Pairs, save
from research.carry_venues import PERIODS, binance
from research.universe72 import MONTHS, ROOT, epoch

DEST = ROOT/"relative"


def rank(close, fees, bp):
    # 169 hourly closes strictly before the order. Returns are not annualized.
    if len(close) != 169:
        return []
    x = close.to_numpy()
    valid = np.isfinite(x).all(axis=0) & (x > 0).all(axis=0)
    x = x[:, valid]
    names = close.columns[valid]
    if len(names) < 2:
        return []
    ret = np.diff(np.log(x), axis=0)
    vol = ret.std(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(ret.T)
    week = x[-1]/x[0]-1
    day = x[-1]/x[-25]-1
    offers = []
    for i, j in zip(*np.where(corr >= .7)):
        if i == j or not (0 < vol[i] <= .04 and .8*vol[i] <= vol[j] <= 1.25*vol[i]):
            continue
        spread = week[i]-week[j]
        if not (.025 <= spread <= .15 and 0 < day[i]-day[j] < .05):
            continue
        drag = max(0., fees[names[i]]-fees[names[j]])
        edge = spread - 2*bp/10000 - drag
        if edge > 0:
            offers.append((edge*corr[i, j], names[i], names[j]))
    return offers


class Relative(Pairs):
    equal_units = False
    size = .005
    limit = 2

    def exit_signal(self, p, rows, t, net):
        if net >= .0004*p.before:
            return "target"
        if t+STEP-p.start >= 72*HOUR:
            return "timeout"
        return ""


def main():
    names = json.loads((ROOT/"monthly.json").read_text())
    results, exclusions = [], []
    for period, start, stop in PERIODS:
        books = [Relative(28, bp, STEP) for bp in (20, 30)]
        for i, month in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(month), start)
            if begin >= end:
                continue
            feeds = {}
            for c in names[month]:
                if c[0].isdigit():
                    exclusions.append(dict(month=month, coin=c, reason="multiplier"))
                    continue
                try:
                    feeds[c] = binance(c, month, end)
                except FileNotFoundError as e:
                    if "mark72" not in str(e):
                        raise
                    exclusions.append(dict(month=month, coin=c, reason="missing mark"))
            close = pd.DataFrame({c: f.close.iloc[11::12] for c, f in feeds.items()})
            rates = pd.DataFrame({c: f.rate for c, f in feeds.items()}).rolling(7*288).sum().shift()
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in feeds.items()}
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                for b in books:
                    offers = []
                    if t % DAY == HOUR and end-t >= 72*HOUR:
                        history = close.loc[:t-STEP].tail(169)
                        offers = [o for o in rank(history, rates.loc[t], b.bp)
                                  if all(rows[k].fresh for k in o[1:])]
                    b.step(rows, offers, t, rows if t+STEP == end else ())
            print(month, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    pd.DataFrame(exclusions).to_csv(DEST/"excluded.csv", index=False)


if __name__ == "__main__":
    main()
