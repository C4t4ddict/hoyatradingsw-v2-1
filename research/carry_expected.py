"""Monthly net-expectancy gates on the causal Phase 49 shadow book."""
import numpy as np
import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import DAY, HOUR, Pairs, save
from research.carry_perp_universe import market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_sentiment import DEST as SOURCE
from research.carry_venues import PERIODS

DEST = OUT/"p52"
THRESHOLDS = {"Raw": 0., "Robust": 0., "Margin": 30.}
FREEZE = PERIODS[0][2]


def features(g):
    sign = np.sign(g.move)
    mood = (g.alternative_me_fng.fillna(50)-50)*sign
    return np.column_stack([sign, g.move.abs(), g.move.abs()/g.sigma, g.hedge_move*sign,
                            g.sigma, np.log(g.impact), np.log(g.hedge_impact),
                            g.rate_s-g.rate_l, mood])


def predict(x, y, z):
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-12] = 1
    a = np.clip((x-center)/scale, -4, 4)
    b = np.clip((z-center)/scale, -4, 4)
    coef = np.linalg.solve(a.T@a+100*np.eye(a.shape[1]), a.T@(y-y.mean()))
    return y.mean()+b@coef


def plan(g):
    g = g.copy()
    for k in ("start", "end"):
        g[k+"_ms"] = pd.to_datetime(g[k]).dt.tz_localize("Asia/Seoul").dt.tz_convert(
            "UTC").astype("datetime64[ms, UTC]").astype("int64")
    g["realized"] = 10000*g.net/(g.qty_l*g.long_entry)
    g["month"] = pd.to_datetime(g.start_ms, unit="ms").dt.strftime("%Y-%m")
    pieces = []
    for (period, bp, month), block in g.groupby(["period", "bp", "month"]):
        anchor = FREEZE if period == "91D" else epoch(month)
        train = g[(g.period == "3Y") & (g.bp == bp) & (g.end_ms < anchor-3*DAY)]
        block = block.copy()
        block["anchor"] = anchor
        block["samples"] = len(train)
        block["last_label"] = train.end_ms.max()
        block["Raw"] = block["Robust"] = block["mean"] = np.nan
        if len(train) >= 100:
            x, y, z = features(train), train.realized.to_numpy(), features(block)
            block["Raw"] = predict(x, y, z)
            block["Robust"] = predict(x, y.clip(-1000, 1000), z)
            block["mean"] = y.mean()
        pieces.append(block)
    result = pd.concat(pieces, ignore_index=True)
    result["Margin"] = result.Robust
    return result


class Gate(Pairs):
    size = .005
    equal_units = False

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= 12*HOUR else ""


def main():
    DEST.mkdir(exist_ok=True, parents=True)
    journal = pd.read_csv(SOURCE/"journal.csv")
    forecasts = plan(journal[journal.phase == "Base"])
    forecasts.to_csv(DEST/"forecasts.csv", index=False, encoding="utf-8-sig")
    results = []
    for period, start, stop in PERIODS:
        books = [Gate(mode, bp, STEP) for mode in ("Base", *THRESHOLDS) for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            block = forecasts[(forecasts.period == period) & (forecasts.month == m)]
            orders = {}
            for r in block.itertuples():
                for mode in ("Base", *THRESHOLDS):
                    if mode == "Base" or getattr(r, mode) > THRESHOLDS[mode]:
                        orders.setdefault((r.start_ms, mode, r.bp), []).append((r.score, r.long, r.short))
            streams = {c: iter(market(c, m, end).loc[begin:].itertuples(index=False))
                       for c in sorted(set(block.long) | set(block.short))}
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                for b in books:
                    b.step(rows, orders.get((t, b.phase, b.bp), ()), t,
                           rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
