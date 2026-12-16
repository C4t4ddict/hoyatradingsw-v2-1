"""Synthetic adverse mark and exit shocks. Not a Binance liquidation formula."""
import json
from pathlib import Path


def scenario(side, leverage, gap, delay, maintenance=.005, equity=1000., notional=500.):
    if side not in (1,-1) or leverage not in (3,4,5) or not 0 <= gap+delay < 1 or min(gap,delay)<0:
        raise ValueError("invalid shock")
    adverse = gap+delay
    mark = notional*(1-side*adverse)
    loss = notional*adverse + .001*(notional+mark)
    remaining = notional/leverage - loss - maintenance*mark
    return dict(side=side, leverage=leverage, gap=gap, delay_move=delay,
                loss_without_liquidation_pct=100*loss/equity,
                margin_buffer=remaining, breach=remaining<=0)


if __name__ == "__main__":
    cases = [scenario(side, lev, gap, delay) for side in (1,-1) for lev in (3,4,5)
             for gap in (.003,.01,.05,.10,.15,.20,.25,.35) for delay in (0,.02)]
    Path("research/output/shocks.json").write_text(json.dumps(cases, indent=2))
    for lev in (3,4,5):
        print(lev, sum(x["breach"] for x in cases if x["leverage"]==lev))
