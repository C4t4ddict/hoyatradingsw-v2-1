import json
import sqlite3
from pathlib import Path

from fastapi import APIRouter

router = APIRouter()
ROOT = Path(__file__).resolve().parents[3]


def snapshot(root):
    payload = dict(status=None, trades=[], accounts=[])
    path = root / "data/range/paper.db"
    if path.exists():
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            row = db.execute("SELECT ts,payload FROM events ORDER BY rowid DESC LIMIT 1").fetchone()
            if row:
                state = json.loads(row[1])
                payload["status"] = dict(ts=row[0], **{k:state.get(k) for k in (
                    "cash","regime","mark","peak","opening","losses","position","sentiment","sentiment_enabled")})
            for ts, body in db.execute("SELECT ts,payload FROM events WHERE action='exit' ORDER BY rowid DESC LIMIT 10"):
                payload["trades"].append(dict(ts=ts, **json.loads(body)["trade"]))
    path = root / "data/comparison.db"
    if path.exists():
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            for name,ts,nav in db.execute("SELECT name,ts,nav FROM samples WHERE ts=(SELECT max(ts) FROM samples)"):
                payload["accounts"].append(dict(name=name, ts=ts, nav=nav))
    output = root / "research/output"
    payload["history"] = json.loads((output/"range_comparison.json").read_text())["results"]
    cases = json.loads((output/"shocks.json").read_text())
    for item in payload["history"]:
        group = [case for case in cases if case["leverage"]==item["leverage"]]
        item["stress"] = f'{sum(case["breach"] for case in group)} / {len(group)}'
    return payload


@router.get("/api/range")
def range_status():
    return snapshot(ROOT)
