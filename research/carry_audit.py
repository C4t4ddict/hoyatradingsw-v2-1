"""Independent cash-flow checks on full trades, slices, idle credits and settlements."""
import numpy as np
import pandas as pd

from research.carry_limit import DEST as BASE
from research.carry_stages import DEST

RESULT = DEST/"audit"


def read(folder, name):
    return pd.read_csv(folder/(name+".csv"), dtype={"phase": str})


def combined(name):
    ref = read(BASE, name)
    return pd.concat([ref[ref.phase == "23"], read(DEST, name)], ignore_index=True)


def check_trades(g):
    fee = g.bp/20000
    price = g.qty*(g.spot_exit-g.spot_open+g.perp_open-g.perp_exit)
    maker = g.kind.isin(("maker", "retry", "limit"))
    cost = g.qty*(fee*(g.spot_open+g.spot_exit+g.perp_exit)+g.perp_open*np.where(maker, .0002, fee))
    np.testing.assert_allclose(price, g.gross, atol=1e-8)
    np.testing.assert_allclose(cost, g.cost, atol=1e-8)
    np.testing.assert_allclose(g.net, price-cost+g.funding, atol=1e-8)
    if (g.buffer_pct <= 0).any() or not np.isfinite(g.buffer_pct).all():
        raise ValueError("margin failure")
    for _, group in g.groupby("coin"):
        until = 0
        for row in group.itertuples():
            if pd.Timestamp(row.start).timestamp() < until:
                raise ValueError("overlapping or premature restart")
            if row.reason != "partial":
                until = pd.Timestamp(row.end).timestamp() + (259200 if row.pause else 0)


def main():
    RESULT.mkdir(exist_ok=True)
    stats, journal, daily = [combined(k) for k in ("summary", "journal", "daily")]
    events, reserves, settlements = [read(DEST, k) for k in ("events", "reserves", "settlements")]
    ref = read(BASE, "journal")
    np.testing.assert_allclose(ref[ref.phase == "26"].net, journal[journal.phase == "26"].net)
    stats["partials"] = stats.partials.fillna(0).astype(int)
    stats["idle"] = stats.idle.fillna(0.)
    stats["trading"] = stats.net-stats.idle
    stats["stop_pct"] = 100*stats.stops/stats.trades.replace(0, np.nan)
    for stat in stats.itertuples():
        def pick(df):
            return df[(df.period == stat.period) & (df.phase == stat.phase) & (df.bp == stat.bp)]
        g, d, a, s = map(pick, (journal, daily, reserves, settlements))
        check_trades(g)
        closed = g[g.reason != "partial"]
        assert len(closed) == stat.trades and (closed.reason == "stop").sum() == stat.stops
        assert len(g)-len(closed) == stat.partials and len(d) == (1096 if stat.period == "3Y" else 91)
        cash = 3000+g.net.cumsum().to_numpy()
        if len(a):
            credit = np.r_[0., a.change.cumsum()]
            cash += credit[a.time.to_numpy().searchsorted(g.end.to_numpy(), side="right")]
        np.testing.assert_allclose(cash, g.cash, atol=1e-6, rtol=0)
        np.testing.assert_allclose([g.cost.sum(), g.net.sum(), a.change.sum(), d.nav.iloc[-1]],
                                   [stat.cost, stat.trading, stat.idle, 3000+stat.net], atol=1e-6)
        if stat.phase.startswith("34"):
            keys = ["coin", "start"]
            actual = s.groupby(keys).amount.sum()
            expected = g.groupby(keys).funding.sum()
            np.testing.assert_allclose(actual.reindex(expected.index, fill_value=0), expected, atol=1e-8)
        if stat.phase not in ("23", "26"):
            e = pick(events)
            entries = e[e.action.isin(["maker", "retry", "taker"])]
            assert len(entries) == len(closed)
            sizes = g.groupby(["coin", "start"]).qty.sum()
            for entry in entries.itertuples():
                np.testing.assert_allclose(entry.qty, sizes[entry.coin, entry.time])
    ko = journal[journal.phase.str.isnumeric()].copy()
    ko.reason = ko.reason.replace(dict(stop="손절", partial="부분 축소", boundary="편출 또는 종료",
                                       resize="비중 조정", margin="증거금 경보", negative="펀딩 악화",
                                       sunset="계약 종료 전", lock="계좌 중단"))
    ko.columns = "기간 단계 비용bp 종목 진입유형 진입기준KST 종료KST 절반복구 신호값 종료수량 현물진입 선물진입 현물종료 선물종료 가격손익 비용 펀딩 순손익 종료사유 중단 진입기준액 잔액 최악평가% 최소증거금여유%".split()
    for name, df in dict(summary=stats, journal=journal, daily=daily, events=events,
                         reserves=reserves, settlements=settlements, trades_ko=ko).items():
        df.to_csv(RESULT/f"{name}.csv", index=False, encoding="utf-8-sig")
    print(stats[["period", "phase", "trades", "ret", "cost", "dd", "stops", "partials",
                 "worst", "trading", "idle"]].round(5).to_string(index=False))


if __name__ == "__main__":
    main()
