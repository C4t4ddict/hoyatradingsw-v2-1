"""Independent T10 exit experiments. Percentages refer to margin."""
from statistics import mean

from profit_trail import net_roi

POLICIES = ("fixed", "atr", "swing", "time", "break", "steps")


def configure(p, history, policy):
    if policy not in POLICIES:
        raise ValueError("unknown exit policy")
    p["policy"] = policy
    if policy not in ("atr", "swing") or len(history)<16:
        return
    highs = [max(b[2] for b in row[1]) for row in history[-16:]]
    lows = [min(b[3] for b in row[1]) for row in history[-16:]]
    closes = [row[1][-1][4] for row in history[-16:]]
    entry, side = p["entry"], p["side"]
    if policy=="atr":
        width = 2*mean(max(h,c)-min(l,c) for h,l,c in
                       zip(highs[-14:],lows[-14:],closes[-15:-1]))
    else:
        width = entry-min(lows) if side==1 else max(highs)-entry
    loss = -net_roi(entry,side,3,entry-side*max(0.,width))
    p["loss"] = min(6.,max(2.,loss))
    p["margin"] = min(p["margin"],.25*p["before"]/p["loss"])


def early_exit(p, history, time):
    if not history or "floor_roi" in p:
        return None
    close = history[-1][1][-1][4]
    if p["policy"]=="time" and time-p["start"]>=86400000:
        if net_roi(p["entry"],p["side"],3,close,p["fund"])<=0:
            return "timeout"
    if p["policy"]=="break" and p["regime"]!="range" and len(history)>=16:
        if p["side"]*(close-mean(x[1][-1][4] for x in history[-16:]))<0:
            return "break"
    return None


def protect(p, good):
    if p.get("policy")!="steps" or "floor_roi" in p:
        return
    roi = net_roi(p["entry"],p["side"],3,good,p["fund"])
    for level,floor in ((3,-2),(5,-1),(7,1)):
        if roi>=level:
            p["guard"] = max(p.get("guard",-p["loss"]),floor)
