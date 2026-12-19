"""Independent mean reversion on prior closed prices. No volume proxy."""
from math import sqrt

from profit_trail import net_roi


def reversal(closes, opening):
    if len(closes)<96 or abs(opening/closes[-1]-1)>.002:
        return None
    if abs(6*sum(closes[-16:])/sum(closes[-96:])-1)>=.006:
        return None
    values = closes[-26:-2]
    mid = sum(values)/24
    width = 1.8*sqrt(sum((x-mid)**2 for x in values)/24)
    prev,close = closes[-2:]
    side = 1 if prev<mid-width and prev<close<mid else -1 if prev>mid+width and prev>close>mid else 0
    if not side or not width:
        return None
    entry = opening*(1-side*.0002)
    target = net_roi(entry,side,3,mid)
    if target<2:
        return None
    return dict(entry=entry,side=side,regime="range",range_target=min(5.,target))


def separate(bars, *, only=False):
    closes, output = [], []
    for t,sub,order,shock,debit in bars:
        if shock:
            order = None
        elif not order or order["regime"]=="range":
            order = reversal(closes,sub[0][1])
        elif only:
            order = None
        output.append([t,sub,order,shock,debit])
        closes.append(sub[-1][4])
    return output


def set_target(p,order):
    if "range_target" in order:
        p["loss"] = 2.
        p["fixed"] = order["range_target"]
