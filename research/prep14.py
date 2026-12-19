"""Convert complete exchange months to a compact replay feed."""
import csv
import io
import json
from bisect import bisect_right
from datetime import datetime, timezone
from zipfile import ZipFile
from research.archive14 import ROOT, MONTHS, SYMBOLS
from compound_sizing import plan
from range_signal import BAR, signal, regime_entry


def rows(coin,kind):
    for m in MONTHS:
        with ZipFile(ROOT/f"{coin}-{m}-{kind}.zip") as z, z.open(z.namelist()[0]) as f:
            for r in csv.reader(io.TextIOWrapper(f)):
                if r[0].isdigit():
                    yield r


def generate(coin, source=rows, until=None):
    fees=[(int(x[0]),float(x[2])) for x in source(coin,"fees")]
    times=[x[0] for x in fees]
    assert all(0<b-a<=43200000 for a,b in zip(times,times[1:]))
    skipped=0
    bars=[]
    sub=[]
    begin=int(datetime(2023,5,1,tzinfo=timezone.utc).timestamp()*1000)
    with (ROOT/f"{coin}.jsonl").open("w") as dest:
        for i,r in enumerate(source(coin,"bars")):
            t=int(r[0])
            assert t==begin+i*300000,(coin,i,t,begin+i*300000)
            sub.append([t,*map(float,r[1:6])])
            if len(sub)<3:
                continue
            now,o=sub[0][:2]
            if len(bars)>=96:
                j=bisect_right(times,now)
                assert j and now-times[j-1]<43200000
                if any(x[5]==0 for x in bars[-96:]):
                    skipped += 1
                    order=None
                    s={"regime":"shock"}
                else:
                    s=signal(bars[-96:],now)
                    if abs(o/s["close"]-1)>=.01:
                        s.update(regime="shock",side=0)
                    s=regime_entry(s)
                    s["entry_funding"]=fees[j-1][1]
                    order=plan(s,o,1000,1000,3)
                debit=sum(x[1] for x in fees[j:bisect_right(times,now+BAR)])*sub[-1][4]
                dest.write(json.dumps([now,[b[:5] for b in sub],order,s["regime"]=="shock",debit],allow_nan=False)+"\n")
            bars.append([now,o,max(x[2] for x in sub),min(x[3] for x in sub),sub[-1][4],sum(x[5] for x in sub)])
            sub=[]
    if sub or now+BAR!=(until or int(datetime(2026,9,1,tzinfo=timezone.utc).timestamp()*1000)):
        raise ValueError("incomplete archive")
    print(coin,len(bars),skipped,flush=True)


if __name__=="__main__":
    for coin in SYMBOLS:
        generate(coin)
