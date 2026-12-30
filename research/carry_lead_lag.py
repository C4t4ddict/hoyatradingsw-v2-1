"""Closed-bar BTC/ETH shocks and one-step delayed altcoin responses."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_funding_shock import Shock, check
from research.carry_pairs import save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p76"
LEADERS = ("BTC", "ETH")
MODES = tuple(c+side for c in LEADERS for side in ("Lag", "Opposite"))
SPAN = 6*STEP


class Response(Shock):
    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= SPAN else ""


def stats(frame):
    if not np.all(np.diff(frame.index) == STEP):
        raise ValueError("missing bar")
    valid = frame.fresh & frame.open.gt(0) & frame.close.gt(0) & frame.volume.gt(0)
    ret = (frame.close/frame.open-1).where(valid)
    volume = frame.volume.where(valid).shift().rolling(288).sum()
    return ret, volume.ge(1e7)


def events(frames, leader):
    x, liquid = stats(frames[leader])
    history = x.shift().rolling(288)
    variance = history.var()
    candidates = []
    for coin in sorted(set(frames)-set(LEADERS)):
        y, ok = stats(frames[coin])
        if not y.index.equals(x.index):
            raise ValueError("misaligned prices")
        beta = history.cov(y.shift())/variance
        corr = history.corr(y.shift())
        gap = np.sign(x)*(beta*x-y)
        mask = (liquid & ok & corr.ge(.5) & beta.between(.5, 2) & x.abs().ge(.005)
                & (x*y).ge(0) & gap.ge(.006))
        candidates.append(pd.DataFrame(dict(leader=leader, coin=coin, move=x, response=y,
                                            beta=beta, corr=corr, score=gap)).loc[mask])
    if not candidates:
        return {}
    ranked = pd.concat(candidates).sort_values("score", ascending=False, kind="stable")
    ranked.index += STEP
    return ranked.loc[~ranked.index.duplicated()].sort_index().to_dict("index")


def offers(event, phase):
    if not event:
        return []
    pair = event["coin"], event["leader"]
    if (event["move"] < 0) != phase.endswith("Opposite"):
        pair = pair[::-1]
    return [(event["score"], *pair)]


def verify(g, r):
    check(g, r)
    if (pd.to_datetime(g.end)-pd.to_datetime(g.start)).gt(pd.Timedelta(minutes=30)).any():
        raise ValueError("late exit")
    if not r.safe or (g.net.lt(0) & ~g.pause).any():
        raise ValueError("risk or pause")


def reconcile(j, signals):
    j["leader"] = j.phase.str[:3]
    keys = ["period", "leader", "start"]
    x = j.drop(columns="score").merge(signals, on=keys, how="left", validate="many_to_one")
    for r in x.itertuples():
        if offers(r._asdict(), r.phase) != [(r.score, r.long, r.short)]:
            raise ValueError("unmatched trade")
    np.testing.assert_allclose(j.score, x.score)
    x["net_bp"] = 10000*x.net/(x.qty_l*x.long_entry)
    keys += ["bp", "coin"]
    sides = [x.loc[x.phase.str.endswith(side), keys+["net_bp"]].rename(columns={"net_bp": side})
             for side in ("Lag", "Opposite")]
    return sides[0].merge(sides[1], on=keys, validate="one_to_one")


def run(out):
    names = manifest()
    results, signals = [], []
    for period, start, stop in PERIODS:
        books = [Response(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            frames = {c: market(c, m, end) for c in names[m]}
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            schedule = {c: events(frames, c) for c in LEADERS}
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                batch = {}
                if t+SPAN <= end:
                    for c in LEADERS:
                        if event := schedule[c].get(t):
                            signals.append(dict(period=period, start=stamp(t), **event))
                            batch[c] = event
                for b in books:
                    b.step(rows, offers(batch.get(b.phase[:3]), b.phase), t,
                           frames.keys() if t+STEP == end else ())
            print(m, len(signals), [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    audit(out, DEST, MODES, check=verify)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    signals = pd.DataFrame(signals)
    signals.to_csv(out/"signals.csv", index=False)
    reconcile(pd.read_csv(out/"journal.csv"), signals).to_csv(out/"matched.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase76"))
