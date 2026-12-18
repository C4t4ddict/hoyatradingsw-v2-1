"""Public prices only. Commit each aligned paper interval atomically."""
import argparse
import json
import math
import sqlite3
import time
from pathlib import Path

import requests

from compound_sizing import plan
from range_signal import BAR, signal, regime_entry
from research.scale_out import COINS, PLANS
from research.shared_margin import initial, step


def public(route, **params):
    r = requests.get("https://fapi.binance.com/fapi/v1/"+route, params=params, timeout=12)
    r.raise_for_status()
    return r.json()


def snapshot(coin, end):
    symbol = coin+"USDT"
    raw = public("klines", symbol=symbol, interval="5m", limit=291, endTime=end-1)
    if len(raw)!=291:
        raise ValueError("short snapshot")
    candles, bars = [], []
    for i,row in enumerate(raw):
        t = end-(291-i)*300000
        o,h,low,c,v = map(float,row[1:6])
        if (int(row[0])!=t or not all(map(math.isfinite,(o,h,low,c,v)))
                or not 0<low<=min(c,o)<=max(c,o)<=h or v<=0):
            raise ValueError("invalid candle")
        candles.append([t,o,h,low,c,v])
        if i%3==2:
            group = candles[-3:]
            bars.append([t-600000,group[0][1],max(x[2] for x in group),
                         min(x[3] for x in group),c,sum(x[5] for x in group)])
    now = end-BAR
    fees = sorted((int(x["fundingTime"]),float(x["fundingRate"])) for x in
                  public("fundingRate",symbol=symbol,limit=5,endTime=end))
    past = [x for x in fees if x[0]<=now]
    if not past or now-past[-1][0]>43200000 or not all(math.isfinite(x[1]) for x in fees):
        raise ValueError("funding unavailable")
    s = signal(bars[:-1],now)
    price = bars[-1][1]
    if abs(price/s["close"]-1)>=.01:
        s.update(regime="shock",side=0)
    s = regime_entry(s)
    s["entry_funding"] = past[-1][1]
    order = plan(s,price,1000,1000,3)
    debit = sum(rate for ts,rate in fees if now<ts<=end)*bars[-1][4]
    return [now,[x[:5] for x in candles[-3:]],order,s["regime"]=="shock",debit]


def evolve(states, batch):
    report = {}
    for mode in PLANS:
        state = states.setdefault(mode,initial(COINS))
        trades,nav = step(state,batch,mode,adaptive=True)
        report[mode] = dict(nav=nav,trades=trades,open=len(state["positions"]))
    return report


def record(db, batch):
    t = batch[COINS[0]][0]
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS paper(t INTEGER PRIMARY KEY, batch TEXT, result TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS checkpoint(id INTEGER PRIMARY KEY, states TEXT)")
        last = db.execute("SELECT MAX(t) FROM paper").fetchone()[0]
        if last==t:
            if json.loads(db.execute("SELECT batch FROM paper WHERE t=?",(t,)).fetchone()[0])!=batch:
                raise ValueError("revised snapshot")
            return None
        row = db.execute("SELECT states FROM checkpoint WHERE id=1").fetchone()
        states = json.loads(row[0]) if row else {}
        if last is not None and (t!=last+BAR or set(states)!=set(PLANS)):
            raise ValueError("gap or lost checkpoint")
        result = evolve(states,batch)
        db.execute("INSERT INTO paper VALUES(?,?,?)",(t,json.dumps(batch,allow_nan=False),
                                                     json.dumps(result,allow_nan=False)))
        db.execute("REPLACE INTO checkpoint VALUES(1,?)",(json.dumps(states,allow_nan=False),))
    return result


def audit(db):
    states = {}
    count = 0
    for t,batch,result in db.execute("SELECT * FROM paper ORDER BY t"):
        data = json.loads(batch)
        if data[COINS[0]][0]!=t or evolve(states,data)!=json.loads(result):
            raise ValueError("replay mismatch")
        count += 1
    row = db.execute("SELECT states FROM checkpoint WHERE id=1").fetchone()
    if not row or states!=json.loads(row[0]):
        raise ValueError("checkpoint mismatch")
    return count


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=Path("data/forward_split.sqlite"))
    parser.add_argument("--polls",type=int,default=1,choices=range(1,97),metavar="1..96")
    parser.add_argument("--audit",action="store_true")
    args = parser.parse_args()
    args.db.parent.mkdir(exist_ok=True,parents=True)
    db = sqlite3.connect(args.db)
    try:
        if not args.audit:
            for i in range(args.polls):
                now = int(public("time")["serverTime"])
                if abs(time.time()*1000-now)>60000:
                    raise ValueError("stale server time")
                end = now//BAR*BAR
                result = record(db,{k:snapshot(k,end) for k in COINS})
                print(end,result,flush=True)
                if i+1<args.polls:
                    time.sleep(max(1,(end+BAR)/1000-time.time()+5))
        print("Verified intervals",audit(db))
    finally:
        db.close()
