import numpy as np

from paper_engine import VolTargetMomentumStrategy, YEAR_BARS_4H, FOUR_HOURS_MS


def parity(cov):
    """Coordinate descent for equal risk contributions with a small ridge."""
    matrix = cov + np.eye(len(cov))*1e-9
    x = 1 / np.sqrt(np.diag(matrix))
    for _ in range(50):
        previous = x.copy()
        for i, a in enumerate(np.diag(matrix)):
            b = matrix[i] @ x - a*x[i]
            x[i] = (np.sqrt(b*b+4*a)-b)/(2*a)
        if np.allclose(x, previous):
            break
    return x/x.sum()


class Momentum(VolTargetMomentumStrategy):
    version = "multi-momentum-v1"

    def strength(self, prices, signal):
        scores = [prices[-1]/prices[-1-day*6]-1 for day in (7, 30, 90, 180)]
        signal["horizons"] = list(map(float, scores))
        return sum(v > 0 for v in scores)/4 if prices[-1] > signal["ema"] else 0.

    def evaluate(self, histories, as_of_ms):
        result = super().evaluate(histories, as_of_ms)
        result.strategy_version = self.version
        keys = list(self.base_weights)
        if not result.data_quality["ok"]:
            return result
        prices = np.array([[r[4] for r in histories[k][-1200:]] for k in keys])
        if (not np.isfinite(prices).all() or prices.min() <= 0 or
                any(histories[k][-1][0] != result.as_of_ms for k in keys)
                or result.as_of_ms + FOUR_HOURS_MS > as_of_ms):
            raise ValueError("invalid or unconfirmed history")
        cov = np.cov(np.diff(np.log(prices[:, -181:])), ddof=0) * YEAR_BARS_4H
        weights = parity(cov) * [self.strength(p, result.signals[k]) for p, k in zip(prices, keys)]
        risk = np.sqrt(max(0., weights @ cov @ weights))
        weights *= min(1., self.target_volatility/max(risk, 1e-9))*self.exposure_multiplier
        result.target_weights = dict(zip(keys, map(float, weights)))
        result.cash_weight = max(0., 1-sum(weights))
        for key, weight in result.target_weights.items():
            result.signals[key].update(active=weight > 0, target_weight=weight)
        return result
