"""Golden tests for the Yuma epoch engine.

Every expected number below is hand-derived from the documented pipeline
(RESEARCH.md §1.1) — not copied from the implementation. If a test fails,
either the engine drifted from the spec or the spec reading is wrong;
both are findings, not test bugs.
"""

import unittest

from subnetforge.yuma import (
    EpochResult,
    Hyperparams,
    consensus_weight,
    dequantize_u16,
    epoch,
    quantize_u16,
)


class TestConsensusWeight(unittest.TestCase):
    def test_majority_supports_high_weight(self):
        # 70% of stake supports weight 0.9 -> consensus is 0.9.
        self.assertAlmostEqual(
            consensus_weight([0.9, 0.9, 0.0], [0.35, 0.35, 0.3], 0.5), 0.9
        )

    def test_minority_high_weight_is_ignored(self):
        # Only 30% supports 1.0; 70% supports 0.1 -> consensus is 0.1.
        self.assertAlmostEqual(
            consensus_weight([0.1, 0.1, 1.0], [0.35, 0.35, 0.3], 0.5), 0.1
        )


class TestSymmetricHonest(unittest.TestCase):
    def test_agreement_means_trust_one_and_proportional_incentive(self):
        weights = [[0.5, 0.3, 0.2]] * 3
        stakes = [1.0, 1.0, 1.0]
        r = epoch(weights, stakes, None, Hyperparams())
        self.assertEqual([round(v, 9) for v in r.incentive], [0.5, 0.3, 0.2])
        self.assertEqual([round(v, 9) for v in r.trust], [1.0, 1.0, 1.0])
        self.assertEqual(
            [round(v, 9) for v in r.consensus_weights], [0.5, 0.3, 0.2]
        )
        self.assertAlmostEqual(sum(r.incentive), 1.0)
        self.assertAlmostEqual(sum(r.dividends), 1.0)


class TestCabalClipping(unittest.TestCase):
    """Hand-derived case: 2 honest validators (35% stake each) weight the
    good miner A at 0.9 and the cabal's bad miner B at 0.1; the cabal
    validator (30% stake) weights A at 0.0 and B at 1.0.

    Quantized path (default, ``quantize_weights=True``): the honest row
    [0.9, 0.1] becomes u16 [65535, 7282] (0.1/0.9*65535 = 7281.67 -> 7282)
    and dequantizes to [65535/72817, 7282/72817]. Consensus: Wbar_A =
    65535/72817, Wbar_B = 7282/72817. Ranks: R_A = 0.7*65535/72817,
    R_B = 7282/72817, total 53156.5/72817; I_A = 45874.5/53156.5,
    I_B = 7282/53156.5. Trust: T_A = 1.0, T_B = 7282/26942.5.
    The float path (``quantize_weights=False``) keeps the original
    derivation (R_A = 0.63, R_B = 0.10, I_A = 0.63/0.73) — see
    test_float_path_matches_original_derivation.
    """

    def setUp(self):
        self.weights = [[0.9, 0.1], [0.9, 0.1], [0.0, 1.0]]
        self.stakes = [0.35, 0.35, 0.3]
        self.result = epoch(self.weights, self.stakes, None, Hyperparams())

    def test_consensus_weights(self):
        self.assertAlmostEqual(self.result.consensus_weights[0], 65535 / 72817)
        self.assertAlmostEqual(self.result.consensus_weights[1], 7282 / 72817)

    def test_incentive(self):
        self.assertAlmostEqual(self.result.incentive[0], 45874.5 / 53156.5)
        self.assertAlmostEqual(self.result.incentive[1], 7282 / 53156.5)
        # The cabal's bad miner captures far less than the 100% it tried.
        self.assertLess(self.result.incentive[1], 0.2)

    def test_trust(self):
        self.assertAlmostEqual(self.result.trust[0], 1.0)
        self.assertAlmostEqual(self.result.trust[1], 7282 / 26942.5)
        self.assertLess(self.result.trust[1], 0.5)

    def test_float_path_matches_original_derivation(self):
        # Same case with quantisation off: the pipeline math in exact
        # float arithmetic (R_A = 0.63, R_B = 0.10, I_A = 0.63/0.73,
        # T_B = 0.10/0.37). Locks the pipeline; the quantized values
        # above lock the chain-faithful path.
        hp = Hyperparams(quantize_weights=False)
        r = epoch(self.weights, self.stakes, None, hp)
        self.assertAlmostEqual(r.consensus_weights[0], 0.9)
        self.assertAlmostEqual(r.consensus_weights[1], 0.1)
        self.assertAlmostEqual(r.incentive[0], 0.63 / 0.73)
        self.assertAlmostEqual(r.incentive[1], 0.10 / 0.73)
        self.assertAlmostEqual(r.trust[1], 0.10 / 0.37)

    def test_cabal_validator_gets_small_dividends(self):
        # Dividends: honest ~0.452 each, cabal ~0.096 (hand-derived).
        self.assertGreater(self.result.dividends[0], 0.4)
        self.assertLess(self.result.dividends[2], 0.15)


