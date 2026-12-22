"""Reconcile each portfolio independently, including failed one-minute orders."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_rotation_audit import KEY, OUT, reconcile, same

ROOTS = ("ref40", "p38", "p39", "p40")
SCENARIOS = (23, 26, 36, 38, 39, 40, 401)


def read(name):
    return pd.concat([pd.read_csv(OUT/f/(name+".csv")) for f in ROOTS
                      if (OUT/f/(name+".csv")).exists()], ignore_index=True)


def check_orders(j, o):
    keys = KEY+["coin", "start"]
    placed = j[j.phase.isin([38, 39, 40]) & (j.kind != "basis")]
    fills = o[o.outcome == "filled"]
    matched = placed.merge(fills, how="outer", on=keys, validate="one_to_one", indicator=True)
    if not matched._merge.eq("both").all() or o.duplicated(keys).any():
        raise ValueError("unmatched passive fill")
    same(matched.perp_open, matched.limit)
    same(matched.spot_open, matched.hedge)
    same(matched.qty*matched.perp_open, matched.amount)
    if not ((matched.high > matched.limit) &
            (matched.buy >= matched.amount+.02*matched.depth)).all():
        raise ValueError("passive liquidity")


def check_positions(g):
    events = [(r.start, 1, r.kind) for r in g.itertuples()]
    events += [(r.end, -1, r.kind) for r in g.itertuples()]
    active = basis = 0
    for _, direction, kind in sorted(events):
        active += direction
        basis += direction*(kind == "basis")
        if not (0 <= basis <= 1 and 0 <= active <= 4):
            raise ValueError("slot violation")
    if active or basis:
        raise ValueError("unclosed")


def audit(dest):
    dest.mkdir(exist_ok=True, parents=True)
    j, d, s, o, w = map(read, ("journal", "daily", "summary", "orders", "switches"))
    expected = {(period, phase, 20) for period in ("3Y", "91D") for phase in SCENARIOS}
    if set(s.set_index(KEY).index) != expected or len(s) != len(expected):
        raise ValueError("incomplete study")
    check_orders(j, o)
    for row in w.itertuples():
        g = j[(j.phase == row.phase) & (j.period == row.period)]
        sold = g[(g.end == row.end) & (g.coin == row.outgoing) & (g.reason == "rotate")]
        bought = g[(g.start == row.checked) & (g.coin == row.incoming)]
        if len(sold) != 1 or len(bought) != int(row.status == "filled") or row.advantage <= 0:
            raise ValueError("switch")
    if len(w) != j.reason.eq("rotate").sum():
        raise ValueError("missing exit")
    for i, row in s.iterrows():
        g = j[(j.phase == row.phase) & (j.period == row.period)]
        days = d[(d.phase == row.phase) & (d.period == row.period)]
        if len(days) != (1096 if row.period == "3Y" else 91):
            raise ValueError("daily coverage")
        if row.trades:
            reconcile(g, row, days)
            check_positions(g)
        else:
            same(days.nav, 3000)
            same([row.net, row.cost, row.ret, len(g)], 0.)
        same([g[k].sum() for k in ("gross", "funding", "cost", "net")],
             [row.gross, row.funding, row.cost, row.net])
        orders = o[(o.phase == row.phase) & (o.period == row.period)]
        s.loc[i, "attempts"] = len(orders)
        s.loc[i, "filled"] = orders.outcome.eq("filled").sum()
        s.loc[i, "basis_trades"] = g.kind.eq("basis").sum()
        s.loc[i, "basis_net"] = g.loc[g.kind == "basis", "net"].sum()
        s.loc[i, "buffer_min"] = g.buffer_pct.min()
    s["stop_pct"] = s.stops*100/s.trades.replace(0, np.nan)
    s["cost_per_trade"] = s.cost/s.trades.replace(0, np.nan)
    # Order-level logs cover only the new passive sleeve.
    s.loc[~s.phase.isin([38, 39, 40]), ["attempts", "filled"]] = np.nan
    s.loc[s.phase == 401, ["qualifying_bars", "qualifying_coins"]] = np.nan
    s = s.sort_values(KEY)
    new = j[j.phase.isin([38, 39, 40])].copy()
    new["spot_time"] = pd.to_datetime(new.start)+pd.to_timedelta(new.kind.ne("basis").astype(int), unit="min")
    new.columns = ("기간 단계 왕복비bp 종목 방식 선물진입KST 종료KST 복구진입 점수 수량 현물매수 선물매도 "
                   "현물매도 선물매수 가격손익 펀딩 비용 순손익 종료사유 대기 진입기준자산 정산잔액 최대평가손실률 "
                   "최소증거금여유율 현물진입KST").split()
    new.to_csv(dest/"Phase38-40.csv", index=False, encoding="utf-8-sig")
    w.loc[w.phase.isin([36, 38]), "unit"] = "ratio"
    coverage = pd.read_csv(OUT/"ref40/coverage.csv")
    for folder in ROOTS[1:]:
        pd.testing.assert_frame_equal(coverage, pd.read_csv(OUT/folder/"coverage.csv"))
    for name, frame in dict(summary=s, journal=j, daily=d, orders=o, switches=w,
                            coverage=coverage).items():
        frame.to_csv(dest/(name+".csv"), index=False, encoding="utf-8-sig")
    print(s[["period", "phase", "trades", "ret", "cost", "dd", "stops", "losses",
             "basis_trades", "basis_net", "attempts", "filled"]].round(5).to_string(index=False))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit40")
