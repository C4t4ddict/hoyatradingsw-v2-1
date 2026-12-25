"""Audit account-level outcomes and attribute gains to added futures contracts."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_ceiling import windows
from research.carry_divergence_audit import verify
from research.carry_perp_universe import DEST, OUT
from research.carry_pairs import DAY, stamp
from research.carry_venues import PERIODS


def attribute(journal, coverage):
    result = journal.copy()
    status = coverage.set_index(["month", "coin"]).status.to_dict()
    months = pd.to_datetime(journal.start).dt.tz_localize("Asia/Seoul").dt.tz_convert("UTC").dt.strftime("%Y-%m")
    for leg in ("long", "short"):
        result[leg+"_source"] = [status[m, c] for m, c in zip(months, journal[leg])]
    result["expanded"] = (result.long_source != "loaded") | (result.short_source != "loaded")
    return result


def audit(dest):
    dest.mkdir(exist_ok=True, parents=True)
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    checks = pd.read_csv(DEST/"market_checks.csv")
    if len(checks) != 800 or checks.duplicated(["month", "coin"]).any():
        raise ValueError("incomplete monthly universe")
    if checks.bad_marks.sum():
        raise ValueError("incomplete mark data")
    if len(checks.merge(coverage, validate="one_to_one")) != 800:
        raise ValueError("coverage mismatch")

    def read(name):
        return pd.concat([pd.read_csv(p/(name+".csv")) for p in (OUT/"p38", OUT/"p43", DEST)],
                         ignore_index=True)

    s, d = read("summary"), read("daily")
    j = attribute(pd.read_csv(DEST/"journal.csv"), coverage)
    compare = []
    for period, start, stop in PERIODS:
        dates = [stamp(t) for t in range(start+DAY, stop+1, DAY)]
        w = pd.DataFrame(dict(period=period, end=dates[2:]))
        for i, r in s[s.period == period].iterrows():
            def select(data):
                return data[(data.period == period) & (data.phase == r.phase) & (data.bp == r.bp)]

            g = select(d)
            if g.end.tolist() != dates:
                raise ValueError("missing day")
            y = windows(np.r_[3000., g.nav])
            np.testing.assert_allclose([y.max(), (y >= 5).sum(), g.nav.iloc[-1]-3000],
                                       [r.best72, r.hits, r.net], atol=1e-7)
            w[f"p{r.phase}_{r.bp}"] = y
            s.loc[i, "min72"] = y.min()
            s.loc[i, "median72"] = np.median(y)
            s.loc[i, "stop_pct"] = r.stops/r.trades*100 if r.trades else np.nan
            if r.phase == 44:
                ledger = select(j)
                verify(ledger, r)
                s.loc[i, "new_count"] = ledger.expanded.sum()
                s.loc[i, "new_net"] = ledger[ledger.expanded].net.sum()
                s.loc[i, "buffer_min"] = ledger.buffer_pct.min()
        if len(w.columns) != 7:
            raise ValueError("missing scenario")
        compare.append(w)
    for name, data in dict(journal=j, daily=d, windows=pd.concat(compare), summary=s,
                           coverage=checks.merge(coverage)).items():
        data.to_csv(dest/(name+".csv"), index=False, encoding="utf-8-sig")
    print(s[["period", "phase", "bp", "trades", "stops", "ret", "net", "cost", "dd", "min72",
             "best72", "worst", "safe", "halted", "new_count", "new_net"]].round(5).to_string(index=False))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit44")
