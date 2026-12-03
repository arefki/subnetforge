"""Tests for report rendering and the CI gate."""

import json
import unittest

from subnetforge.report import gate, to_json, to_markdown
from subnetforge.runner import RunConfig, run


class TestReport(unittest.TestCase):
    def test_json_is_valid_and_names_the_scenario(self):
        r = run(RunConfig(scenario="honest-baseline", epochs=5, seed=1))
        payload = json.loads(to_json(r))
        self.assertEqual(payload["scenario"], "honest-baseline")
        self.assertEqual(payload["epochs"], 5)
        self.assertIn("summary", payload)
        self.assertIn("epochs_detail", payload)
        self.assertEqual(len(payload["epochs_detail"]), 5)

    def test_markdown_has_header_and_summary_table(self):
        r = run(RunConfig(scenario="honest-baseline", epochs=5, seed=1))
        md = to_markdown(r)
        self.assertIn("# SubnetForge report", md)
        self.assertIn("Mean trust", md)
        self.assertIn("Cabal emission share", md)

    def test_gate_fails_on_strict_cabal_threshold(self):
        r = run(RunConfig(scenario="colluding-cabal", epochs=30, seed=7))
        passed, _ = gate(r, max_cabal_capture_ratio=0.1)
        self.assertFalse(passed)


if __name__ == "__main__":
    unittest.main()
