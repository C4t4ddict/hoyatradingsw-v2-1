"""Local BTC perpetual range worker. Default mode is simulation."""
import argparse
import math
import json
import sqlite3
import time
from pathlib import Path

import requests

from entry_confirmation import screen
from profit_trail import advance
from maker_entry import MAKER_COST, crossed
from sentiment_filter import filter_entry
from compound_sizing import COST, MIN_NET_BPS, account, plan, target_price
from range_signal import BAR, signal, regime_entry


def market(*, demo=False):
    base = "https://fapi.binance.com/fapi/v1/"
    if demo:
        from demo_exchange import HOST
        base = HOST + "/fapi/v1/"
    def get(path, **params):
        response = requests.get(base + path, params=dict(symbol="BTCUSDT", **params), timeout=5)
        response.raise_for_status()
        return response.json()

    bars = get("klines", interval="15m", limit=97)
    quote = get("premiumIndex")
    now = int(time.time()*1000)
    price = float(quote["markPrice"])
    if abs(now-int(quote["time"])) > 15000 or not 0 < price < float("inf"):
        raise ValueError("stale mark")
    rows = [[int(r[0]), *map(float, r[1:6])] for r in bars if int(r[6]) < now]
    s = signal(rows, now)
    if abs(price/s["close"]-1) >= .01:
        s.update(regime="shock", side=0)
    try:
        rate = float(quote.get("lastFundingRate"))
        if math.isfinite(rate):
            s["entry_funding"] = rate
            s["next_funding"] = int(quote.get("nextFundingTime", 0))
    except (ValueError, TypeError):
        pass  # Missing funding blocks entries only.
    return now, s, price


def exit_reason(p, price, s, now):
    if (price-p["stop"])*p["side"] <= 0:
        return "stop"
    if p.get("target_pct") and s["regime"] == "shock":
        return "shock"
    if p.get("trail_gap"):
        ratio = p.get("funding", 0.)/(float(p["qty"])*p["entry"])
        if advance(p, price, ratio):
            return "trail"
    elif (price-p["target"])*p["side"] >= 0:
        return "target"
    if p.get("target_pct"):
        if p["reversal"] and s["regime"] == ("down" if p["side"] == 1 else "up"):
            return "reversal"
        return None
    if s["regime"] != "range":
        return s["regime"]
    if now-p["opened"] >= 8*BAR:
        return "timeout"


def paper(state, now, s, price, leverage):
    cash = state["cash"]
    p = state.get("position")
    allowed = account(state, cash, now)
    pending = state.get("pending")
    if pending and not p:
        if now >= pending["expires"] or not allowed or s["regime"] == "shock":
            state["pending"] = None
            return "cancel"
        if not crossed(pending, price, price):
            return "waiting"
        p = dict(pending, opened=now, funding=0., next_funding=s.get("next_funding"))
        if p.get("target_pct"):
            p["target"] = target_price(p["entry"], p["side"], p["leverage"], p["target_pct"])
        state.update(pending=None, position=p)
        if not exit_reason(p, price, s, now):
            return "enter"
    if p:
        due = p.get("next_funding")
        if (due and p["opened"] < due <= now and s.get("next_funding", 0) > now
                and "entry_funding" in s):
            p["funding"] += p["side"]*p["qty"]*price*s["entry_funding"]
            p["next_funding"] = s["next_funding"]
            if p.get("target_pct"):
                p["target"] = target_price(p["entry"], p["side"], p["leverage"],
                                           p["target_pct"], p["funding"]/(p["qty"]*p["entry"]))
        reason = exit_reason(p, price, s, now)
        if reason:
            pnl = p["qty"]*((price-p["entry"])*p["side"] - COST*price
                             - (MAKER_COST if p.get("maker") else COST)*p["entry"])
            pnl -= p.get("funding", 0.)
            state.update(cash=cash+pnl, position=None, losses=state["losses"]+1 if pnl < 0 else 0,
                         last=s["bar"], trade=dict(**p, exit=price, pnl=pnl, reason=reason))
            account(state, state["cash"], now)
            return "exit"
    elif allowed and state.get("last") != s["bar"] and now-s["bar"] < 90000:
        state["last"] = s["bar"]
        order = plan(s, price, cash, cash, leverage, metrics=state.setdefault("last_estimate", {}))
        if order and order.get("maker"):
            state["pending"] = order
            return "waiting"
        if order:
            state["position"] = dict(**order, opened=now)
            return "enter"
    return "hold"


