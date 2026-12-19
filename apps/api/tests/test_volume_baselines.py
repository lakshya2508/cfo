"""Check the two volume baselines with small synthetic series."""

import unittest

from app.analytics.indicators import relative_volume, volume_analysis


class VolumeBaselineTests(unittest.TestCase):
    def test_current_observation_is_excluded(self):
        volumes = [100] * 20 + [300]
        self.assertEqual(relative_volume(volumes), [None] * 20 + [3.0])

    def test_inclusive_window_has_a_different_denominator(self):
        means, ratios = volume_analysis([100] * 20 + [300])
        self.assertEqual(means[-1], 110)
        self.assertAlmostEqual(ratios[-1], 300 / 110)

    def test_window_moves_forward(self):
        self.assertEqual(relative_volume([2, 4, 6, 10], 2), [None, None, 2, 2])

    def test_zero_baseline_is_undefined(self):
        self.assertIsNone(relative_volume([0] * 20 + [300])[-1])

    def test_invalid_values_are_rejected(self):
        for value in (-1, float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                relative_volume([100, value], 1)

    def test_period_must_be_positive(self):
        with self.assertRaises(ValueError):
            relative_volume([1], 0)


if __name__ == "__main__":
    unittest.main()
