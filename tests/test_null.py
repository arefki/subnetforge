"""Tests for the Null Consensus engine."""

import unittest

from subnetforge.null import null_epoch
from subnetforge.yuma import Hyperparams


class TestNullEpoch(unittest.TestCase):
    def test_top_stake_validator_decides_alone(self):
        weights = [[0.7, 0.3], [0.1, 0.9], [0.5, 0.5]]
        stakes = [0.6, 0.3, 0.1]
        r = null_epoch(weights, stakes, Hyperparams())
        self.assertEqual([round(v, 9) for v in r.incentive], [0.7, 0.3])
        self.assertEqual(r.dividends, [1.0, 0.0, 0.0])

    def test_no_bonds_no_clipping(self):
        weights = [[0.7, 0.3], [0.1, 0.9]]
        stakes = [0.8, 0.2]
        r = null_epoch(weights, stakes, Hyperparams())
        self.assertEqual(r.bonds, [[0.0, 0.0], [0.0, 0.0]])
        # The minority validator's dissent is simply ignored.
        self.assertAlmostEqual(r.incentive[0], 0.7)


if __name__ == "__main__":
    unittest.main()
