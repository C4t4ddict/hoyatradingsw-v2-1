"""Export comparison journals and reconcile each cash ledger."""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from compound_sizing import COST

KST = timezone(timedelta(hours=9))
REGIME = {"up":"상승", "down":"하락", "range":"횡보"}
REASON = {"legacy":"기존종료", "stop":"손절", "target":"익절", "end":"기간종료", "shock":"급변",
          "reversal":"반전", "up":"상승전환", "down":"하락전환", "timeout":"시간"}
MODES = {"baseline":"기존", "maker":"지정가만", "5":"5%", "5R":"5% 반전",
         "10":"10%", "10R":"10% 반전"}


def stamp(ms):
    return datetime.fromtimestamp(ms/1000, KST).strftime("%Y-%m-%d %H:%M")


def export(data, dest):
    def save(name, fields, rows):
        with (dest/name).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(fields.split())
            writer.writerows(rows)
    summary, orders = [], []
    for coin, results in data.items():
        records = []
        for key, run in results.items():
            mode = MODES[key]
            cash = 1000.
            trades = run["trades"]
            for i, t in enumerate(trades, 1):
                cash += t["pnl"]
                if key == "baseline":
                    gross = t["qty"]*t["side"]*(t["exit"]-t["entry"])
                    t = dict(t, cash=cash, gross=gross, reason="legacy",
                             cost=COST*t["qty"]*(t["entry"]+t["exit"]),
                             roi=100*t["pnl"]/t["margin"])
                if abs(cash-t["cash"]) > 1e-7 or abs(t["gross"]-t["cost"]-t["funding"]-t["pnl"]) > 1e-7:
                    raise ValueError("inconsistent journal")
                records.append([mode, i, coin+"USDT", stamp(t["opened"]), stamp(t["ended"]),
                                REGIME[t["regime"]], "롱" if t["side"] == 1 else "숏",
                                t["net_bps"], t["entry"], t["exit"], t["qty"], t["margin"],
                                t["stop"], t["target"], REASON[t["reason"]], t["gross"],
                                t["cost"], t["funding"], t["pnl"], t["roi"], cash])
            if abs(cash-run["cash"]) > 1e-7:
                raise ValueError("ending balance mismatch")
            sent = run.get("orders", [])
            for t in sent:
                orders.append([coin, mode, stamp(t["sent"]), REGIME[t["regime"]],
                               "롱" if t["side"] == 1 else "숏", t["entry"], t["net_bps"],
                               "체결" if t["filled"] else "취소"])
            summary.append([coin, mode, len(sent), len(trades), sum(t["pnl"] > 0 for t in trades),
                            cash, (cash-1000)/10, run["drawdown_pct"]])
        save(coin+".csv", "시나리오 번호 종목 진입봉KST 종료봉KST 국면 방향 진입추정bp 진입가 종료가 수량 증거금 손절가 종료시목표가 사유 매매손익 비용 펀딩지급 순손익 증거금수익률% 잔고", records)
    save("orders.csv", "종목 시나리오 제출봉KST 국면 방향 지정가 추정bp 결과", orders)
    save("summary.csv", "종목 시나리오 지정가주문 거래 승리 잔고 수익률% 최대낙폭%", summary)


if __name__ == "__main__":
    root = Path("data/quarter")
    export({k: json.loads((root/(k+".comparison.json")).read_bytes())
            for k in ("BTC", "XRP", "ETH")}, root)
