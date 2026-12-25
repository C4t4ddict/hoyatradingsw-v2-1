"""Two prefunded USDT perpetual venues. No transfer or private API calls."""
import json

import numpy as np
import pandas as pd

from research.carry_archive import MARK, parts
from research.carry_bybit import COINS, ROOT, START, END
from research.carry_feed import FUT, STEP, funding, prices
from research.carry_pairs import HOUR, Pairs, save
from research.market72 import RECENT
from research.universe72 import MONTHS, epoch

PERIODS = [("3Y", epoch(MONTHS[0]), epoch(MONTHS[36])), ("91D", RECENT, END)]


def marks(c, month):
    files = [MARK/f"{c}USDT-5m-{t}.zip" for t in parts(month)]
    df = pd.concat([pd.read_csv(f, usecols=[0, 2, 3]) for f in files])
    df.columns = ["t", "high", "low"]
    df = df.set_index("t", verify_integrity=True)
    for f in MARK.glob(f"{c}USDT-1m-{month}-*.zip"):
        x = pd.read_csv(f, usecols=[0, 2, 3])
        x.columns = ["t", "high", "low"]
        if x.t.duplicated().any() or (x.t % 60000).any():
            raise ValueError(f)
        g = x.groupby(x.t//STEP*STEP)
        patch = g.agg({"high": "max", "low": "min"})
        df = df.combine_first(patch[g.count().min(axis=1) == 5])
    return df


def binance(c, month, end, *, mark_frame=None):
    idx = np.arange(epoch(month), end, STEP)
    bars = pd.concat([prices(FUT/f"{c}-{d}-bars.zip", False) for d in parts(month)])
    mark = marks(c, month) if mark_frame is None else mark_frame
    x = bars.reindex(idx).join(mark).join(funding(c, month, idx)[["rate", "fresh"]])
    return x


def bybit(c, key):
    raw = json.loads((ROOT/f"{c}-{key}.json").read_text())
    return {int(t): v for t, v in raw.items()}


def changes(c):
    idx = np.arange(START, END, HOUR)
    by = pd.DataFrame.from_dict(bybit(c, "kline"), orient="index",
                                columns=["open", "h", "l", "close"]).reindex(idx)
    mark = pd.DataFrame.from_dict(bybit(c, "mark-price-kline"), orient="index",
                                  columns=["mo", "high", "low", "mc"]).reindex(idx)
    by = by.join(mark)
    by["fresh"] = True
    prior = pd.read_csv(FUT/f"{c}-2023-08-fees.zip", usecols=[0, 2]).to_numpy()
    bn = pd.concat([binance(c, m, epoch(MONTHS[i+1]) if i < 39 else END)
                    for i, m in enumerate(MONTHS)])
    if bn.isna().any().any() or not bn.fresh.all() or not np.isfinite(by.values.astype(float)).all():
        raise ValueError(c)
    if (bn.loc[bn.index % HOUR != 0, "rate"] != 0).any():
        raise ValueError("non-hourly settlement")
    bn = bn.groupby(bn.index//HOUR*HOUR).agg(dict(open="first", close="last", low="min",
                                                  high="max", rate="sum", fresh="all"))
    rates = pd.Series(bybit(c, "history"))
    if not np.isin(idx[::8], rates.index).all():
        raise ValueError("missing settlement")
    by["rate"] = rates.reindex(idx, fill_value=0.)
    old = pd.Series(prior[:, 1], index=prior[:, 0].astype("int64")//HOUR*HOUR)
    diff = pd.concat([old, bn.rate]).reindex(idx, fill_value=0.) - by.rate
    for d in (7, 14, 30):
        bn[f"gap{d}"] = diff.rolling(24*d).sum().shift()
    bn["spread"] = (bn.close/by.close-1).shift()
    return bn, by.loc[bn.index]


def opportunity(c, r, fee):
    side = 1 if r.gap30 > 0 else -1
    edge = abs(r.gap30)-4*fee
    if edge > 0 and side*r.gap7 > 0 and side*r.gap14 > 0 and abs(r.spread) < .002:
        bn, by = "BN-"+c, "BY-"+c
        return (edge, by, bn) if side > 0 else (edge, bn, by)


class VenueBook(Pairs):
    def exit_signal(self, p, rows, t, net):
        bn = p.short if p.short.startswith("BN-") else p.long
        if rows[bn].gap14*(1 if bn == p.short else -1) <= 0:
            return "negative"
        return ""


def main():
    frames = {}
    for c in COINS:
        frames["BN-"+c], frames["BY-"+c] = changes(c)
    results = []
    for period, start, end in PERIODS:
        seq = {k: iter(x.loc[start:end-1].itertuples(index=False)) for k, x in frames.items()}
        books = [VenueBook(27, bp, HOUR) for bp in (20, 30)]
        for t in range(start, end, HOUR):
            rows = {k: next(it) for k, it in seq.items()}
            for b in books:
                orders = []
                if t % (24*HOUR) == HOUR:
                    orders = [a for c in COINS if (a := opportunity(c, rows["BN-"+c], b.bp/20000))]
                b.step(rows, orders, t, rows if t+HOUR == end else ())
        results.extend((period, start, b) for b in books)
    save(results, ROOT/"result")


if __name__ == "__main__":
    main()
