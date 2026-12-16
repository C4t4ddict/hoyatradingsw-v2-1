import unittest
from backend.app.routes.range_status import range_status


class Status(unittest.TestCase):
    def test_public_snapshot(self):
        data = range_status()
        self.assertEqual(len(data["history"]),3)
        self.assertEqual(data["history"][0]["stress"],"4 / 32")
        self.assertNotIn("live",data)
