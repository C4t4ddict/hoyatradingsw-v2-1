"""Follow closed public candles with the exact paper replay state machine. Never sends orders."""
import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

from research.carry_monitor import collect, server_bar, universe
from research.carry_rank import Position, STEP
from research.carry_rotation import Rotation
from research.regime_journal import stamp

DEFAULT = Path("data/rotation-paper.json")
FIELDS = ("last", "cash", "peak", "halted", "pause", "cooldown", "log", "switches",
          "next_switch", "streak", "checks", "opportunities")


def restore(path):
    b = Rotation()
    if not path.exists():
        return b
    data = json.loads(path.read_text())
    if data["version"] != 1:
        raise ValueError("unknown paper state version")
    for key in FIELDS:
        setattr(b, key, data[key])
    b.positions = {c: Position(**p) for c, p in data["positions"].items()}
    b.nav = [data["nav"]]
    b.probe = set(data["probe"])
    b.candidate = tuple(data["candidate"]) if data["candidate"] else None
    b.pending = b.switches[-1] if data["pending"] else None
    return b


def checkpoint(path, b):
    data = {k: getattr(b, k) for k in FIELDS}
    data.update(version=1, positions={c: asdict(p) for c, p in b.positions.items()},
                nav=b.nav[-1], probe=sorted(b.probe), candidate=b.candidate,
                pending=bool(b.pending))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, allow_nan=False))
    tmp.replace(path)


def advance(b, path):
    now = server_bar()
    target = now-STEP
    t = target if b.last is None else b.last+STEP
    if t > target:
        return None
    # During a gap only manage positions already owned. Never backdate new
    # signals using today's universe. Each missed interval is processed in order.
    catching_up = t < target
    coins = [] if catching_up else universe()
    if coins or b.positions:
        rows, rejected = collect(t, coins, b.positions, asof=now)
    else:
        rows, rejected = {}, []
    if not catching_up and not coins:
        raise RuntimeError("no market data")
    b.step(t, rows)
    checkpoint(path, b)
    return dict(bar=stamp(t), catchup=catching_up, evaluated=len(rows), skipped=rejected,
                held=sorted(b.positions), halted=b.halted, nav=b.nav[-1], trades=len(b.log),
                switches=len(b.switches))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--state", type=Path, default=DEFAULT)
    args = parser.parse_args()
    b = restore(args.state)
    while True:
        result = advance(b, args.state)
        if result:
            print(json.dumps(result), flush=True)
            if result["catchup"]:
                continue
        if not args.watch or b.halted:
            break
        time.sleep(15)


if __name__ == "__main__":
    main()
