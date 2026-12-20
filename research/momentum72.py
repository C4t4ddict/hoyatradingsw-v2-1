"""UTC-indexed 15m bars. Features at t use only closes before t."""
import numpy as np
import pandas as pd


def breakout(bars):
    if not bars.index.is_unique or not (np.diff(bars.index)==900000).all():
        raise ValueError("non-contiguous signal grid")
    prev = bars.shift()
    close = prev.close
    high = prev.high.shift().rolling(20).max()
    low = prev.low.shift().rolling(20).min()
    relative = prev.quote/prev.quote.shift().rolling(20).mean()
    width = pd.concat([prev.high-prev.low,(prev.high-close.shift()).abs(),
                       (prev.low-close.shift()).abs()],axis=1).max(axis=1)
    atr = width.rolling(14).mean()/close
    shock = (width/close>=.015) | (atr>=.009)
    valid = (prev.quote.rolling(21).min()>0) & ~shock & (relative>=1.5)
    side = (close>high).astype(int)-(close<low).astype(int)
    return pd.DataFrame(dict(side=side.where(valid,0),score=relative,
                             atr=atr,shock=shock),index=bars.index)
