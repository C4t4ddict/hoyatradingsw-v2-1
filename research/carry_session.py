"""NYSE regular-day clock study on perpetual futures. See PHASE46_DESIGN."""
from datetime import datetime, time
from zoneinfo import ZoneInfo

import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p46"
NY = ZoneInfo("America/New_York")
# Holidays plus shortened days, including the 2025 national day of mourning.
SKIP = {
    2023: "0102 0116 0220 0407 0529 0619 0703 0704 0904 1123 1124 1225",
    2024: "0101 0115 0219 0329 0527 0619 0703 0704 0902 1128 1129 1224 1225",
    2025: "0101 0109 0120 0217 0418 0526 0619 0703 0704 0901 1127 1128 1224 1225",
    2026: "0101 0119 0216 0403 0525 0619 0703 0907 1126 1127 1224 1225",
}
MODES = {"Early": (7, False), "EarlyVol": (7, True), "Open": (10, False),
         "OpenVol": (10, True), "Close": (15.5, True)}


def sessions(begin, end):
    for day in pd.date_range(datetime.fromtimestamp(begin/1000, NY).date(),
                             datetime.fromtimestamp((end-1)/1000, NY).date()):
        if day.weekday() >= 5 or day.strftime("%m%d") in SKIP[day.year].split():
            continue
        midnight = int(datetime.combine(day.date(), time(), NY).timestamp()*1000)
        for mode, (hour, _) in MODES.items():
            t = midnight+int(hour*HOUR)
            if begin <= t and t+duration(mode) <= end:
                yield t, mode, midnight+int(min(hour, 10)*HOUR)


def duration(mode):
    return HOUR//2 if mode == "Close" else 2*HOUR


def feature(h):
    prior = h.volume.rolling(288).sum().shift(7)
    recent = h.volume.rolling(6).sum().shift()
    change = h.close.shift()/h.open.shift(6)-1
    valid = (prior >= 10_000_000) & (recent > 0) & h.fresh.rolling(294).min().shift().eq(1)
    return pd.DataFrame(dict(change=change.where(valid), multiple=48*recent/prior))


def rank(data, filtered):
    valid = [(c, v) for c, (v, multiple) in data.items() if not filtered or multiple >= 1.5]
    return [(a-b, l, s) for l, a in valid for s, b in valid if a > 0 > b and a-b >= .005]


class Session(Pairs):
    size = .005
    equal_units = False

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= duration(self.phase) else ""


def main():
    universe = manifest()
    results = []
    for period, start, stop in PERIODS:
        books = [Session(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            events = list(sessions(begin, end))
            signals = {u: {} for _, _, u in events}
            streams, next_tails = {}, {}
            for c in universe[m]:
                x = market(c, m, end)
                h = x[["open", "close", "volume", "fresh"]]
                if c in tails:
                    h = pd.concat([tails[c], h])
                next_tails[c] = h.tail(294).copy()
                for u, v, mult in feature(h).loc[list(signals)].itertuples():
                    signals[u][c] = (v, mult)
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            offers = {(t, mode): rank(signals[u], MODES[mode][1]) for t, mode, u in events}
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                for b in books:
                    orders = [(v, l, s) for v, l, s in offers.get((t, b.phase), ())
                              if rows[l].fresh and rows[s].fresh]
                    b.step(rows, orders, t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
