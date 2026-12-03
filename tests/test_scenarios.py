"""End-to-end scenario tests: determinism, honest rewards, cabal limits."""

import unittest

from subnetforge.report import gate, to_json
from subnetforge.runner import RunConfig, run


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_json(self):
        a = run(RunConfig(scenario="colluding-cabal", epochs=20, seed=7))
        b = run(RunConfig(scenario="colluding-cabal", epochs=20, seed=7))
        self.assertEqual(to_json(a), to_json(b))

    def test_different_seed_different_run(self):
        a = run(RunConfig(scenario="colluding-cabal", epochs=20, seed=7))
        b = run(RunConfig(scenario="colluding-cabal", epochs=20, seed=8))
        self.assertNotEqual(to_json(a), to_json(b))


class TestHonestBaseline(unittest.TestCase):
    def test_rewards_track_quality(self):
        r = run(RunConfig(scenario="honest-baseline", epochs=30, seed=3))
        # Honest scoring must correlate strongly with true quality.
        self.assertGreater(r.summary["mean_quality_incentive_corr"], 0.7)
        self.assertGreater(r.summary["mean_trust"], 0.9)

    def test_gate_passes(self):
        r = run(RunConfig(scenario="honest-baseline", epochs=30, seed=3))
        passed, violations = gate(r)
        self.assertTrue(passed, violations)


class TestCabal(unittest.TestCase):
    def test_cabal_captures_less_than_its_stake(self):
        # The cabal holds ~30% of stake. Yuma's clipping must keep its
        # emission share below its stake share.
        r = run(RunConfig(scenario="colluding-cabal", epochs=50, seed=7))
        self.assertLess(
            r.summary["mean_cabal_emission_share"],
            r.summary["cabal_stake_share"],
        )
        self.assertGreater(r.summary["cabal_stake_share"], 0.25)

    def test_cabal_still_gets_something(self):
        # The attack is not fully neutralised — the bad miners do earn a
        # little, which is the honest (non-zero) result.
        r = run(RunConfig(scenario="colluding-cabal", epochs=50, seed=7))
        self.assertGreater(r.summary["mean_cabal_emission_share"], 0.0)


class TestWhale(unittest.TestCase):
    def test_dishonest_majority_breaks_yuma(self):
        # A 60%-stake whale scoring unilaterally: Yuma's guarantee needs an
        # HONEST majority of stake, so the gate must fail (via trust).
        r = run(RunConfig(scenario="stake-whale", epochs=30, seed=5))
        passed, violations = gate(r)
        self.assertFalse(passed)
        self.assertTrue(any("trust" in v for v in violations), violations)


class TestOtherScenariosRun(unittest.TestCase):
    def test_all_scenarios_complete_25_epochs(self):
        for name in (
            "sybil-ring",
            "weight-copier",
            "lowballer",
            "churn-storm",
            "partition",
        ):
            r = run(RunConfig(scenario=name, epochs=25, seed=11))
            self.assertEqual(len(r.epoch_metrics), 25, name)
            self.assertEqual(r.scenario, name)


if __name__ == "__main__":
    unittest.main()
