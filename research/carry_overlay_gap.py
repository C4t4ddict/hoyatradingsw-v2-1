"""Separate September interval. Never mix with the two reporting periods."""
from pathlib import Path

import pandas as pd

from research.carry_feed import feed, STEP
from research.carry_maker import Maker
from research.carry_perp_universe import manifest
from research.carry_replay import epoch, export
from research.carry_venues import PERIODS

MONTH = "2026-09"
START, END = epoch(MONTH), PERIODS[1][1]
OUTDIR = Path("../Phase68/gap")


def funding(fetch=False):
    streams = {}
    for c in manifest()[MONTH]:
        if c[0].isdigit():
            continue
        try:
            streams[c] = iter(feed(c, MONTH, END).itertuples(index=False))
        except FileNotFoundError as exc:
            if not any(s in str(exc) for s in ("spot72", "mark72")):
                raise
    book = Maker()
    book.fetch = fetch
    for t in range(START, END, STEP):
        rows = {c: next(it) for c, it in streams.items()}
        book.step(t, rows, rows if t+STEP == END else ())
    stats, journal, daily = export(book, "Gap", START)
    dest = OUTDIR/"p38"
    dest.mkdir(parents=True, exist_ok=True)
    for name, values in dict(summary=[stats], journal=journal, daily=daily,
                             orders=[dict(period="Gap", **o) for o in book.orders]).items():
        pd.DataFrame(values).to_csv(dest/(name+".csv"), index=False)
    print(stats)


def experiment():
    from research import carry_expected as ml, carry_sentiment as mood
    from research.carry_gate_overlay import (MODES, Overlay, candidates, classify, contributions,
                                             main, prepare_for, routes, validate, with_gates)
    from research.carry_regime_switch import replay
    from research.carry_pairs import save

    periods = [("Gap", START, END)]
    funding()
    mood.main(mood.snapshot(mood.DEST/"alternative_me.csv"), periods=periods, dest=OUTDIR/"p51")
    past = pd.read_csv(mood.DEST/"journal.csv").query("period == '3Y' and phase == 'Base'")
    new = pd.read_csv(OUTDIR/"p51/journal.csv").query("phase == 'Base'")
    forecasts = ml.plan(pd.concat([past, new], ignore_index=True)).query("period == 'Gap'")
    if (forecasts.last_label >= START-3*ml.DAY).any():
        raise ValueError("training embargo")
    books = [ml.Gate(mode, bp, STEP) for mode in ("Base", "Raw") for bp in (20, 30)]
    orders = {}
    for r in forecasts.itertuples():
        for mode in ("Base", "Raw"):
            if mode == "Base" or r.Raw > 0:
                orders.setdefault((r.start_ms, mode, r.bp), []).append((r.score, r.long, r.short))
    streams = {c: iter(ml.market(c, MONTH, END).itertuples(index=False))
               for c in set(new.long) | set(new.short)}
    for t in range(START, END, STEP):
        rows = {c: next(it) for c, it in streams.items()}
        for b in books:
            b.step(rows, orders.get((t, b.phase, b.bp), ()), t, rows if t+STEP == END else ())
    save([("Gap", START, b) for b in books], OUTDIR/"p52")
    plan = routes(OUTDIR)
    _, signals = replay("Gap", START, END, manifest())
    extra = candidates(pd.DataFrame(signals))
    extra.to_csv(OUTDIR/"candidates.csv", index=False)
    main(OUTDIR, MODES, Overlay, with_gates(prepare_for(plan, classify(plan)), extra),
         periods=periods, source=OUTDIR)
    journal = pd.read_csv(OUTDIR/"journal.csv")
    contributions(journal).to_csv(OUTDIR/"impact.csv", index=False)
    for r in pd.read_csv(OUTDIR/"summary.csv").itertuples():
        validate(journal[(journal.phase == r.phase) & (journal.bp == r.bp)], r, 0.)
    daily = pd.concat([pd.read_csv(p/"daily.csv", dtype={"phase": str}) for p in (OUTDIR/"p38", OUTDIR)])
    windows = []
    for (phase, bp), g in daily.groupby(["phase", "bp"]):
        nav = [3000.] + list(g.nav)
        for i, end in enumerate(g.end.iloc[2:]):
            windows.append(dict(phase=phase, bp=bp, end=end, net_pct=100*(nav[i+3]/nav[i]-1)))
    pd.DataFrame(windows).to_csv(OUTDIR/"windows.csv", index=False)


if __name__ == "__main__":
    experiment()
