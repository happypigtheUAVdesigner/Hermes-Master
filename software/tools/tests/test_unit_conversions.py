import unittest

from unit_conversions import knots_to_mps, mps_to_knots, feet_to_meters, meters_to_feet


class TestUnitConversions(unittest.TestCase):
    def test_knots_to_mps(self):
        self.assertAlmostEqual(knots_to_mps(100), 51.4444, places=3)

    def test_feet_to_meters(self):
        self.assertAlmostEqual(feet_to_meters(1000), 304.8, places=3)


if __name__ == "__main__":
    unittest.main()
