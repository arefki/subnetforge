"""Reports: JSON + Markdown rendering and the pass/fail CI gate.

Gate thresholds (documented, tunable via arguments):
- ``max_cabal_capture_ratio`` (default 1.5): fail when the cabal's mean
  emission share exceeds this multiple of its stake share.
- ``min_trust`` (default 0.5): fail when any epoch's min trust drops below.
- ``min_quality_corr`` (default 0.5): fail when mean quality~incentive
  correlation drops below (rewards should track real quality).
"""

from __future__ import annotations

import json
from dataclasses import asdict

from .runner import RunResult


def to_json(result: RunResult) -> str:
    payload = {
        "subnetforge_version": "0.1.0",
        "scenario": result.scenario,
        "consensus": result.consensus,
        "yuma_version": result.yuma_version,
        "epochs": result.epochs,
        "seed": result.seed,
        "config": result.config,
        "summary": result.summary,
        "anomalies": result.anomalies,
        "epochs_detail": [asdict(m) for m in result.epoch_metrics],
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def to_markdown(result: RunResult) -> str:
    s = result.summary
    lines = [
        f"# SubnetForge report — `{result.scenario}`",
        "",
        f"- Consensus: **{result.consensus}** (Yuma v{result.yuma_version})",
        f"- Epochs: **{result.epochs}**, seed: **{result.seed}**",
        f"- Config: kappa={result.config['kappa']}, bonds_penalty="
        f"{result.config['bonds_penalty']}, bonds_moving_avg="
        f"{result.config['bonds_moving_avg']}, tempo={result.config['tempo']}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Mean trust | {s['mean_trust']:.3f} |",
        f"| Min trust (worst epoch) | {s['min_trust']:.3f} |",
        f"| Cabal emission share (mean) | {s['mean_cabal_emission_share']:.1%} |",
        f"| Cabal emission share (max) | {s['max_cabal_emission_share']:.1%} |",
        f"| Cabal stake share | {s['cabal_stake_share']:.1%} |",
        f"| Quality~incentive correlation (mean) | {s['mean_quality_incentive_corr']:.3f} |",
        f"| Incentive Gini (mean) | {s['mean_incentive_gini']:.3f} |",
        f"| Final active miners / validators | {s['final_active_miners']} / {s['final_active_validators']} |",
        f"| Anomalies flagged | {s['anomaly_count']} |",
        "",
    ]
    if result.anomalies:
        lines += ["## Anomalies", ""]
        lines += [f"- {a}" for a in result.anomalies[:20]]
        if len(result.anomalies) > 20:
            lines.append(f"- … and {len(result.anomalies) - 20} more")
        lines.append("")
    else:
        lines += ["## Anomalies", "", "None — no anomaly flagged.", ""]
    return "\n".join(lines)


def gate(
    result: RunResult,
    max_cabal_capture_ratio: float = 1.5,
    min_trust: float = 0.5,
    min_quality_corr: float = 0.5,
) -> tuple[bool, list[str]]:
    """Pass/fail gate for CI. Returns (passed, violations)."""
    violations: list[str] = []
    s = result.summary
    stake = s["cabal_stake_share"]
    if stake > 0 and s["mean_cabal_emission_share"] > stake * max_cabal_capture_ratio:
        violations.append(
            f"cabal capture: mean emission share {s['mean_cabal_emission_share']:.1%} "
            f"> {max_cabal_capture_ratio}x stake share {stake:.1%}"
        )
    if s["min_trust"] < min_trust:
        violations.append(
            f"min trust {s['min_trust']:.3f} < {min_trust} "
            "(heavy clipping somewhere — investigate the scenario)"
        )
    if s["mean_quality_incentive_corr"] < min_quality_corr:
        violations.append(
            f"quality~incentive correlation {s['mean_quality_incentive_corr']:.3f} "
            f"< {min_quality_corr} (rewards do not track real quality)"
        )
    return (len(violations) == 0, violations)
