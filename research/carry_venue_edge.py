"""Same-asset cross-venue replay. Both accounts must fund their own margin."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit, verify
from research.carry_pairs import HOUR, Pairs, save
from research.carry_replay import OUT
from research.carry_venues import COINS, PERIODS, changes
from research.regime_journal import stamp

DEST = OUT/"p57"
MODES = ("Raw", "Spread", "Combined", "Delayed")


def offer(c, row, mode, bp):
    # Relative to the higher entry notional. Both venues pay a round trip.
    if not np.isfinite(row.spread) or row.spread == 0:
        return
    side = np.sign(row.spread)
    value = abs(row.spread)/max(1., 1+row.spread)
    if mode == "Combined":
        value += side*row.gap7
    if value > (.001 if mode == "Raw" else bp/5000):
        bn, by = "BN-"+c, "BY-"+c
        return (value, by, bn) if side > 0 else (value, bn, by)


class Dual(Pairs):
    def __init__(self, mode, bp):
        super().__init__(mode, bp, HOUR)
        self.wallet = dict(BN=self.cash/2, BY=self.cash/2)
        self.free_min = self.cash/2

    def enter(self, rows, offers, t):
        super().enter(rows, offers, t)
        free = self.wallet.copy()
        for p in self.positions:
            for key, price, funding in ((p.long, p.price_l, p.fund_l), (p.short, p.price_s, p.fund_s)):
                free[key[:2]] -= price*p.qty_l*(1+self.bp/20000)-min(funding, 0.)
        self.free_min = min(self.free_min, *free.values())
        if self.free_min < 0:
            raise ArithmeticError("insufficient collateral")

    def step(self, rows, offers, t, leaving=()):
        start = len(self.log)
        super().step(rows, offers, t, leaving)
        for r in self.log[start:]:
            for leg, direction in (("long", 1), ("short", -1)):
                a, b = r[leg+"_entry"], r[leg+"_exit"]
                self.wallet[r[leg][:2]] += (direction*(b-a)-(a+b)*self.bp/20000)*r["qty_l"]+r["fund_"+leg[0]]
            r.update(self.wallet)
            if abs(sum(self.wallet.values())-r["cash"]) > 1e-7 or min(self.wallet.values()) <= 0:
                raise ArithmeticError("venue balance")

    def exit_signal(self, p, rows, t, net):
        side = 1 if p.short.startswith("BN-") else -1
        if side*rows["BN-"+p.long[3:]].spread <= .0002:
            return "converged"
        return "timeout" if t+HOUR-p.start >= 168*HOUR else ""


def envelope(a, b):
    """Optimistically bound hourly NAV increases, including release of exit fee reserves."""
    delta = a.close-b.close
    scale = np.maximum(a.close, b.close)
    opening = np.maximum(a.open, b.open)
    new = .02*(delta-(a.open-b.open)).abs()/opening
    funding = (a.open*a.rate-b.open*b.rate).abs()
    release = .0015*((a.close+b.close).shift()-(a.close+b.close)).clip(lower=0)
    held = .02475*(delta.diff().abs()+funding+release)/scale.shift()
    return np.maximum(new, held.fillna(0.))


def reconcile(g, s, discount):
    if not s.trades:
        if not g.empty or any([s.ret, s.cost, s.dd, s.stops]):
            raise ValueError("non-flat empty book")
        return
    verify(g, s, discount, matched_units=True)
    np.testing.assert_allclose(g.BN+g.BY, g.cash)
    if not (g.long.str[3:].eq(g.short.str[3:]) & g.long.str[:2].ne(g.short.str[:2])).all():
        raise ValueError("unmatched instrument")


def replay(out):
    frames = {}
    for c in COINS:
        a, b = changes(c)
        frames["BN-"+c], frames["BY-"+c] = a, b
    results, caps, balances = [], [], []
    for period, start, end in PERIODS:
        data = {k: x.loc[start:end-1] for k, x in frames.items()}
        idx = np.arange(start, end, HOUR)
        for f in data.values():
            if not np.array_equal(f.index, idx) or (f[["open", "close", "low", "high"]] <= 0).any().any():
                raise ValueError("coverage")
        limit = sum(envelope(data["BN-"+c], data["BY-"+c]) for c in COINS)
        cap = np.expm1(np.log1p(limit).rolling(72).sum().iloc[71::24])*100
        caps.extend(dict(period=period, end=stamp(t+HOUR), upper_pct=v) for t, v in cap.items())
        seq = {k: iter(f.itertuples(index=False)) for k, f in data.items()}
        books = [Dual(m, bp) for bp in (20, 30) for m in MODES]
        previous = []
        for t in idx:
            rows = {k: next(it) for k, it in seq.items()}
            for book in books:
                if book.phase == "Delayed":
                    orders = [o for c, r in previous if (o := offer(c, r, "Spread", book.bp))]
                else:
                    orders = [o for c in COINS if (o := offer(c, rows["BN-"+c], book.phase, book.bp))]
                book.step(rows, orders, int(t), rows if t+HOUR == end else ())
            previous = [(c, rows["BN-"+c]) for c in COINS]
        for book in books:
            results.append((period, start, book))
            balances.append(dict(period=period, phase=book.phase, bp=book.bp,
                                 min_free=book.free_min, **book.wallet))
    save(results, DEST)
    audit(out, DEST, MODES, verifier=reconcile)
    bound = pd.DataFrame(caps)
    actual = pd.read_csv(out/"windows.csv")
    check = actual[actual.phase != "38"].merge(bound, on=["period", "end"], how="left", validate="m:1")
    if len(check) != 2*len(MODES)*(1094+89) or not (check.net_pct <= check.upper_pct+1e-8).all():
        raise ValueError("envelope")
    bound.to_csv(out/"bound.csv", index=False)
    pd.DataFrame(balances).to_csv(out/"balances.csv", index=False)
    print(bound.groupby("period").upper_pct.agg(["min", "median", "max", "size"]))


if __name__ == "__main__":
    replay(Path("../Phase57"))
