"""Reconcile three experiments against the fixed Phase 23 journal and export Korean rows."""
import numpy as np
import pandas as pd

from research.carry_bybit import ROOT as VENUE
from research.carry_limit import DEST as LIMIT
from research.carry_relative import DEST as RELATIVE
from research.carry_replay import OUT

RESULT = OUT/"comparison"


def read(path, name):
    return pd.read_csv(path/(name+".csv"), dtype={"phase": str})


def normalise(j):
    j = j.copy()
    if "coin" in j:
        j["long"] = j.coin+" spot"
        j["short"] = j.coin+" perp"
        j["qty_l"] = j["qty_s"] = j.qty
        j["fund_l"], j["fund_s"] = 0., j.funding
        j = j.rename(columns=dict(spot_open="long_entry", spot_exit="long_exit",
                                  perp_open="short_entry", perp_exit="short_exit"))
    return j


def check(j, s, d):
    for stat in s.itertuples():
        def select(x):
            return x[(x.period == stat.period) & (x.phase == stat.phase) & (x.bp == stat.bp)]
        g = select(j)
        nav = select(d).nav
        assert len(g) == stat.trades and len(nav) == (1096 if stat.period == "3Y" else 91)
        assert abs(nav.iloc[-1]-3000-g.net.sum()) < 1e-6
        assert np.allclose(g.cash, 3000+g.net.cumsum(), atol=1e-7, rtol=0)
        assert abs(g.cost.sum()-stat.cost) < 1e-7 and abs(stat.ret-g.net.sum()/30) < 1e-7
        assert sum(g.reason == "stop") == stat.stops
        assert (g.buffer_pct > 0).all()
        gross = (g.long_exit-g.long_entry)*g.qty_l + (g.short_entry-g.short_exit)*g.qty_s
        fee = stat.bp/20000
        maker = {"26": .0002, "26S": .0005}.get(stat.phase, fee)
        cost = fee*((g.long_entry+g.long_exit)*g.qty_l+g.short_exit*g.qty_s)+maker*g.short_entry*g.qty_s
        assert np.allclose(cost, g.cost) and np.allclose(gross, g.gross)
        assert np.allclose(gross-cost+g.fund_l+g.fund_s, g.net)
        if stat.phase == "27":
            assert np.allclose(g.qty_l, g.qty_s)
        elif stat.phase == "28":
            assert np.allclose(g.qty_l*g.long_entry, g.qty_s*g.short_entry)
        resume = {}
        for r in g.itertuples():
            for coin in (r.long, r.short):
                key = coin[3:] if stat.phase == "27" else coin.split()[0]
                assert pd.Timestamp(r.start).timestamp() >= resume.get(key, 0)
            for coin in (r.long, r.short):
                key = coin[3:] if stat.phase == "27" else coin.split()[0]
                resume[key] = pd.Timestamp(r.end).timestamp() + (259200 if r.pause else 0)


def main():
    RESULT.mkdir(exist_ok=True)
    folders = [LIMIT, VENUE/"result", RELATIVE]
    s, d = [pd.concat([read(p, name) for p in folders]) for name in ("summary", "daily")]
    j = pd.concat([normalise(read(p, "journal")) for p in folders])
    s["stop_pct"] = 100*s.stops/s.trades.replace(0, np.nan)
    check(j, s, d)
    ref = read(OUT, "journal").query("phase=='23' and bp==20")
    assert np.allclose(j[j.phase == "23"].net, ref.net)
    orders = read(LIMIT, "orders")
    orders["start"] = pd.to_datetime(orders.ms, unit="ms", utc=True).dt.tz_convert("Asia/Seoul").dt.strftime("%Y-%m-%d %H:%M")
    for phase in ("26", "26S"):
        a = orders[orders.phase == phase]
        assert len(a) == len(ref)
        assert sorted(zip(a.coin, a.start)) == sorted(zip(ref.coin, ref.start))
        assert sum(a.outcome == "filled") == len(j[j.phase == phase])
    columns = "period phase long short start end probe qty_l qty_s long_entry short_entry long_exit short_exit gross fund_l fund_s cost net reason pause before cash worst_pct buffer_pct".split()
    ko = j[(j.bp == 20) & (j.phase != "26S")][columns].copy()
    ko.reason = ko.reason.replace(dict(stop="손절", margin="증거금 경보", boundary="편출 또는 종료",
                                       negative="펀딩 악화", target="익절", timeout="보유 만료",
                                       resize="비중 조정", lock="계좌 중단", sunset="계약 종료 전"))
    ko.columns = "기간 단계 롱 숏 진입기준KST 종료KST 절반복구 롱수량 숏수량 롱진입 숏진입 롱종료 숏종료 가격손익 롱펀딩 숏펀딩 비용 순손익 종료사유 중단 진입기준자산 종료후잔액 최악평가% 증거금여유%".split()
    for name, frame in dict(summary=s, daily=d, journal=j, orders=orders, trades_ko=ko).items():
        frame.to_csv(RESULT/f"{name}.csv", index=False, encoding="utf-8-sig")
    print(len(ko), "base trades", len(j), "including stress")


if __name__ == "__main__":
    main()