def run(args):
    folder = Path(__file__).resolve().parent / "data" / "range"
    folder.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(folder / "worker.lock", timeout=0)
    lock.execute("BEGIN EXCLUSIVE")
    if args.live or args.demo:
        from range_live import connect, live
        from demo_exchange import connect_demo
        ex = connect_demo() if args.demo else connect()
    db = sqlite3.connect(folder / ("demo.db" if args.demo else "live.db" if args.live else "paper.db"))
    db.execute("CREATE TABLE IF NOT EXISTS events (ts INTEGER, action TEXT, payload TEXT)")
    row = db.execute("SELECT payload FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
    state = json.loads(row[0]) if row else dict(cash=args.cash)

    def save(action):
        with db:
            db.execute("INSERT INTO events VALUES(?,?,?)", (now, action, json.dumps(state, allow_nan=False)))

    while True:
        now, s, price = market(demo=args.demo)
        s["maker"] = args.maker
        s["min_net_bps"] = args.min_net_bps
        if args.regime_hold:
            s = regime_entry(s, args.target_pct, args.reversal)
            if args.target_pct == 10 and not args.fixed_target:
                s["trail_gap"] = args.trail_gap
        if (args.phase8 and s["side"] and not state.get("position") and not state.get("pending")
                and state.get("last") != s["bar"] and now-s["bar"] < 90000):
            s = screen(s, args.demo, args.phase8_stage)
            state["confirmation"] = s["confirmation"]
            if not s["side"]:
                state["last"] = s["bar"]
        if args.sentiment and s["side"] and not state.get("position") and state.get("last") != s["bar"] and now-s["bar"] < 90000:
            s = filter_entry(s, now)
            state["sentiment"] = {k: s.get(k) for k in ("fear", "funding", "filter_status", "bar")}
            print("Fear & Greed Index by Alternative.me", state["sentiment"], flush=True)
        state.update(regime=s["regime"], mark=price, sentiment_enabled=args.sentiment)
        if args.live or args.demo:
            action = live(ex, state, now, s, price, args.leverage, save, exit_reason)
        else:
            action = paper(state, now, s, price, args.leverage)
        save(action)
        print(now, s["regime"], price, action, state.get("cash"), flush=True)
        if args.once:
            return
        time.sleep(10)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--leverage", type=int, choices=(3, 4, 5), default=3)
    parser.add_argument("--cash", type=float, default=1000)
    parser.add_argument("--phase8", action="store_true", help="multi-timeframe regime entry")
    parser.add_argument("--phase8-stage", choices=("trend","confirm","full"),
                        help="select a Phase 8 stage, implies --phase8")
    parser.add_argument("--regime-hold", action="store_true")
    parser.add_argument("--target-pct", choices=(5, 10), type=int, default=10)
    parser.add_argument("--trail-gap", type=float, choices=(.5,1.,2.), default=.5,
                        help="drawdown in margin percentage points after reaching +10%%")
    parser.add_argument("--fixed-target", action="store_true")
    parser.add_argument("--reversal", action="store_true")
    parser.add_argument("--maker", action="store_true")
    parser.add_argument("--sentiment", action="store_true")
    parser.add_argument("--min-net-bps", type=float, default=MIN_NET_BPS,
                        help="minimum estimated net return on notional in basis points")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.phase8_stage:
        args.phase8 = True
    if args.phase8:
        args.phase8_stage = args.phase8_stage or "full"
        args.regime_hold = True
    if not math.isfinite(args.min_net_bps) or args.min_net_bps <= 0:
        parser.error("--min-net-bps must be positive and finite")
    if (args.live or args.demo) and args.once:
        parser.error("live mode requires continuous supervision")
    try:
        run(args)
    except Exception as exc:
        raise SystemExit(f"Worker stopped ({type(exc).__name__}). Check position and orders before restart.") from None