class TestBondsEma(unittest.TestCase):
    def test_bonds_converge_toward_instant_bond(self):
        weights = [[0.5, 0.3, 0.2]] * 3
        stakes = [1.0, 1.0, 1.0]
        hp = Hyperparams()
        r1 = epoch(weights, stakes, None, hp)
        r2 = epoch(weights, stakes, r1.bonds, hp)
        # Instant bond for this symmetric case: the column sum is
        # 1.0*0.5 + 1.0*0.5 + 1.0*0.5 = 1.5, so each validator's instant
        # bond to miner A is 0.5/1.5 = 1/3 (column-normalised, NOT the
        # weight row [0.5, 0.3, 0.2]). EMA with alpha=0.1 moves 10% of
        # the way per epoch from zero.
        for i in range(3):
            d1 = sum((a - b) ** 2 for a, b in zip(r1.bonds[i], [1 / 3] * 3))
            d2 = sum((a - b) ** 2 for a, b in zip(r2.bonds[i], [1 / 3] * 3))
            self.assertLess(d2, d1)
            self.assertAlmostEqual(r1.bonds[i][0], 1 / 30, places=9)
            self.assertAlmostEqual(r2.bonds[i][0], 0.19 / 3, places=9)


class TestYumaVersions(unittest.TestCase):
    def test_v3_dividends_differ_from_v2_under_disagreement(self):
        weights = [[0.9, 0.1], [0.9, 0.1], [0.0, 1.0]]
        stakes = [0.35, 0.35, 0.3]
        r2 = epoch(weights, stakes, None, Hyperparams(yuma_version=2))
        r3 = epoch(weights, stakes, None, Hyperparams(yuma_version=3))
        # Same incentive (consensus path is shared); different dividends.
        self.assertEqual(
            [round(v, 9) for v in r2.incentive],
            [round(v, 9) for v in r3.incentive],
        )
        diff = max(abs(a - b) for a, b in zip(r2.dividends, r3.dividends))
        self.assertGreater(diff, 1e-6)

    def test_bad_version_rejected(self):
        with self.assertRaises(ValueError):
            epoch([[0.5, 0.5]], [1.0], None, Hyperparams(yuma_version=4))


class TestQuantisation(unittest.TestCase):
    def test_roundtrip_preserves_ratios(self):
        q = quantize_u16([0.5, 0.3, 0.2])
        self.assertEqual(q[0], 65535)
        dq = dequantize_u16(q)
        for got, want in zip(dq, [0.5, 0.3, 0.2]):
            self.assertAlmostEqual(got, want, places=3)

    def test_zero_row_stays_zero(self):
        self.assertEqual(quantize_u16([0.0, 0.0]), [0, 0])
        self.assertEqual(dequantize_u16([0, 0]), [0.0, 0.0])


class TestEdgeCases(unittest.TestCase):
    def test_validator_with_empty_row_contributes_nothing(self):
        weights = [[0.6, 0.4], [0.0, 0.0]]
        stakes = [1.0, 1.0]
        r = epoch(weights, stakes, None, Hyperparams())
        self.assertAlmostEqual(sum(r.incentive), 1.0)
        self.assertAlmostEqual(r.incentive[0], 0.6)
        self.assertAlmostEqual(r.incentive[1], 0.4)

    def test_empty_subnet_does_not_crash(self):
        r = epoch([], [], None, Hyperparams())
        self.assertIsInstance(r, EpochResult)
        self.assertEqual(r.incentive, [])

    def test_bad_emission_split_rejected(self):
        hp = Hyperparams(emission_split={
            "burn": 0.0, "recycle": 0.0, "owner": 0.5,
            "validator": 0.25, "miner": 0.25,
        })
        with self.assertRaises(ValueError):
            epoch([[0.5, 0.5]], [1.0], None, hp)


if __name__ == "__main__":
    unittest.main()
