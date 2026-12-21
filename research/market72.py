"""Build closed 15m signals and chronological 5m execution paths."""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from research.archive14 import ROOT as CACHE
from research.momentum72 import breakout
from research.profit72 import trigger
from research.timeframe72 import direction
from research.universe72 import DAY, MONTHS, ROOT, epoch, rotate

BAR = 900000
RECENT = 1789570800000
END = 1797433200000


def source(coin,month,begin,end):
    prior = datetime.fromtimestamp((epoch(month)-DAY)/1000, timezone.utc).strftime("%Y-%m")
    parts = [prior,month] if month!="2026-12" else [prior]+[f"2026-12-{i:02}" for i in range(1,17)]
    raw = pd.concat([pd.read_csv(CACHE/f"{coin}-{part}-bars.zip",usecols=[0,1,2,3,4,7])
                     for part in parts])
    raw.columns = ["t","open","high","low","close","quote"]
    raw = raw.set_index("t").reindex(np.arange(begin-2*DAY,end,300000))
    # Only pad a terminal archive gap for valuation, never as tradable data.
    if raw.close.isna().any():
        missing = raw.close.isna()
        if not missing.is_monotonic_increasing:
            raise ValueError("interior gap")
        raw.loc[missing,["open","high","low","close"]] = raw.close.dropna().iloc[-1]
        raw.loc[missing,"quote"] = 0.
    if raw.isna().any().any() or (raw.low<=0).any():
        raise ValueError(f"{coin} {month}: {raw.isna().any(axis=1).sum()} missing 5m bars")
    fees = []
    for part in [prior,month]:
        if part=="2026-12":
            fees.extend([x["fundingTime"],float(x["fundingRate"])]
                        for x in json.loads((CACHE/f"{coin}-dec.json").read_text()))
        else:
            fees.extend(pd.read_csv(CACHE/f"{coin}-{part}-fees.zip",usecols=[0,2]).values.tolist())
    ts,rate = np.array(sorted(fees)).T
    x = raw.to_numpy().reshape(-1,3,5)
    times = raw.index.to_numpy()[::3]
    bars = pd.DataFrame(dict(open=x[:,0,0],high=x[:,:,1].max(1),low=x[:,:,2].min(1),
                             close=x[:,-1,3],quote=x[:,:,4].sum(1)),index=times)
    j = ts.searchsorted(times,side="right")
    if (j==0).any() or ((times-ts[j-1]>43200000) & (bars.quote>0)).any():
        raise ValueError(f"funding gap {coin} {month}")
    cumulative = np.r_[0.,rate.cumsum()]
    debit = (cumulative[ts.searchsorted(times+BAR,side="right")]-cumulative[j])*bars.close
    signals = breakout(bars)
    signals["hour"] = direction(bars)
    signals["funding"] = rate[ts.searchsorted(times,side="left")-1]
    signals["move"] = bars.close.shift(1)/bars.close.shift(17)-1
    gap = abs(bars.open/bars.close.shift()-1)
    signals["shock"] |= (gap>=.01) | (bars.quote.shift()==0)
    signals.loc[(gap>.002) | (bars.quote.shift().rolling(96).min()<=0),"side"] = 0
    subs = raw.iloc[576:,:4].reset_index().values.tolist()
    return signals.iloc[192:],subs,debit.iloc[192:].tolist()


def market(month,begin,end,coins,history):
    selected = {t:rotate(history,coins,t) for t in range(begin//DAY*DAY,end,DAY)}
    feeds = {}
    for coin in coins:
        signals,subs,debit = source(coin,month,begin,end)
        rows = []
        if coin=="BTC":
            benchmark = signals.move.to_numpy()
        for i,(t,side,score,atr,shock,hour,funding,move) in enumerate(signals.itertuples(name=None)):
            sub = subs[3*i:3*i+3]
            order = None
            if side and not shock:
                order = dict(entry=sub[0][1]*(1-side*.0002),regime="up" if side==1 else "down",
                             side=side,net_bps=score,aligned=side==hour,atr=atr,funding=funding,move=move,
                             rotated=coin in selected[t//DAY*DAY],dynamic=trigger(atr))
            rows.append([t,sub,order,shock,debit[i]])
        feeds[coin] = rows
    if "BTC" in feeds:
        for rows in feeds.values():
            for i,row in enumerate(rows):
                if row[2]:
                    row[2]["benchmark"] = float(benchmark[i])
    return feeds,selected


def variant(feeds,hour=False,rotation=False,dynamic=False):
    def screen(order):
        if not order or (hour and not order["aligned"]) or (rotation and not order["rotated"]):
            return None
        return dict(order,activation=order["dynamic"] if dynamic else 10.)
    return {k:[[t,s,screen(o),shock,fee] for t,s,o,shock,fee in v] for k,v in feeds.items()}
