"""Single-cash event replay. Shadow generators do not see portfolio rejections."""
from collections import defaultdict, namedtuple

import pandas as pd

from research.carry_archive import SPOT, parts
from research.carry_feed import STEP, prices
from research.carry_pairs import DAY, HOUR, Pair, Pairs, save
from research.carry_perp_universe import market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p53"
MODES = {"Trend4": ("Base", 4), "Trend3": ("Base", 3), "ML4": ("Raw", 4), "ML3": ("Raw", 3)}
Spot = namedtuple("Spot", "open close low high fresh rate")


def ms(s):
    return int(pd.Timestamp(s, tz="Asia/Seoul").timestamp()*1000)


def events(period, source=OUT):
    tickets, exits, signals = defaultdict(list), defaultdict(dict), defaultdict(list)
    for r in pd.read_csv(source/"p38/orders.csv").itertuples():
        if r.period == period:
            tickets[ms(r.start)].append(r)
    for r in pd.read_csv(source/"p38/journal.csv").itertuples():
        if r.period == period:
            exits[ms(r.end)][r.coin] = r.reason
    for r in pd.read_csv(source/"p52/journal.csv").itertuples():
        if r.period == period and r.phase in ("Base", "Raw"):
            signals[ms(r.start), r.phase, r.bp].append((r.score, r.long, r.short))
    return tickets, exits, signals


def is_spot(p):
    return p.long.startswith("spot:")


class Combined(Pairs):
    equal_units = False
    size = .005

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.signal, self.slots = MODES[phase]
        self.decisions = []
        self.max_used = 0.
        self.max_pairs = 0

    def mark_pair(self, p, a, b, t):
        if is_spot(p):
            # The paid spot leg has no maintenance margin. Price P&L uses a.close.
            a = Spot(a.open, a.close, p.price_l, p.price_l, True, 0.)
        return super().mark_pair(p, a, b, t)

    def exit_signal(self, p, rows, t, net):
        if is_spot(p):
            return self.closing.get(p.short, "")
        if self.boundary:
            return "boundary"
        return "timeout" if t+STEP-p.start >= 12*HOUR else ""

    def enter(self, rows, offers, t):
        trend, tickets = offers
        if self.halted or not (trend or tickets):
            return
        old = len(self.positions)
        super().enter(rows, trend, t)
        taken = {(p.long, p.short) for p in self.positions[old:]}
        for _, l, s in trend:
            status = "fill" if (l, s) in taken else "blocked"
            self.decisions.append((t, "trend", l, s, status))
        equity = min(self.cash, self.nav[-1])
        busy = {k for p in self.positions for k in (p.long, p.short)}
        used = sum(p.qty_l*rows[p.long].open+p.qty_s*rows[p.short].open for p in self.positions)
        remaining = min(4-len(self.positions), self.slots-sum(map(is_spot, self.positions)))
        reserved = []
        for r in tickets:
            c = r.coin
            probe = c in self.probe
            cap = min(equity*(.01 if probe else .02), (.20*equity-used)/2)
            if remaining <= 0 or c in busy or t < self.resume.get(c, 0) or cap*.98 < 10:
                self.decisions.append((t, "carry", "spot:"+c, c, "blocked"))
                continue
            qty = min(r.amount/r.limit, cap*.98/max(r.limit, rows["spot:"+c].open))
            reserved.append((r, qty, cap, probe))
            busy.add(c)
            remaining -= 1
            used += 2*cap
        for r, qty, cap, probe in reserved:
            c = r.coin
            status = "fill" if r.outcome == "filled" else r.outcome
            self.decisions.append((t, "carry", "spot:"+c, c, status))
            # Reuse the shadow fill or miss, never improve it on a smaller order.
            if status != "fill":
                continue
            if qty*max(r.hedge, r.limit) > cap+1e-8:
                raise ValueError("spot hedge gap")
            p = Pair(t, "spot:"+c, c, r.hedge, r.limit, qty, qty, equity, r.offset, probe)
            p.entry_saving = .0008*qty*r.limit
            p.worst = min(0., (r.limit-r.high-r.limit*(self.bp/20000-.0008))*qty/equity)
            self.positions.append(p)
        if used > .2*equity+1e-7 or len(self.positions) > 4:
            raise ValueError("combined exposure")
        self.max_used = max(self.max_used, used/equity)
        self.max_pairs = max(self.max_pairs, len(self.positions))

    def replay(self, t, rows, trend, tickets, closing, boundary):
        self.closing, self.boundary = closing, boundary
        old = len(self.log)
        self.step(rows, (trend, tickets), t)
        for r in self.log[old:]:
            r["kind"] = "carry" if r["long"].startswith("spot:") else "trend"


def main(dest=DEST, modes=MODES, factory=Combined, prepare=None, *, periods=PERIODS, source=OUT):
    dest.mkdir(exist_ok=True, parents=True)
    results, decisions, peaks = [], [], []
    for period, start, stop in periods:
        tickets, exits, signals = events(period, source)
        books = [factory(mode, bp) for mode in modes for bp in (20, 30)]
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            carry = {r.coin for t, batch in tickets.items() if begin <= t < end for r in batch}
            carry.update(p.short for b in books for p in b.positions if is_spot(p))
            coins = carry | {c for (t, _, _), batch in signals.items() if begin <= t < end
                             for _, l, s in batch for c in (l, s)}
            frames = {c: market(c, m, end) for c in coins}
            if prepare:
                prepare(books, frames, signals, begin, end)
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            for c in carry:
                x = pd.concat([prices(SPOT/f"{c}USDT-5m-{d}.zip", True) for d in parts(m)])
                streams["spot:"+c] = iter(x.reindex(range(begin, end, STEP)).itertuples(index=False))
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                for b in books:
                    b.replay(t, rows, signals.get((t, b.signal, b.bp), ()), tickets.get(t, ()),
                             exits.get(t+STEP, {}), t+STEP == end)
            print(m, [len(b.log) for b in books], flush=True)
        for b in books:
            results.append((period, start, b))
            peaks.append(dict(period=period, phase=b.phase, bp=b.bp, pairs=b.max_pairs,
                              reserve_pct=100*b.max_used))
            decisions.extend(dict(period=period, phase=b.phase, bp=b.bp, start=stamp(t),
                                  kind=k, long=l, short=s, outcome=v) for t, k, l, s, v in b.decisions)
    save(results, dest)
    for name, rows in (("reservations", peaks), ("decisions", decisions)):
        pd.DataFrame(rows).to_csv(dest/(name+".csv"), index=False, encoding="utf-8-sig")
    return results


if __name__ == "__main__":
    main()
