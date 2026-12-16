from statistics import mean, pstdev

from momentum_allocation import Momentum


def components(p):
    center = mean(p[-26:-2])
    spread = pstdev(p[-26:-2])
    rebound = p[-2] < center - 2*spread and p[-2] < p[-1] < center
    breakout = p[-1] > max(p[-121:-1])
    return bool(rebound), bool(breakout)


class Blend(Momentum):
    version = "blend-v1"

    def strength(self, prices, signal):
        trend = super().strength(prices, signal)
        rebound, breakout = components(prices.tolist())
        signal.update(rebound=rebound, breakout=breakout)
        return .6*trend + .15*rebound + .25*breakout
