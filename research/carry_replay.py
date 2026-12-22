"""Run in repository root with python -m research.carry_replay."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_feed import feed, STEP
from research.carry_rank import Book
from research.market72 import END, RECENT
from research.regime_journal import stamp
from research.universe72 import ROOT, MONTHS, epoch

OUT = ROOT/"carry"


def export(book, period, start):
    label = dict(period=period, phase=book.phase, bp=book.bp)
    v = np.array(book.nav)
    if book.positions or abs(v[-1]-3000-getattr(book, "accrual", 0.)-sum(r["net"] for r in book.log)) > 1e-6:
        raise ValueError("ledger mismatch")
    roll = v[864::288]/v[:-864:288]-1
    dd = 100*(1-v/np.maximum.accumulate(v)).max()
    worst = min((r["worst_pct"] for r in book.log), default=0.)
    stats = dict(**label, trades=len(book.log), ret=100*(v[-1]/3000-1), dd=dd,
                 stops=sum(r["reason"] == "stop" for r in book.log),
                 losses=sum(r["net"] < 0 for r in book.log), worst=worst,
                 recovery=sum(r["probe"] for r in book.log), active=100*book.active/(len(v)-1),
                 halted=book.halted, safe=dd <= 3 and worst >= -.15,
                 hits=int((roll >= .05).sum()), windows=len(roll), best72=100*roll.max())
    for k in ("gross", "funding", "cost", "net"):
        stats[k] = sum(r[k] for r in book.log)
    daily = [dict(**label, end=stamp(start+i*STEP), nav=v[i]) for i in range(288, len(v), 288)]
    return stats, [dict(**label, **r) for r in book.log], daily


def run(classes, costs=(20, 30), out=OUT):
    out.mkdir(exist_ok=True)
    universe = json.loads((ROOT/"monthly.json").read_text())
    switches, orders = [], []
    stats, logs, days, coverage = [], [], [], []
    for period, first, last, start, stop in [
        ("3Y", 0, 36, epoch(MONTHS[0]), epoch(MONTHS[36])), ("91D", 36, 40, RECENT, END)
    ]:
        books = [cls(phase, bp) for phase, cls in classes.items() for bp in costs]
        for j in range(first, last):
            m = MONTHS[j]
            begin = max(start, epoch(m))
            end = epoch(MONTHS[j+1]) if j+1 < last else stop
            frames = {}
            for c in universe[m]:
                status = "unit" if c[0].isdigit() else "loaded"
                if status == "loaded":
                    try:
                        x = feed(c, m, end).loc[begin:end-1]
                        frames[c] = iter(x.itertuples(index=False))
                    except FileNotFoundError as exc:
                        if "spot72" not in str(exc) and "mark72" not in str(exc):
                            raise
                        status = Path(exc.filename).parent.name
                coverage.append(dict(month=m, coin=c, status=status))
            removing = set(frames) - (set(universe[MONTHS[j+1]]) if j+1 < last else set())
            for t in range(begin, end, STEP):
                rows = {c: next(seq) for c, seq in frames.items()}
                for book in books:
                    book.step(t, rows, removing if t+STEP == end else ())
            print(m, len(frames), [len(b.log) for b in books], flush=True)
        for book in books:
            s, l, d = export(book, period, start)
            if hasattr(book, "checks"):
                s.update(checks=book.checks, qualifying_bars=book.opportunities,
                         qualifying_coins=len(book.seen))
                switches.extend(dict(period=period, phase=book.phase, bp=book.bp, **e)
                                for e in getattr(book, "switches", []))
            orders.extend(dict(period=period, phase=book.phase, bp=book.bp, **e)
                          for e in getattr(book, "orders", []))
            stats.append(s)
            logs.extend(l)
            days.extend(d)
    if orders:
        pd.DataFrame(orders).to_csv(out/"orders.csv", index=False, encoding="utf-8-sig")
    if switches:
        pd.DataFrame(switches).to_csv(out/"switches.csv", index=False, encoding="utf-8-sig")
    for name, data in dict(summary=stats, journal=logs, daily=days, coverage=coverage).items():
        pd.DataFrame(data).to_csv(out/f"{name}.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    run({23: Book})
