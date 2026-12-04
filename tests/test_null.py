"""Tests for the Null Consensus engine."""

import unittest

from subnetforge.null import null_epoch
from subnetforge.yuma import Hyperparams


class TestNullEpoch(unittest.TestCase):
    def test_top_stake_validator_decides_alone(self):
        weights = [[0.7, 0.3], [0.1, 0.9], [0.5, 0.5]]
        stakes = [0.6, 0.3, 0.1]
        r = null_epoch(weights, stakes, Hyperparams())
        # Top row [0.7, 0.3] -> u16 [65535, 28086] (0.3/0.7*65535 =
        # 28086.43 -> 28086) -> [65535/93621, 28086/93621].
        self.assertAlmostEqual(r.incentive[0], 65535 / 93621, places=9)
        self.assertAlmostEqual(r.incentive[1], 28086 / 93621, places=9)
        self.assertEqual(r.dividends, [1.0, 0.0, 0.0])

    def test_top_stake_float_path(self):
        # Same case with quantisation off: the top row is used exactly.
        weights = [[0.7, 0.3], [0.1, 0.9], [0.5, 0.5]]
        stakes = [0.6, 0.3, 0.1]
        r = null_epoch(weights, stakes, Hyperparams(quantize_weights=False))
        self.assertEqual([round(v, 9) for v in r.incentive], [0.7, 0.3])

    def test_no_bonds_no_clipping(self):
        weights = [[0.7, 0.3], [0.1, 0.9]]
        stakes = [0.8, 0.2]
        r = null_epoch(weights, stakes, Hyperparams())
        self.assertEqual(r.bonds, [[0.0, 0.0], [0.0, 0.0]])
        # The minority validator's dissent is simply ignored.
        self.assertAlmostEqual(r.incentive[0], 65535 / 93621)


if __name__ == "__main__":
    unittest.main()
