"""Confirm the signal on completed UTC hours before testing 5m fills."""
import numpy as np


def direction(bars):
    closing = bars.close.loc[(bars.index+900000)%3600000==0].copy()
    closing.index = closing.index+900000
    valid = (bars.quote>0).rolling(4).sum()
    closing = closing.where(valid.reindex(closing.index-900000).to_numpy()==4)
    drift = closing.rolling(4).mean()-closing.rolling(16).mean()
    return np.sign(drift).reindex(bars.index,method="ffill").fillna(0).astype(int)


def fill(sub,side,price,depth=0.):
    if side not in (-1,1) or not 0<=depth<10000 or not price>0:
        raise ValueError("invalid order")
    for time,_,h,low,_ in sub:
        if side*(price-(low if side==1 else h))>price*depth/10000:
            return time
    return None
