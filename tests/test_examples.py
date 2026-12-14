"""The documented Python examples are executable, deterministic checks."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_example(name: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src = str(ROOT / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, str(ROOT / "examples" / name)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


class ExampleTests(unittest.TestCase):
    def test_example_subnet(self):
        result = run_example("example_subnet.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| colluding-cabal | 0.758 | 0.063 | 9.0% | 50 |", result.stdout)
        self.assertIn("| partition | 0.955 | 0.703 | 0.0% | 0 |", result.stdout)

    def test_sweep_attack_strength(self):
        result = run_example("sweep_attack_strength.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("| 3 | 45.0% | 13.6% | 0.067 |", result.stdout)
        self.assertIn("| 0.5 | 9.0% | 0.758 | 50 |", result.stdout)

    def test_ci_gate(self):
        result = run_example("ci_gate.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("honest-baseline: PASS", result.stdout)
        self.assertIn("colluding-cabal: FAIL", result.stdout)


if __name__ == "__main__":
    unittest.main()
