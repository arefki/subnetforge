"""M2 remainder: CLI --param/--compare/--registration-burn + burn model."""

import contextlib
import io
import unittest

from subnetforge.cli import _parse_params, main
from subnetforge.runner import RunConfig, run
from subnetforge.yuma import Hyperparams


class TestParseParams(unittest.TestCase):
    def test_types(self):
        p = _parse_params(["n_sybils=24", "x=1.5", "offline_epochs=10,20"])
        self.assertEqual(p, {"n_sybils": 24, "x": 1.5,
                             "offline_epochs": (10, 20)})

    def test_bad_param_rejected(self):
        with self.assertRaises(ValueError):
            _parse_params(["nonsense"])


class TestCli(unittest.TestCase):
    def _cli(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(argv)
        return code, buf.getvalue()

    def test_param_and_compare(self):
        code, out = self._cli(["run", "--scenario", "sybil-ring",
                               "--epochs", "20", "--seed", "7",
                               "--param", "n_sybils=24", "--compare"])
        self.assertEqual(code, 0)
        self.assertIn("Compare vs honest baseline", out)
        self.assertIn("mean_cabal_emission_share", out)

    def test_unknown_param_exit_2(self):
        code, _ = self._cli(["run", "--scenario", "sybil-ring",
                             "--epochs", "1", "--param", "nope=1"])
        self.assertEqual(code, 2)


class TestBurnModel(unittest.TestCase):
    def test_sybil_burn_accounting(self):
        # 12 sybil miners + 1 sybil validator = 13 registrations.
        r = run(RunConfig(scenario="sybil-ring", epochs=50, seed=7,
                          hyperparams=Hyperparams(registration_burn=0.05)))
        self.assertAlmostEqual(r.summary["attacker_registration_burn"],
                               13 * 0.05)
        self.assertGreater(r.summary["attacker_emission_captured"], 0)
        self.assertAlmostEqual(
            r.summary["attacker_net"],
            r.summary["attacker_emission_captured"] - 13 * 0.05)
        self.assertIsNotNone(r.summary["attacker_breakeven_epochs"])
        self.assertGreater(r.summary["attacker_breakeven_epochs"], 0)

    def test_free_registration_breakeven_zero(self):
        r = run(RunConfig(scenario="sybil-ring", epochs=10, seed=7))
        self.assertEqual(r.summary["attacker_registration_burn"], 0.0)
        self.assertEqual(r.summary["attacker_breakeven_epochs"], 0.0)

    def test_honest_captures_nothing_breakeven_none(self):
        r = run(RunConfig(scenario="honest-baseline", epochs=10, seed=7,
                          hyperparams=Hyperparams(registration_burn=0.05)))
        self.assertEqual(r.summary["attacker_emission_captured"], 0.0)
        self.assertIsNone(r.summary["attacker_breakeven_epochs"])

    def test_negative_burn_rejected(self):
        with self.assertRaises(ValueError):
            run(RunConfig(epochs=1,
                          hyperparams=Hyperparams(registration_burn=-1)))


if __name__ == "__main__":
    unittest.main()
