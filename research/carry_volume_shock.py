"""Phase 65. Classify completed volume shocks before the next bar opens."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_funding_shock import Shock, check
from research.carry_pairs import HOUR, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p65"
MODES = tuple(group+side for group in ("Extend", "Retrace") for side in ("Follow", "Fade"))


class Intraday(Shock):
    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= HOUR else ""


def blocks(f):
    if f.index[0] % (3*STEP) or not np.all(np.diff(f.index) == STEP):
        raise ValueError("unaligned market")
    valid = f.fresh & f.open.gt(0) & f.close.gt(0) & f.volume.gt(0)
    v = f.volume.where(valid).rolling(3).sum().iloc[2::3]
    past = v.shift().rolling(96).sum()
    base = f.open.shift(2)
    data = pd.DataFrame(dict(ret=(f.close/base-1).loc[v.index],
                             early=(f.close.shift()/base-1).loc[v.index],
                             ratio=96*v/past))
    data = data.where(past.ge(1e7) & v.notna(), axis=0)
    data.index += STEP
    return data


def events(frames):
    btc = blocks(frames["BTC"])
    candidates = []
    for coin, f in sorted(frames.items()):
        if coin == "BTC":
            continue
        x = blocks(f)
        diff = x.ret-btc.ret
        move = diff-(x.early-btc.early)
        hits = pd.DataFrame(dict(coin=coin, diff=diff, score=diff.abs(), ratio=x.ratio,
                                 last=move, group=np.where(diff*move > 0, "Extend", "Retrace")))
        candidates.append(hits.loc[x.ratio.ge(4) & diff.abs().ge(.02)])
    ranked = pd.concat(candidates).sort_values("score", ascending=False, kind="stable")
    return ranked.loc[~ranked.index.duplicated()].sort_index().to_dict("index")


def offers(event, phase):
    if not event or not phase.startswith(event["group"]):
        return []
    pair = event["coin"], "BTC"
    if (event["diff"] < 0) != phase.endswith("Fade"):
        pair = pair[::-1]
    return [(event["score"], *pair)]


def verify(g, r):
    check(g, r)
    minutes = (pd.to_datetime(g.end)-pd.to_datetime(g.start)).dt.total_seconds()/60
    if minutes.gt(60).any() or (pd.to_datetime(g.start).dt.minute % 15).any():
        raise ValueError("intraday timing")


def matched(j, signals):
    keys = ["period", "start"]
    x = j.drop(columns="score").merge(signals, on=keys, how="left", validate="many_to_one")
    for r in x.itertuples():
        if offers(r._asdict(), r.phase) != [(r.score, r.long, r.short)]:
            raise ValueError("unmatched order")
    x["net_bp"] = 10000*x.net/(x.qty_l*x.long_entry)
    keys += ["bp", "group", "coin"]
    sides = [x.loc[x.phase.str.endswith(side), keys+["net_bp"]].rename(columns={"net_bp": side})
             for side in ("Follow", "Fade")]
    return sides[0].merge(sides[1], on=keys, validate="one_to_one")


def run(out):
    names = manifest()
    results, signals = [], []
    for period, start, stop in PERIODS:
        books = [Intraday(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            begin = max(epoch(m), start)
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            frames = {c: market(c, m, end) for c in names[m]}
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            schedule = events(frames)
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                event = schedule.get(t) if t+HOUR <= end else None
                if event:
                    signals.append(dict(period=period, start=stamp(t), **event))
                for b in books:
                    b.step(rows, offers(event, b.phase), t, frames.keys() if t+STEP == end else ())
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    audit(out, DEST, MODES, check=verify)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    signals = pd.DataFrame(signals)
    signals.to_csv(out/"signals.csv", index=False)
    matched(pd.read_csv(out/"journal.csv"), signals).to_csv(out/"matched.csv", index=False)


if __name__ == "__main__":
    run(Path("../Phase65"))
