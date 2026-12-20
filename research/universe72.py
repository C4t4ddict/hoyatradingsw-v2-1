"""Point-in-time selection. Reconstitute only from completed UTC days."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from research.futures_universe import ROOT, DAY
from research.fetch20 import fetch
from research.split_export import save

MONTHS = [f"{i//12}-{i%12+1:02}" for i in range(2023*12+8,2026*12+12)]
EXCLUDE = {"FOOTBALLUSDT","BLUEBIRDUSDT","DEFIUSDT","BTCDOMUSDT"}


def epoch(month):
    return int(datetime.fromisoformat(month+"-01").replace(tzinfo=timezone.utc).timestamp()*1000)


def choose(data,t,limit=20):
    liquid = {}
    for name,history in data.items():
        volumes = [history.get(t-i*DAY,(0,0))[0] for i in range(1,31)]
        if min(volumes)>0 and sum(volumes)>=30*10_000_000:
            liquid[name] = sum(volumes)/30
    return sorted(liquid,key=lambda k:(-liquid[k],k))[:limit]


def rotate(data,names,t,limit=8):
    scores = {}
    for k in names:
        days = [data[k].get(t-i*DAY,(0,0)) for i in range(1,4)]
        if min(x[0] for x in days)>0:
            scores[k] = sum(x[1] for x in days)/3
    return sorted(scores,key=lambda k:(-scores[k],k))[:limit]


def history():
    out = {}
    for s in json.loads((ROOT/"symbols.json").read_text()):
        if s not in EXCLUDE:
            out[s[:-4]] = {t:(v,h) for t,v,h in json.loads((ROOT/f"{s}.json").read_text())}
    return out


def manifest(data):
    selected = {m:choose(data,epoch(m)) for m in MONTHS}
    count = Counter(k for group in selected.values() for k in group)
    save(ROOT/"coverage.csv",[dict(coin=k,days=len(v),months=count[k]) for k,v in data.items()])
    (ROOT/"monthly.json").write_text(json.dumps(selected))
    return selected


def download(selected):
    jobs = set()
    for month,coins in selected.items():
        prior = datetime.fromtimestamp((epoch(month)-DAY)/1000,timezone.utc).strftime("%Y-%m")
        for k in coins:
            jobs.add((k,prior,"bars"))
            jobs.add((k,prior,"fees"))
            if month=="2026-12":
                jobs.update((k,f"2026-12-{j:02}","bars") for j in range(1,17))
                jobs.add((k,"dec","fees"))
            else:
                jobs.update((k,month,x) for x in ("bars","fees"))
    with ThreadPoolExecutor(6) as pool:
        tasks = {pool.submit(fetch,key):key for key in sorted(jobs)}
        for task,key in tasks.items():
            if task.exception():
                print(key,task.exception(),flush=True)


if __name__=="__main__":
    download(manifest(history()))
