import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from research.carry_paper_rotation import checkpoint, restore
from research.carry_rotation import Rotation, DAY, STEP
from tests.test_carry_scan import good


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.b = Rotation()
        self.rows = {c: good() for c in "ABCD"}
        self.b.step(0, self.rows)
        self.rows["X"] = good(v30=.04, v14=.025, v7=.012)

    def age(self):
        for p in self.b.positions.values():
            p.start = -3*DAY
        for i in (1, 2):
            self.b.step(i*STEP, self.rows)
        self.assertFalse(self.b.log)

    def test_minimum_hold_and_cost(self):
        for i in range(1, 5):
            self.b.step(i*STEP, self.rows)
        self.assertFalse(self.b.log)
        self.rows["X"] = good(v30=.011)
        for p in self.b.positions.values():
            p.start = -3*DAY
        for i in range(5, 9):
            self.b.step(i*STEP, self.rows)
        self.assertFalse(self.b.log)

    def test_restart_and_switch(self):
        self.age()
        self.b.step(3*STEP, self.rows)
        self.assertEqual(self.b.log[0]["reason"], "rotate")
        self.assertEqual(len(self.b.positions), 3)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"state.json"
            checkpoint(path, self.b)
            b = restore(path)
            b.step(4*STEP, self.rows)
            self.assertEqual(b.switches[-1]["status"], "filled")
            self.assertEqual(set(b.positions), set("BCDX"))
            self.assertGreater(b.next_switch, 4*STEP)
            self.assertIn("A", b.pause)

    def test_cancel(self):
        self.age()
        self.b.step(3*STEP, self.rows)
        self.rows["X"] = good(latest=-.01)
        self.b.step(4*STEP, self.rows)
        self.assertEqual(self.b.switches[-1]["status"], "cancelled")
        self.assertEqual(len(self.b.positions), 3)

    def test_stop_beats_switch(self):
        self.age()
        self.rows["A"] = good(f=103., high=103.)
        self.b.step(3*STEP, self.rows)
        self.assertEqual(self.b.log[0]["reason"], "stop")
        self.assertFalse(self.b.switches)
