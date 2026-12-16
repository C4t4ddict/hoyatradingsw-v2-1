"""Run from repo root with python -m research.spot_replay."""
import bisect
import hashlib
import json
import math
import subprocess
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from paper_engine import RiskPolicy, DEFAULT_BASE_WEIGHTS, EventDrivenPaperEngine, VolTargetMomentumStrategy
from paper_live import paper_regime
from research.spot_source import BAR, CACHE, START
from strategy_validation import performance_metrics, purged_walk_forward_report, purged_walk_forward_splits

SYMBOLS = list(DEFAULT_BASE_WEIGHTS)
YEAR = 365 * 6


def validate(data):
    end = data["end"]
    if end % BAR or end <= START + 1200 * BAR:
        raise ValueError("invalid time range")
    for key in SYMBOLS:
        rows = data[key]
        if len(rows) != (end - START) // BAR:
            raise ValueError(key)
        for i, (ts, o, h, low, c, v) in enumerate(rows):
            if (ts != START + i * BAR or not all(map(math.isfinite, (o, h, low, c, v)))
                    or not 0 < low <= min(o, c) <= max(o, c) <= h or v < 0):
                raise ValueError((key, ts))
    last = START - 1
    for ts, rate in data["funding"]:
        if not last < ts < end or not math.isfinite(rate):
            raise ValueError("funding")
        last = ts


class MemoryLedger:
    def __init__(self):
        self.ids = set()

    def append_event(self, *, event_id, **kwargs):
        if event_id in self.ids:
            return False
        self.ids.add(event_id)
        return True


class CachedDecision:
    def evaluate(self, histories, now_ms):
        return self.decision


def dynamic_weights(histories, signals, multiplier):
    # Inverse volatility allocation, then cap risk using the full covariance.
    prices = np.array([[r[4] for r in histories[k][-181:]] for k in SYMBOLS])
    covariance = np.cov(np.diff(np.log(prices)), ddof=0) * YEAR
    inv = 1 / np.sqrt(np.maximum(np.diag(covariance), 1e-12))
    weights = inv / inv.sum() * [signals[k]["active"] for k in SYMBOLS]
    risk = math.sqrt(max(0, weights @ covariance @ weights))
    return dict(zip(SYMBOLS, weights * multiplier * min(1, .2 / max(risk, 1e-9))))


def ewma_targets(history, signals, factor):
    """Exponentially weighted variance over 30 days, seven-day half-life."""
    prices = np.array([[r[4] for r in history[k][-181:]] for k in SYMBOLS])
    returns = np.diff(np.log(prices))
    weights = np.exp2(-np.arange(179, -1, -1) / 42)
    centered = returns - np.average(returns, axis=1, weights=weights)[:, None]
    vol = np.sqrt(np.average(centered**2, axis=1, weights=weights) * YEAR)
    return {k: DEFAULT_BASE_WEIGHTS[k] * factor * min(1., .2/max(float(v), 1e-9))
            if signals[k]["active"] else 0. for k, v in zip(SYMBOLS, vol)}


