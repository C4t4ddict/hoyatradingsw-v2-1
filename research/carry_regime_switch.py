"""Phase 67. Update candidate outcomes only when the closing bar is known."""
from collections import defaultdict, deque
from pathlib import Path
from shutil import copyfile
from statistics import mean

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit, verify
from research.carry_pairs import HOUR, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.carry_volume_shock import Intraday, events, offers, verify as timing
from research.regime_journal import stamp

DEST = OUT/"p67"
MODES = ("Fixed", "FixedGate", "Switch", "SwitchGate")


def regime(change):
    if pd.isna(change) or abs(change) >= .06:
        return "Pause"
    if change >= .02:
        return "Bull"
    return "Bear" if change <= -.02 else "Range"


def directions(event, state, strategy):
    if state == "Pause":
        return []
    side = "Follow"
    if strategy == "Switch":
        if state == "Range":
            side = "Fade"
        elif (state == "Bull") != (event["diff"] > 0):
            return []
    return offers(event, event["group"]+side)


class Tracker:
    def __init__(self, period):
        self.period = period
        self.history = defaultdict(lambda: deque(maxlen=30))
        self.live = []
        self.log = []

    def begin(self, t, event, state, strategy, bp):
        key = (strategy, bp, state)
        sample = self.history[key]
        edge = mean(sample) if sample else None
        selected = directions(event, state, strategy)
        passed = bool(selected) and len(sample) >= 10 and edge > 10
        record = dict(period=self.period, strategy=strategy, bp=bp, start=stamp(t),
                      state=state, coin=event["coin"], diff=event["diff"],
                      eligible=bool(selected), count=len(sample), edge_bp=edge, passed=passed)
        self.log.append(record)
        if selected:
            _, record["long"], record["short"] = selected[0]
            self.live.append((key, Intraday(strategy, bp, STEP), record, selected))
        return selected, passed

    def close_bar(self, rows, t):
        pending = []
        for key, book, record, signal in self.live:
            book.step(rows, signal, t)
            if book.positions:
                pending.append((key, book, record, ()))
            elif book.log:
                trade, = book.log
                value = 10000*trade["net"]/(trade["qty_l"]*trade["long_entry"])
                record.update(end=trade["end"], net_bp=value)
                self.history[key].append(value)
        self.live = pending


def replay(period, start, stop, names):
    books = [Intraday(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
    tracker = Tracker(period)
    n = 24*HOUR//STEP
    for i, m in enumerate(MONTHS):
        begin = max(epoch(m), start)
        end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
        if begin >= end:
            continue
        frames = {c: market(c, m, end) for c in names[m]}
        streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
        schedule = events(frames)
        btc = frames["BTC"]
        change = btc.close/btc.open.shift(n-1)-1
        for t in range(begin, end, STEP):
            rows = {c: next(it) for c, it in streams.items()}
            orders = {}
            if t in schedule and t+HOUR <= end:
                state = regime(change.loc[t-STEP])
                for strategy in ("Fixed", "Switch"):
                    for bp in (20, 30):
                        signal, passed = tracker.begin(t, schedule[t], state, strategy, bp)
                        orders[strategy, bp] = signal
                        if passed:
                            orders[strategy+"Gate", bp] = signal
            for b in books:
                b.step(rows, orders.get((b.phase, b.bp), ()), t, frames.keys() if t+STEP == end else ())
            tracker.close_bar(rows, t)
        if tracker.live:
            raise ValueError("unfinished candidate")
    return [(period, start, b) for b in books], tracker.log


def ledger(g, r, discount):
    if not g.empty:
        verify(g, r, discount)
        timing(g, r)
    elif any((r.trades, r.cost, r.net, r.dd, r.hits)):
        raise ValueError("empty ledger")


def audit_edges(signals):
    """Reconstruct each decision from time-sorted closed candidate records."""
    for _, g in signals.groupby(["period", "strategy", "bp", "state"]):
        done = g.dropna(subset=["end"]).sort_values(["end", "start"])
        if not (done.end > done.start).all() or not done.eligible.all():
            raise ValueError("candidate time")
        n = done.end.searchsorted(g.start, side="right")
        left = np.maximum(n-30, 0)
        sums = np.r_[0., done.net_bp.cumsum()]
        edge = (sums[n]-sums[left])/np.maximum(1, n-left)
        np.testing.assert_array_equal(g["count"], n-left)
        np.testing.assert_allclose(g.edge_bp, np.where(n > 0, edge, np.nan), atol=1e-8)
        np.testing.assert_array_equal(g.passed, g.eligible & (n >= 10) & (edge > 10))


def run(out):
    results, log = [], []
    names = manifest()
    for period, start, stop in PERIODS:
        books, rows = replay(period, start, stop, names)
        results.extend(books)
        log.extend(rows)
    save(results, DEST)
    audit(out, DEST, MODES, verifier=ledger)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    signals = pd.DataFrame(log)
    audit_edges(signals)
    signals.to_csv(out/"signals.csv", index=False)
    j = pd.read_csv(out/"journal.csv")
    j["strategy"] = j.phase.str.removesuffix("Gate")
    keys = ["period", "strategy", "bp", "start", "long", "short"]
    details = j.merge(signals, on=keys, validate="many_to_one")
    if len(details) != len(j) or (details.phase.str.endswith("Gate") & ~details.passed).any():
        raise ValueError("unverified entry")
    details.groupby(["period", "phase", "bp", "state"]).agg(
        trades=("net", "size"), net=("net", "sum"), cost=("cost", "sum")
    ).to_csv(out/"regimes.csv")


if __name__ == "__main__":
    run(Path("../Phase67"))
