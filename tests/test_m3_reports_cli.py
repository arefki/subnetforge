"""M3: saved comparisons, burn economics, gate controls, clean errors."""

import contextlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from subnetforge.cli import _parse_params, main
from subnetforge.report import gate, to_json, to_markdown
from subnetforge.runner import RunConfig, compare, run
from subnetforge.yuma import Hyperparams


class TestM3Reports(unittest.TestCase):
    def test_comparison_is_saved_in_json_and_markdown(self):
        config = RunConfig(
            scenario="sybil-ring", epochs=5, seed=7,
            hyperparams=Hyperparams(registration_burn=0.05),
            scenario_params={"n_sybils": 12},
        )
        result = run(config)
        comparison = compare(config, attack_result=result)
        payload = json.loads(to_json(result, comparison=comparison))
        self.assertIn("comparison_vs_honest_baseline", payload)
        self.assertEqual(
            payload["comparison_vs_honest_baseline"]["attack_scenario"],
            "sybil-ring",
        )
        markdown = to_markdown(result, comparison=comparison)
        self.assertIn("Compare vs honest baseline", markdown)
        self.assertIn("Attacker registration burn", markdown)
        self.assertIn("Attacker breakeven", markdown)
        self.assertIn("'n_sybils': 12", markdown)

    def test_null_report_does_not_claim_yuma(self):
        result = run(RunConfig(consensus="null", epochs=2, seed=1))
        markdown = to_markdown(result)
        self.assertIn("Null Consensus", markdown)
        self.assertNotIn("Yuma v2", markdown)

    def test_gate_rejects_invalid_thresholds(self):
        result = run(RunConfig(epochs=2, seed=1))
        for kwargs in (
            {"max_cabal_capture_ratio": -1},
            {"min_trust": 1.1},
            {"min_quality_corr": math.nan},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                gate(result, **kwargs)


class TestM3Cli(unittest.TestCase):
    def _cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_saved_files_include_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "report.json"
            md_path = Path(tmp) / "report.md"
            code, _, _ = self._cli([
                "run", "--scenario", "sybil-ring", "--epochs", "3",
                "--seed", "7", "--compare", "--out", str(json_path),
                "--md", str(md_path),
            ])
            self.assertEqual(code, 0)
            self.assertIn(
                "comparison_vs_honest_baseline",
                json.loads(json_path.read_text(encoding="utf-8")),
            )
            self.assertIn(
                "Compare vs honest baseline",
                md_path.read_text(encoding="utf-8"),
            )

    def test_gate_thresholds_are_cli_controls(self):
        code, out, _ = self._cli([
            "run", "--scenario", "colluding-cabal", "--epochs", "10",
            "--seed", "7", "--fail-on-anomaly", "--min-trust", "0",
            "--min-quality-corr", "-1", "--max-cabal-capture-ratio", "100",
        ])
        self.assertEqual(code, 0)
        self.assertIn("GATE PASSED", out)

    def test_invalid_gate_threshold_rejected_before_run_or_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "report.json"
            code, out, err = self._cli([
                "run", "--epochs", "1", "--min-trust", "2",
                "--out", str(out_path),
            ])
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn("min_trust must be within [0, 1]", err)
            self.assertFalse(out_path.exists())

    def test_invalid_epochs_and_output_path_exit_2_without_traceback(self):
        code, _, err = self._cli(["demo", "--epochs", "0"])
        self.assertEqual(code, 2)
        self.assertIn("epochs must be a positive integer", err)
        code, _, err = self._cli([
            "run", "--epochs", "1", "--out", "/no-such-dir/report.json",
        ])
        self.assertEqual(code, 2)
        self.assertIn("could not write report", err)

    def test_param_duplicates_and_nonfinite_values_rejected(self):
        for items in (["x=1", "x=2"], ["=1"], ["x=nan"], ["x=inf"]):
            with self.subTest(items=items), self.assertRaises(ValueError):
                _parse_params(items)

    def test_invalid_hyperparameters_rejected(self):
        for hp in (
            Hyperparams(bonds_penalty=1.1),
            Hyperparams(bonds_moving_avg=math.nan),
            Hyperparams(kappa=math.inf),
        ):
            with self.subTest(hp=hp), self.assertRaises(ValueError):
                run(RunConfig(epochs=1, hyperparams=hp))


if __name__ == "__main__":
    unittest.main()