def replay(data, first=1199, *, recovery_study=False):
    validate(data)
    variants = ("paper", "band", "single_vol", "dynamic")
    if recovery_study:
        variants = ("paper", "recovery", "band3", "band5", "ewma", "ewma3", "ewma5")
    engines = {(name, cost): EventDrivenPaperEngine(
        session_id=name, initial_cash=1000, ledger=MemoryLedger(), strategy=CachedDecision(),
        fee_pct=.0005 * cost, slippage_pct=.0005 * cost, strict_band=name not in ("paper", "recovery", "ewma"),
        rebalance_threshold=.03 if name in ("band3", "ewma3") else .05,
        risk_policy=RiskPolicy(recovery_enabled=recovery_study and name != "paper"),
    ) for name in variants for cost in (1, 2, 3)}
    strategy = VolTargetMomentumStrategy()
    funding = data["funding"]
    timestamps = [r[0] for r in funding]
    records = []
    for i in range(first, len(data[SYMBOLS[0]])):
        history = {k: data[k][max(0, i-1399):i+1] for k in SYMBOLS}
        opens = {k: rows[-1][1] for k, rows in history.items()}
        prices = {k: rows[-1][4] for k, rows in history.items()}
        ts = history[SYMBOLS[0]][-1][0]
        close = ts + BAR
        j = bisect.bisect_right(timestamps, close) - 1
        rate = funding[j][1] if j >= 0 and close - timestamps[j] <= 3 * BAR else None
        regime = paper_regime(history, rate)
        factor = regime["exposure_multiplier"]
        single = factor / .65 if "high_volatility" in regime["reasons"] else factor
        base = strategy.evaluate(history, close)
        targets = {k: w * factor for k, w in base.target_weights.items()}
        choices = dict(paper=targets, recovery=targets, band=targets,
                       single_vol={k: w * single for k, w in base.target_weights.items()},
                       dynamic=dynamic_weights(history, base.signals, single))
        if recovery_study:
            ewma = ewma_targets(history, base.signals, factor)
            choices.update(band3=targets, band5=targets, ewma=ewma, ewma3=ewma, ewma5=ewma)
        row = {"utc": datetime.fromtimestamp(close/1000, timezone.utc), "funding_missing": rate is None}
        if i == first:
            start = prices
        for cost in (1, 2, 3):
            row[f"hold_{cost}"] = 1000 * sum(DEFAULT_BASE_WEIGHTS[k] * prices[k] / start[k]
                                             for k in SYMBOLS) / (1 + .0005 * cost)**2
        for (name, cost), engine in engines.items():
            fills = engine.on_bar_open(timestamp_ms=ts, open_prices=opens)
            weights = choices[name]
            engine.strategy.decision = replace(base, target_weights=weights, cash_weight=1-sum(weights.values()))
            outcome = engine.on_bar_close(history, now_ms=close + 1000)
            key = f"{name}_{cost}"
            row[key] = engine.portfolio.equity(prices)
            if recovery_study:
                phase = engine.recovery.phase
                if name == "paper" and 1 - row[key]/engine.portfolio.equity_peak >= engine.risk_policy.block_new_buy_drawdown_pct:
                    phase = "waiting"
                row[key+"_phase"] = phase
            row[key+"_fills"] = len(fills)
            row[key+"_blocked"] = sum("drawdown_buy_block" in order["risk"]["reasons"]
                                     for order in outcome["orders"])
            row[key+"_cost"] = sum(f["fee"] + abs(f["price"] - opens[f["symbol"]]) * f["units"]
                                   for f in fills)
        records.append(row)
    return pd.DataFrame(records).set_index("utc")


def report(nav):
    returns = nav.pct_change(fill_method=None).fillna(0)
    returns.iloc[0] = nav.iloc[0] / 1000 - 1
    periods = {"full": returns, "train": returns.loc[:"2023"],
               "validation": returns.loc["2024":"2026-08-24"], "holdout": returns.loc["2026-08-25":]}
    return {k: performance_metrics(v, YEAR) for k, v in periods.items() if len(v)}


def main():
    raw = CACHE.read_bytes()
    data = json.loads(raw)
    frame = replay(data)
    boundary = int(datetime(2026, 8, 25, tzinfo=timezone.utc).timestamp() * 1000)
    fresh = replay(data, (boundary - START) // BAR - 1)
    out = Path("data/replay")
    out.mkdir(exist_ok=True)
    frame.to_csv(out / "nav.csv")
    fresh.to_csv(out / "fresh.csv")
    summary = dict(sha256=hashlib.sha256(raw).hexdigest(),
                   revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                   start=str(frame.index[0]), end=str(frame.index[-1]),
                   funding_missing=int(frame.funding_missing.sum()), scenarios={})
    for key in frame:
        if not key.endswith(("_1", "_2", "_3")):
            continue
        item = report(frame[key])
        item["fresh"] = report(fresh[key])["full"]
        if not key.startswith("hold"):
            fills = frame[key+"_fills"]
            item["last_fill_bar_end"] = str(fills[fills > 0].index.max())
            item["cost_through_2023"] = float(frame[key+"_cost"].loc[:"2023"].sum())
            item.update(fills=int(frame[key+"_fills"].sum()), blocked=int(frame[key+"_blocked"].sum()),
                        cost_usdt=float(frame[key+"_cost"].sum()))
            dev = frame[key].loc[:"2026-08-24"].pct_change().dropna()
            splits = purged_walk_forward_splits(len(dev), train_bars=YEAR, test_bars=540)
            purged_walk_forward_report(dev, splits, YEAR).to_csv(out / (key+".csv"), index=False)
        summary["scenarios"][key] = item
    (out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
