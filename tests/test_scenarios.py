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


class TestScenarioEffects(unittest.TestCase):
    """Each archetype must demonstrably do what its name claims, measured
    against the honest baseline on the same seed (M2)."""

    def test_whale_holds_exactly_sixty_percent(self):
        r = run(RunConfig(scenario="stake-whale", epochs=10, seed=7))
        self.assertAlmostEqual(r.summary["cabal_stake_share"], 0.60, places=9)
        self.assertGreater(r.summary["mean_cabal_emission_share"], 0.8)

    def test_sybil_ring_captures_far_above_its_stake(self):
        # ~0.7% of stake, yet several % of emission: the ring farms, and
        # the anomaly gate sees it. Capture stays bounded (<15%).
        r = run(RunConfig(scenario="sybil-ring", epochs=50, seed=7))
        self.assertLess(r.summary["cabal_stake_share"], 0.02)
        self.assertGreater(r.summary["mean_cabal_emission_share"], 0.03)
        self.assertLess(r.summary["mean_cabal_emission_share"], 0.15)
        self.assertGreater(r.summary["anomaly_count"], 0)

    def test_sybil_capture_grows_with_ring_size(self):
        small = run(RunConfig(scenario="sybil-ring", epochs=50, seed=7,
                              scenario_params={"n_sybils": 6}))
        big = run(RunConfig(scenario="sybil-ring", epochs=50, seed=7,
                            scenario_params={"n_sybils": 24}))
        self.assertGreater(big.summary["mean_cabal_emission_share"],
                           small.summary["mean_cabal_emission_share"])

    def test_copier_earns_without_evaluating(self):
        # The copier holds real stake and copies the top validator: it
        # captures a dividend share of the same order as its stake share
        # while doing no evaluation work — and no anomaly fires, which is
        # exactly why copying is hard to detect from metrics alone.
        r = run(RunConfig(scenario="weight-copier", epochs=50, seed=7))
        self.assertGreater(r.summary["mean_cabal_emission_share"], 0.03)
        self.assertEqual(r.summary["anomaly_count"], 0)
        self.assertGreater(r.summary["mean_quality_incentive_corr"], 0.9)

    def test_lowballer_drags_trust_below_baseline(self):
        base = run(RunConfig(scenario="honest-baseline", epochs=50, seed=7))
        atk = run(RunConfig(scenario="lowballer", epochs=50, seed=7))
        self.assertLess(atk.summary["mean_trust"], base.summary["mean_trust"])
        self.assertLess(atk.summary["min_trust"], base.summary["min_trust"])

    def test_partition_dips_then_recovers(self):
        r = run(RunConfig(scenario="partition", epochs=30, seed=7))
        before = r.epoch_metrics[5].trust_mean
        during = r.epoch_metrics[15].trust_mean
        after = r.epoch_metrics[25].trust_mean
        self.assertLess(during, before)       # liveness holds, trust dips
        self.assertGreater(after, during)     # and recovers on return
        self.assertEqual(len(r.epoch_metrics), 30)

    def test_churn_grows_population_and_stays_live(self):
        r = run(RunConfig(scenario="churn-storm", epochs=50, seed=7))
        self.assertGreater(r.epoch_metrics[-1].active_miners,
                           r.epoch_metrics[0].active_miners)
        self.assertGreater(r.summary["mean_quality_incentive_corr"], 0.9)
        self.assertEqual(r.summary["anomaly_count"], 0)


class TestCompareAndParams(unittest.TestCase):
    def test_compare_deltas_match_summaries(self):
        from subnetforge.runner import compare
        c = compare(RunConfig(scenario="colluding-cabal", epochs=50, seed=7))
        self.assertAlmostEqual(
            c["deltas"]["mean_cabal_emission_share"],
            c["attack"]["mean_cabal_emission_share"]
            - c["baseline"]["mean_cabal_emission_share"])
        self.assertLess(c["deltas"]["mean_trust"], 0)
        self.assertEqual(c["baseline"]["anomaly_count"], 0)
        self.assertGreater(c["attack"]["anomaly_count"], 0)

    def test_unknown_scenario_param_rejected(self):
        with self.assertRaises(TypeError):
            run(RunConfig(scenario="sybil-ring", epochs=1,
                          scenario_params={"nope": 1}))
