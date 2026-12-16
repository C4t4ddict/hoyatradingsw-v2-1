import unittest

from paper_engine import EventDrivenPaperEngine, RiskContext, RiskPolicy, evaluate_order_risk
from paper_recovery import Recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.policy = RiskPolicy(recovery_enabled=True)
        self.state = Recovery()

    def step(self, ts, nav=840, signal=True):
        self.state.advance(ts, 1, nav, 1000, signal, self.policy)

    def test_stages_and_reblock(self):
        for i in range(42):
            self.step(i)
        self.assertEqual(self.state.scale, 0)
        self.step(42)
        self.assertEqual(self.state.scale, .25)
        self.step(42, 790)
        self.assertEqual(self.state.scale, .25)
        for i in range(43, 85):
            self.step(i, 850)
        self.assertEqual(self.state.scale, .5)
        self.step(85, 830)
        self.assertEqual(self.state.scale, 0)
        self.step(86, 910)
        self.assertEqual(self.state.scale, 1)

    def test_gap_and_floor(self):
        for i in range(44):
            self.step(i)
        self.step(50)
        self.assertEqual(self.state.scale, 0)
        for i in range(51, 120):
            self.step(i, 800)
        self.assertEqual(self.state.scale, 0)

    def test_restore_and_guards(self):
        engine = EventDrivenPaperEngine(session_id="a", initial_cash=1000, ledger=None, risk_policy=self.policy)
        engine.recovery.advance(0, 1, 840, 1000, True, self.policy)
        snapshot = engine.snapshot()
        engine.restore(snapshot)
        self.assertEqual(engine.recovery.phase, "waiting")
        self.assertEqual(engine.portfolio.equity_peak, 1000)
        engine.restore({})
        self.assertEqual(engine.recovery.phase, "normal")
        ctx = RiskContext(1000, 840, 1000)
        def allowed(policy):
            return evaluate_order_risk("buy", 20, ctx, policy, recovery_phase="probe")["allowed"]
        self.assertFalse(allowed(RiskPolicy()))
        self.assertTrue(allowed(self.policy))
        ctx.daily_realized_pnl = -25
        self.assertFalse(allowed(self.policy))
        ctx.daily_realized_pnl = 0
        ctx.balance_consistent = False
        self.assertFalse(allowed(self.policy))
