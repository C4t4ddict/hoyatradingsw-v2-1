"""Compare KRW relative shocks with a Binance-only benchmark, delayed five minutes."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_funding_shock import Shock, check
from research.carry_krw_feed import CACHE, COINS, START, END
from research.carry_pairs import HOUR, save
from research.carry_perp_universe import market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p79"
MODES = ("KRWTrend", "KRWFade", "USDTrend", "USDFade")
SPAN = 4*HOUR


class Flow(Shock):
    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= SPAN else ""


def hourly(f):
    if f.index[0] % HOUR or len(f) % 12 or not np.all(np.diff(f.index) == STEP):
        raise ValueError("misaligned market")
    valid = f.fresh & f.open.gt(0) & f.close.gt(0) & f.volume.gt(0)
    x = pd.DataFrame(dict(open=f.open, close=f.close.shift(-11),
                          volume=f.volume.rolling(12).sum().shift(-11)))
    return x.where(valid.rolling(12).sum().shift(-11).eq(12), axis=0).iloc[::12]


def available(f):
    valid = ((f.updated >= f.index) & (f.updated < f.index+HOUR+STEP)
             & f.open.gt(0) & f.close.gt(0) & f.volume.gt(0))
    return f.where(valid, axis=0)


def shocks(krw, usd, venue):
    candidates = []
    for coin in COINS[1:]:
        x = pd.DataFrame(index=usd["BTC"].index)
        if not np.all(np.diff(x.index) == HOUR):
            raise ValueError("missing hours")
        for tag, frames in (("KRW", krw), ("USD", usd)):
            for c in ("BTC", coin):
                f = frames[c]
                if not f.index.equals(x.index):
                    raise ValueError("venue clock")
                ret = np.log(f.close/f.open)
                if c == "BTC":
                    base = ret
                else:
                    x[tag] = ret-base
                    x[tag+"_ratio"] = f.volume/f.volume.shift().rolling(24).mean()
        x["coin"] = coin
        x["move"] = x.KRW-x.USD if venue == "KRW" else x.USD
        x["score"] = x.move.abs()
        x = x.replace([np.inf, -np.inf], np.nan).dropna()
        candidates.append(x[x[venue+"_ratio"].ge(3) & x.score.ge(.0025)])
    ranked = pd.concat(candidates).sort_values("score", ascending=False, kind="stable")
    ranked.index += HOUR+STEP
    return ranked.loc[~ranked.index.duplicated()].sort_index().to_dict("index")


def orders(event, phase):
    if not event:
        return []
    pair = event["coin"], "BTC"
    if (event["move"] < 0) != phase.endswith("Fade"):
        pair = pair[::-1]
    return [(event["score"], *pair)]


def verify(g, r):
    check(g, r)
    age = pd.to_datetime(g.end)-pd.to_datetime(g.start)
    if (not r.safe or not pd.to_datetime(g.start).dt.minute.eq(5).all()
            or age.gt(pd.Timedelta(hours=4)).any() or (g.net.lt(0) & ~g.pause).any()):
        raise ValueError("timing or risk")
    move = g.KRW-g.USD if r.phase.startswith("KRW") else g.USD
    long_alt = move.gt(0) ^ r.phase.endswith("Fade")
    np.testing.assert_allclose(g.score, move.abs())
    if (not g.coin.eq(g.long.where(long_alt, g.short)).all()
            or not g.short.where(long_alt, g.long).eq("BTC").all()
            or g[r.phase[:3]+"_ratio"].lt(3).any() or g.score.lt(.0025-1e-12).any()):
        raise ValueError("entry")


def diagnostic(signals, futures):
    """Post-replay price response only, including signals rejected by the account."""
    stats = []
    for (period, source, coin), g in signals.groupby(["period", "venue", "coin"]):
        t = pd.to_datetime(g.start).dt.tz_localize("Asia/Seoul").astype("datetime64[ns, Asia/Seoul]").astype("int64")//10**6
        for duration in (1, 4):
            legs = []
            for c in (coin, "BTC"):
                frame = futures[c]
                start = frame.loc[t, "open"].to_numpy()
                end = frame.loc[t+duration*HOUR-STEP, "close"].to_numpy()
                legs.append(end/start-1)
            response = np.sign(g.move.to_numpy())*(legs[0]-legs[1])*10000
            stats.append(dict(period=period, venue=source, coin=coin, hours=duration,
                              signals=len(g), valid=np.isfinite(response).sum(),
                              mean_bp=np.nanmean(response), median_bp=np.nanmedian(response)))
    return pd.DataFrame(stats)


def run(out):
    out.mkdir(exist_ok=True)
    krw, futures, coverage = {}, {}, []
    for coin in COINS:
        raw = pd.read_csv(CACHE/f"{coin}.csv", index_col="t").reindex(range(START, END, HOUR))
        krw[coin] = available(raw)
        parts = [market(coin, m, epoch(MONTHS[i+1]) if i+1 < len(MONTHS) else END)
                 for i, m in enumerate(MONTHS)]
        futures[coin] = pd.concat(parts, verify_integrity=True)
    usd = {c: hourly(f) for c, f in futures.items()}
    schedules = {v: shocks(krw, usd, v) for v in ("KRW", "USD")}
    signals, results = [], []
    for period, start, stop in PERIODS:
        for venue, source in (("KRW", krw), ("USD", usd)):
            for c, f in source.items():
                x = f.loc[start:stop-1]
                coverage.append(dict(period=period, venue=venue, coin=c, hours=len(x),
                                     missing=x.close.isna().sum()))
        books = [Flow(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        streams = {c: iter(f.loc[start:stop-1].itertuples(index=False)) for c, f in futures.items()}
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                batch = {}
                if t+SPAN <= end:
                    for v, schedule in schedules.items():
                        if event := schedule.get(t):
                            batch[v] = event
                            signals.append(dict(period=period, venue=v, start=stamp(t), **event))
                for b in books:
                    b.step(rows, orders(batch.get(b.phase[:3]), b.phase), t)
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    signals = pd.DataFrame(signals)
    signals.to_csv(out/"signals.csv", index=False)
    pd.DataFrame(coverage).to_csv(out/"coverage.csv", index=False)
    path = DEST/"journal.csv"
    j = pd.read_csv(path)
    j["venue"] = j.phase.str[:3]
    j = j.merge(signals.drop(columns="score"), on=["period", "venue", "start"],
                how="left", validate="many_to_one")
    j.to_csv(path, index=False)
    audit(out, DEST, MODES, check=verify)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    diagnostic(signals, futures).to_csv(out/"response.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase79"))
