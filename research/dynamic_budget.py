"""Adjust next-bar exposure using only closed intervals."""
def adjust(state, t, nav, trades):
    old = state.get("factor", 1.)
    high = state["high"] = max(nav, state.get("high", 3000.))
    ceiling = (0. if nav <= .95*high else .25 if nav <= .97*high
               else .5 if nav <= .98*high else 1.)
    factor = min(old, ceiling)
    if factor < old:
        state["wins"] = 0
    for trade in trades:
        win = trade["pnl"] > 1e-9
        state["wins"] = state.get("wins", 0)+1 if win else 0
        state["streak"] = 0 if win else state.get("streak", 0)+1
        if state["streak"] >= 2:
            factor = min(.7, factor)
        if state["wins"] >= 2 and factor:
            factor = min(ceiling, factor+.25)
            state["wins"] = 0
    if old != factor:
        state.setdefault("changes", []).append(dict(time=t, nav=nav, factor=factor))
    state["factor"] = factor
