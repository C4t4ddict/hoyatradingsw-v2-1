"""Replay the fixed 96 Phase 23 opportunities. Use only the symbol and submission time."""
import json

import pandas as pd

from research.carry_adaptive import Adaptive
from research.carry_feed import feed, STEP
from research.carry_limit import LimitBook, signals
from research.carry_replay import OUT, export
from research.market72 import END, RECENT
from research.universe72 import ROOT, MONTHS, epoch

DEST = OUT/"stages"


def run(models, costs=(20,)):
    reserves, settlements = [], []
    universe = json.loads((ROOT/"monthly.json").read_text())
    dest = DEST
    dest.mkdir(parents=True, exist_ok=True)
    stats, journal, daily, events = [], [], [], []
    for period, first, last, start, stop in [
        ("3Y", 0, 36, epoch(MONTHS[0]), epoch(MONTHS[36])), ("91D", 36, 40, RECENT, END)
    ]:
        books = [cls(key, bp) for key, cls in models.items() for bp in costs]
        for j in range(first, last):
            m = MONTHS[j]
            begin = max(start, epoch(m))
            end = epoch(MONTHS[j+1]) if j+1 < last else stop
            names = {c for t, coins in signals().items() if begin <= t < end for c in coins}
            names.update(c for book in books for c in book.positions)
            frames = {c: iter(feed(c, m, end).loc[begin:end-1].itertuples(index=False)) for c in sorted(names)}
            leaving = names - (set(universe[MONTHS[j+1]]) if j+1 < last else set())
            for t in range(begin, end, STEP):
                rows = {c: next(seq) for c, seq in frames.items()}
                for book in books:
                    book.step(t, rows, leaving if t+STEP == end else ())
        for b in books:
            s, l, d = export(b, period, start)
            partials = sum(r["reason"] == "partial" for r in l)
            s["partials"] = partials
            s["trades"] -= partials
            s["recovery"] = sum(r["probe"] and r["reason"] != "partial" for r in l)
            by_trade = {}
            for r in l:
                key = r["start"], r["coin"]
                by_trade[key] = by_trade.get(key, 0.) + r["net"]
            if len(by_trade) != s["trades"]:
                raise ValueError("unclosed or duplicate campaign")
            s["losses"] = sum(v < 0 for v in by_trade.values())
            s["trading"] = s["net"]
            s["idle"] = getattr(b, "accrual", 0.)
            s["net"] += s["idle"]
            reserves.extend(dict(period=period, phase=b.phase, bp=b.bp, **e)
                            for e in getattr(b, "reserve_log", []))
            settlements.extend(dict(period=period, phase=b.phase, bp=b.bp, **e)
                               for e in getattr(b, "settlements", []))
            stats.append(s)
            journal.extend(l)
            daily.extend(d)
            events.extend(dict(period=period, phase=b.phase, bp=b.bp, **e) for e in getattr(b, "events", []))
            print(period, b.phase, b.bp, s["trades"], round(s["ret"], 5), round(s["dd"], 5), flush=True)
    for name, rows in dict(summary=stats, journal=journal, daily=daily, events=events, reserves=reserves, settlements=settlements).items():
        pd.DataFrame(rows).to_csv(dest/f"{name}.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    run({26: LimitBook, 29: Adaptive})
