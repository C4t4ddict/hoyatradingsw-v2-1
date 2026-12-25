"""Leave-one-out peer rotation, with independent accounts for each grouping."""
import numpy as np
import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p50"
MODES = ("Peers", "Surge", "Control", "Theme")
BASKETS = [set("ETH SOL BNB ADA AVAX NEAR SUI APT TON FTM SEI".split()),
           set("DOGE 1000SHIB 1000PEPE".split())]
BLOCK = 4*HOUR


def candles(x):
    h = x.groupby(x.index//BLOCK).agg(dict(open="first", close="last", volume="sum",
                                         fresh="sum"))
    count = x[["open", "close", "volume"]].groupby(x.index//BLOCK).count().min(axis=1)
    return pd.DataFrame(dict(move=h.close/h.open-1, turn=h.volume)).where(
        (count == 48) & (h.fresh == 48) & (h.volume > 0), axis=0)


def median(values):
    a = sorted(values)
    m = len(a)//2
    return (a[m]+a[-m-1])/2


def signals(names, move, turn):
    result = {k: {} for k in MODES}
    valid = (np.isfinite(move).all(axis=0) & np.isfinite(turn).all(axis=0)
             & (turn[:-1].sum(axis=0) >= 70e6))
    btc = names.index("BTC")
    if not valid[btc]:
        return result
    idx = sorted((i for i in np.flatnonzero(valid) if i != btc), key=names.__getitem__)
    if len(idx) < 4:
        return result
    rel = move[:, idx]-move[:, btc, None]
    multiple = turn[-1, idx]/turn[:-1, idx].mean(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(rel[:-1].T)
    coins = [names[i] for i in idx]
    for i, c in enumerate(coins):
        own = rel[-1, i]
        if abs(own) > .01:
            continue
        others = [j for j in range(len(coins)) if j != i]
        peers = sorted((j for j in others if np.isfinite(corr[i, j])),
                       key=lambda j: (-corr[i, j], coins[j]))[:3]
        control = [(i+k) % len(coins) for k in (1, 2, 3)]
        basket = next((b for b in BASKETS if c in b), set())
        theme = [j for j in others if coins[j] in basket]
        for mode, group in (("Peers", peers), ("Control", control), ("Theme", theme)):
            if len(group) < (2 if mode == "Theme" else 3):
                continue
            lead = median(rel[-1, j] for j in group)
            if lead < .01 or lead-own < .005:
                continue
            mult = median(multiple[j] for j in group)
            record = dict(peers="|".join(coins[j] for j in group), lead=lead, own=own,
                          multiple=mult, peer_moves="|".join(str(rel[-1, j]) for j in group),
                          peer_turns="|".join(str(multiple[j]) for j in group))
            result[mode][c] = record
            if mode == "Peers" and mult >= 1.5:
                result["Surge"][c] = record
    return result


class Sector(Pairs):
    size = .005
    equal_units = False
    limit = 1

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.entry = None

    def enter(self, rows, records, t):
        if self.positions or not records or not rows["BTC"].fresh:
            return
        orders = [(r["lead"], c, "BTC") for c, r in records.items() if rows[c].fresh]
        super().enter(rows, orders, t)
        if self.positions:
            self.entry = records[self.positions[0].long]

    def step(self, rows, records, t, leaving=()):
        old = len(self.log)
        super().step(rows, records, t, leaving)
        if len(self.log) > old:
            self.log[-1].update(self.entry)
            self.entry = None

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= 12*HOUR else ""


def main():
    universe = manifest()
    results = []
    for period, start, stop in PERIODS:
        books = [Sector(mode, bp) for mode in MODES for bp in (20, 30)]
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            streams, panel = {}, {}
            names = universe[m]
            for c in names:
                x = market(c, m, end)
                h = candles(x)
                panel[c] = pd.concat([tails[c], h]) if c in tails else h
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = {c: h.tail(43) for c, h in panel.items()}
            data = pd.concat(panel, axis=1).reindex(range(epoch(m)//BLOCK-43, (end-1)//BLOCK+1))
            move, turn = (data.xs(k, axis=1, level=1)[names].to_numpy() for k in ("move", "turn"))
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                records = {}
                if t % BLOCK == 0 and t+STEP < end:
                    j = t//BLOCK-epoch(m)//BLOCK
                    records = signals(names, move[j:j+43], turn[j:j+43])
                for b in books:
                    b.step(rows, records.get(b.phase, {}), t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
