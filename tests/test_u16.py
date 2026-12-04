"""u16 edge-case tests (M1).

Covers the brief §1 list for ``quantize_u16`` / ``dequantize_u16`` plus the
epoch-level tie behaviour. Expected values are hand-derived from the
canonical ``vec_max_upscale_to_u16`` (subtensor ``epoch/math.rs``):
max-upscale, ``round()`` half away from zero, saturating cast to u16
(negatives clamp to 0, >65535 clamps to 65535).

Epoch tie tests use ``Hyperparams(quantize_weights=...)`` — the flag the
M1 wiring adds. They fail (TypeError) until the flag exists: that is the
intended red state, proving they test the wiring and not the float path.
"""

import unittest

from subnetforge.null import null_epoch
from subnetforge.yuma import (
    Hyperparams,
    dequantize_u16,
    epoch,
    quantize_u16,
)


class TestQuantizeEdgeCases(unittest.TestCase):
    def test_all_equal_row(self):
        self.assertEqual(quantize_u16([0.25] * 4), [65535] * 4)
        self.assertEqual(dequantize_u16([65535] * 4), [0.25] * 4)

    def test_single_nonzero_row(self):
        self.assertEqual(quantize_u16([0.0, 0.7, 0.0]), [0, 65535, 0])
        self.assertEqual(dequantize_u16([0, 65535, 0]), [0.0, 1.0, 0.0])

    def test_tiny_values_round_to_zero(self):
        # 1e-9 against a max of 1.0 scales to 6.5e-5 -> rounds to 0.
        # The dust miner gets ZERO weight after quantisation (honest
        # on-chain behaviour, not a bug).
        self.assertEqual(quantize_u16([1.0, 1e-9, 0.0]), [65535, 0, 0])
        self.assertEqual(dequantize_u16([65535, 0, 0]), [1.0, 0.0, 0.0])

    def test_row_sum_after_dequantize_is_one(self):
        for row in ([0.5, 0.3, 0.2], [0.9, 0.1], [0.1, 0.2, 0.3, 0.4],
                    [1e-9, 5e-10, 0.0], [0.7, 0.2, 0.1]):
            dq = dequantize_u16(quantize_u16(row))
            self.assertAlmostEqual(sum(dq), 1.0)
            self.assertTrue(all(v >= 0.0 for v in dq))

    def test_quantize_idempotent(self):
        rows = ([0.5, 0.3, 0.2], [0.9, 0.1], [0.1, 0.2, 0.3, 0.4],
                [0.7, 0.2, 0.1], [1.0, 0.5, 0.25, 0.125],
                [1.0] * 256, list(range(256)))
        for row in rows:
            q1 = quantize_u16(row)
            self.assertEqual(quantize_u16(dequantize_u16(q1)), q1)

    def test_negative_inputs_clamp_to_zero(self):
        # Canonical saturating cast clamps negatives to 0. A "u16" must
        # never be negative.
        self.assertEqual(quantize_u16([0.5, -0.1, 0.2]), [65535, 0, 26214])
        self.assertEqual(quantize_u16([-0.5, 0.3]), [0, 65535])
        self.assertEqual(quantize_u16([-0.1, -0.2]), [0, 0])
        dq = dequantize_u16(quantize_u16([0.5, -0.1, 0.2]))
        self.assertTrue(all(v >= 0.0 for v in dq))
        self.assertAlmostEqual(sum(dq), 1.0)

    def test_256_wide_row_max_neurons(self):
        self.assertEqual(quantize_u16([1 / 256] * 256), [65535] * 256)
        self.assertEqual(dequantize_u16([65535] * 256), [1 / 256] * 256)
        ramp = quantize_u16(list(range(256)))
        self.assertEqual(ramp[0], 0)
        self.assertEqual(ramp[-1], 65535)
        self.assertTrue(all(a <= b for a, b in zip(ramp, ramp[1:])))

    def test_max_upscale_when_max_is_tiny(self):
        # Max 1e-9 still upscales to U16_MAX; the half entry lands on
        # 32767.5 -> 32768 (both roundings agree here: 32768 is even).
        self.assertEqual(quantize_u16([1e-9, 5e-10, 0.0]), [65535, 32768, 0])
        dq = dequantize_u16([65535, 32768, 0])
        self.assertAlmostEqual(dq[0], 2 / 3, places=3)
        self.assertAlmostEqual(dq[1], 1 / 3, places=3)

    def test_round_half_away_from_zero(self):
        # 32768.5/65535 scales to exactly 32768.5 in float64. Canonical
        # Rust round() (half away from zero) gives 32769; Python round()
        # (banker's, half to even) gives 32768. The engine must match
        # the canonical rounding.
        self.assertEqual(quantize_u16([1.0, 32768.5 / 65535]), [65535, 32769])

    def test_dequantize_max_and_one(self):
        dq = dequantize_u16([65535, 1])
        self.assertAlmostEqual(dq[0], 65535 / 65536)
        self.assertAlmostEqual(dq[1], 1 / 65536)
        self.assertAlmostEqual(sum(dq), 1.0)

    def test_empty_row(self):
        self.assertEqual(quantize_u16([]), [])
        self.assertEqual(dequantize_u16([]), [])


class TestEpochTies(unittest.TestCase):
    """Distinct float weights that quantize to identical u16 must be
    treated as identical by the epoch (ties) — in both Yuma bond paths
    and in Null Consensus. The float path (quantize off) must still
    distinguish them: that is what proves the test measures the wiring."""

    TIE_ROW = [0.5, 0.5 - 1e-6, 0.0]  # quantizes to [65535, 65535, 0]

    def test_tie_row_quantizes_identical(self):
        self.assertEqual(quantize_u16(self.TIE_ROW), [65535, 65535, 0])

    def test_yuma_v2_tie(self):
        weights = [list(self.TIE_ROW)] * 2
        stakes = [1.0, 1.0]
        r_on = epoch(weights, stakes, None, Hyperparams(quantize_weights=True))
        self.assertEqual(r_on.incentive[0], r_on.incentive[1])
        self.assertEqual(r_on.bonds[0][0], r_on.bonds[0][1])
        r_off = epoch(weights, stakes, None, Hyperparams(quantize_weights=False))
        self.assertNotEqual(r_off.incentive[0], r_off.incentive[1])

    def test_yuma_v3_tie(self):
        weights = [list(self.TIE_ROW)] * 2
        stakes = [1.0, 1.0]
        hp = Hyperparams(yuma_version=3, quantize_weights=True)
        r_on = epoch(weights, stakes, None, hp)
        self.assertEqual(r_on.incentive[0], r_on.incentive[1])
        self.assertEqual(r_on.bonds[0][0], r_on.bonds[0][1])
        hp_off = Hyperparams(yuma_version=3, quantize_weights=False)
        r_off = epoch(weights, stakes, None, hp_off)
        self.assertNotEqual(r_off.incentive[0], r_off.incentive[1])

    def test_null_tie(self):
        weights = [list(self.TIE_ROW), [0.1, 0.1, 0.8]]
        stakes = [2.0, 1.0]  # first validator decides
        r_on = null_epoch(weights, stakes, Hyperparams(quantize_weights=True))
        self.assertEqual(r_on.incentive[0], r_on.incentive[1])
        r_off = null_epoch(weights, stakes, Hyperparams(quantize_weights=False))
        self.assertNotEqual(r_off.incentive[0], r_off.incentive[1])


if __name__ == "__main__":
    unittest.main()
