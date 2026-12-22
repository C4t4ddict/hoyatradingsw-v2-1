import unittest
from unittest.mock import patch

import pandas as pd

from research.carry_persistence import persistence, metrics
from tests.test_carry_rank import bar


def sample(**change):
    return bar(**dict(dict(v1=.0003, latest=.0001, accel=0., flow=1., positive=1.), **change))


class PersistenceTest(unittest.TestCase):
    def test_filters(self):
        for r in (sample(latest=0), sample(positive=.3), sample(flow=float("nan"))):
            self.assertEqual(persistence(r, (0., 1.)), 0.)
        self.assertEqual(persistence(sample(), None), 0.)

    def test_discount(self):
        clean = persistence(sample(), (0., 1.))
        self.assertGreater(clean, persistence(sample(), (-.05, 1.)))
        self.assertGreater(clean, persistence(sample(accel=-.0002), (0., 1.)))
        self.assertLessEqual(persistence(sample(v1=.5), (0., 1.)), .0125)

    def test_ignore_future(self):
        df = pd.DataFrame(dict(create_time=pd.date_range("2024-01-01", periods=6, freq="10min"),
                               sum_open_interest=[1, 1, 1, 1, 1, 100], count_long_short_ratio=[1]*6))
        with patch("research.carry_persistence.path") as path, patch("pandas.read_csv", return_value=df):
            path.return_value = (path, "")
            self.assertEqual(metrics("fixture", int(df.create_time.iloc[-1].timestamp()*1000)), (0., 1.))
