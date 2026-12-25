"""Compare daily-start account returns to schedule-specific ex-post upper bounds."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_ceiling import windows
from research.carry_divergence_audit import verify
from research.carry_pullback import DEST, OUT
from research.carry_venues import PERIODS
from research.carry_pairs import DAY, stamp


def bounds(g, hours, days, size):
    if len(g) != days*(24//hours) or not np.array_equal(g.day, np.repeat(np.arange(days), 24//hours)):
        raise ValueError("incomplete slots")
    if not np.isfinite(g.gain).all() or (g.gain < 0).any():
        raise ValueError("invalid gain")
    logs = np.log1p(g.gain.to_numpy()*size).reshape(days, -1).sum(axis=1)
    return 100*np.expm1(np.convolve(logs, np.ones(3), mode="valid"))


def audit(dest):
    dest.mkdir(exist_ok=True, parents=True)
    slots = pd.read_csv(DEST/"slots.csv")
    journal = pd.read_csv(DEST/"journal.csv")

    def read(name):
        return pd.concat([pd.read_csv(p/(name+".csv")) for p in (OUT/"p38", DEST)], ignore_index=True)

    s, daily = read("summary"), read("daily")
    all_windows, limits = [], []
    for period, start, stop in PERIODS:
        days = (stop-start)//DAY
        dates = [stamp(t) for t in range(start+DAY, stop+1, DAY)]
        frame = pd.DataFrame(dict(period=period, end=dates[2:]))
        for h in (1, 4, 12):
            g = slots[(slots.period == period) & (slots.hours == h)]
            expected = pd.date_range(stamp(start), periods=days*(24//h), freq=f"{h}h")
            if not np.array_equal(pd.to_datetime(g.start), expected):
                raise ValueError("misaligned slots")
            for size in (.005, .02):
                w = bounds(g, h, days, size)
                frame[f"bound_{h}h_{size}"] = w
                limits.append(dict(period=period, hours=h, size=size, count=len(w),
                                   below=int((w < 5).sum()), minimum=w.min(), median=np.median(w),
                                   maximum=w.max(), lowest_end=frame.end.iloc[w.argmin()]))
        for i, r in s[s.period == period].iterrows():
            def select(df):
                return df[(df.phase == r.phase) & (df.bp == r.bp) & (df.period == period)]
            d = select(daily)
            if d.end.tolist() != dates:
                raise ValueError("daily coverage")
            actual = windows(np.r_[3000., d.nav])
            if r.phase == 43:
                verify(select(journal), r)
                if (actual > frame["bound_4h_0.005"]+1e-8).any():
                    raise ValueError("bound violation")
            np.testing.assert_allclose([actual.max(), (actual >= 5).sum(), d.nav.iloc[-1]-3000],
                                       [r.best72, r.hits, r.net], atol=1e-7)
            s.loc[i, "min72"] = actual.min()
            s.loc[i, "median72"] = np.median(actual)
            s.loc[i, "stop_pct"] = r.stops*100/r.trades if r.trades else np.nan
            frame[f"phase{r.phase}_{r.bp}"] = actual
        if len(frame.columns) != 11:
            raise ValueError("missing scenario")
        all_windows.append(frame)
    summary = pd.DataFrame(limits)
    for name, data in dict(windows=pd.concat(all_windows), journal=journal, limits=summary,
                           summary=s, daily=daily).items():
        data.to_csv(dest/(name+".csv"), index=False, encoding="utf-8-sig")
    print(summary.round(5).to_string(index=False))
    print(s[["period", "phase", "bp", "trades", "stops", "ret", "cost", "dd", "worst", "min72",
             "median72", "best72", "safe", "halted"]].round(6).to_string(index=False))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit43")
