"""Five-minute scan, passive short for one minute, then equal-unit spot hedge."""
from concurrent.futures import ThreadPoolExecutor
from math import isfinite

from research.carry_depth import download, files
from research.carry_limit import snapshot, fill
from research.carry_rank import HOUR
from research.carry_replay import OUT, run
from research.carry_rotation import Rotation
from research.regime_journal import stamp


def quote(vol):
    return min(.0008, max(.0002, vol*.01))


class Maker(Rotation):
    maker = .0002
    queue = .02
    reserve = .98
    fetch = False

    def __init__(self, phase=38, bp=20):
        super().__init__(phase, bp)
        self.orders = []

    def market(self, coin, t):
        if self.fetch:
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(download, files(coin, t)))
        data = snapshot(coin, t)
        if data["status"] == "missing":
            raise FileNotFoundError((coin, stamp(t), "archive missing"))
        return data

    def enter(self, t, rows):
        # Allocate all slots before inspecting any fill. A miss cannot give
        # another candidate the same bar's open.
        old = set(self.positions)
        pending = self.pending
        super().enter(t, rows)
        for c in sorted(set(self.positions)-old):
            p = self.positions[c]
            r = rows[c]
            offset = quote(r.vol)
            price = r.fo*(1+offset)
            cap = p.qty*max(r.fo, r.so)
            amount = cap*self.reserve
            qty = amount/max(price, r.so)
            data = self.market(c, t)
            status = fill(data, qty*price, self.queue, offset)
            if data["status"] == "ready" and (not isfinite(data["spot"]) or
                    abs(data["spot"]/r.so-1) > .00001 or abs(data["opening"]/r.fo-1) > .00001):
                raise ValueError((c, stamp(t), "misaligned open"))
            if amount < 10:
                status = "size"
            self.orders.append(dict(coin=c, start=stamp(t), offset=offset, limit=price,
                                    amount=qty*price, outcome=status, **data))
            if status != "filled":
                del self.positions[c]
                self.cooldown[c] = t+HOUR
                if pending:
                    pending["status"] = "cancelled"
                continue
            # Never resize using the future spot quote or discard an adverse fill.
            if qty*data["hedge"] > cap:
                raise ArithmeticError((c, stamp(t), "hedge gap exceeded reserved capital"))
            p.qty, p.spot, p.perp = qty, data["hedge"], price
            p.worst = min(0., (price-data["high"]-price*self.maker)*qty/p.before)

    def value(self, p, r, t):
        gross, cost, net, why = super().value(p, r, t)
        saving = (self.fee-self.maker)*p.qty*p.perp
        return gross, cost-saving, net+saving, why


def replay(cls, phase):
    import sys
    cls.fetch = "--fetch" in sys.argv
    run({phase: cls}, (20,), OUT/f"p{phase}")


if __name__ == "__main__":
    replay(Maker, 38)
