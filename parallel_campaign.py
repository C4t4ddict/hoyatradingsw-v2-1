"""Run python parallel_campaign.py alongside the public runtime collector."""
import json
import sqlite3
import time
from pathlib import Path

from momentum_allocation import Momentum
from paper_engine import DEFAULT_BASE_WEIGHTS, EventDrivenPaperEngine, VolTargetMomentumStrategy
from paper_live import paper_regime
from runtime_data import RuntimeStore, BAR_MS
from strategy_blend import Blend

DB = Path("data/comparison.db")


class Ledger:
    def __init__(self, db):
        self.db = db

    def append_event(self, **event):
        return self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?)",
                               (event["event_id"], json.dumps(event))).rowcount == 1


def advance(history, now, rate=None, path=DB):
    end = now//BAR_MS*BAR_MS
    if any(len(history[k]) < 1200 or history[k][-1][0]+BAR_MS != end for k in DEFAULT_BASE_WEIGHTS):
        raise ValueError("waiting for aligned bars")
    regime = paper_regime(history, rate)
    opens = {k: v[-1][1] for k,v in history.items()}
    prices = {k: v[-1][4] for k,v in history.items()}
    result = {}
    with sqlite3.connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS samples(name TEXT, ts INTEGER, nav REAL, snapshot TEXT, PRIMARY KEY(name,ts))")
        for name, cls in (("baseline", VolTargetMomentumStrategy), ("momentum", Momentum), ("blend", Blend)):
            row = db.execute("SELECT ts,snapshot,nav FROM samples WHERE name=? ORDER BY ts DESC LIMIT 1", (name,)).fetchone()
            if row and row[0] >= end:
                result[name] = row[2]
                continue
            strategy = cls(exposure_multiplier=regime["exposure_multiplier"])
            engine = EventDrivenPaperEngine(session_id=name, initial_cash=1000, ledger=Ledger(db), strategy=strategy)
            if row:
                engine.restore(json.loads(row[1]))
            engine.on_bar_open(timestamp_ms=end-BAR_MS, open_prices=opens)
            decision = engine.on_bar_close(history, now_ms=now)["decision"]
            if not decision["data_quality"]["ok"]:
                raise ValueError("invalid history")
            result[name] = engine.portfolio.equity(prices)
            db.execute("INSERT INTO samples VALUES(?,?,?,?)", (name,end,result[name],json.dumps(engine.snapshot())))
    return result


if __name__ == "__main__":
    store = RuntimeStore()
    while True:
        now = int(time.time()*1000)
        try:
            print(advance({k: store.candles(k, now) for k in DEFAULT_BASE_WEIGHTS},
                          now, store.funding_at(now//BAR_MS*BAR_MS)[1]), flush=True)
        except ValueError as error:
            print(error, flush=True)
        time.sleep(60)
