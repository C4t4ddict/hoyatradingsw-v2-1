"""Replay legacy control accounts with their original quarter boundaries."""
from research.t10_study import PathGate, simulate
from research.multi_compound import portfolio
from research.exit_study import recent,load


def controls():
    history = load()
    history.append(recent())
    previous = {}
    for i,data in enumerate(history):
        gates = {}
        for k,v in data.items():
            shadow = simulate(k,v)["trades"]
            gates[k] = PathGate(previous.get(k,[])+shadow)
            previous[k] = shadow
        if not i:
            continue
        for key in ("T10","EdgeOnly","TrendSwing"):
            curve,trades,_,_ = portfolio(data,gates=gates if key=="EdgeOnly" else None,
                                         swing=key=="TrendSwing",trend=key=="TrendSwing")
            yield "3Y" if i<=12 else "91D", key, next(iter(data.values()))[0][0], curve,trades
