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
import math
from dataclasses import asdict

from .runner import RunResult


def to_json(result: RunResult, comparison: dict | None = None) -> str:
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
    if comparison is not None:
        payload["comparison_vs_honest_baseline"] = comparison
    return json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)


def to_markdown(result: RunResult, comparison: dict | None = None) -> str:
    s = result.summary
    consensus = (
        f"Yuma v{result.yuma_version}" if result.consensus == "yuma"
        else "Null Consensus"
    )
    breakeven = s.get("attacker_breakeven_epochs")
    breakeven_text = "never (no capture)" if breakeven is None else f"{breakeven:.2f} epochs"
    lines = [
        f"# SubnetForge report — `{result.scenario}`",
        "",
        f"- Consensus: **{consensus}**",
        f"- Epochs: **{result.epochs}**, seed: **{result.seed}**",
        f"- Config: kappa={result.config['kappa']}, bonds_penalty="
        f"{result.config['bonds_penalty']}, bonds_moving_avg="
        f"{result.config['bonds_moving_avg']}, tempo={result.config['tempo']}, "
        f"registration_burn={result.config.get('registration_burn', 0.0)}",
        f"- Scenario parameters: `{result.config.get('scenario_params', {})}`",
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
        f"| Attacker registration burn | {s.get('attacker_registration_burn', 0.0):.6g} |",
        f"| Attacker emission captured | {s.get('attacker_emission_captured', 0.0):.6g} |",
        f"| Attacker net | {s.get('attacker_net', 0.0):.6g} |",
        f"| Attacker breakeven | {breakeven_text} |",
        "",
    ]
    if comparison is not None:
        lines += [
            f"## Compare vs honest baseline (seed {comparison['seed']}, "
            f"{comparison['epochs']} epochs)",
            "",
            "| Metric | Baseline | Attack | Delta |",
            "|---|---:|---:|---:|",
        ]
        for key, delta in comparison["deltas"].items():
            lines.append(
                f"| {key} | {comparison['baseline'][key]:.4g} | "
                f"{comparison['attack'][key]:.4g} | {delta:+.4g} |"
            )
        lines.append("")
    if result.anomalies:
        lines += ["## Anomalies", ""]
        lines += [f"- {a}" for a in result.anomalies[:20]]
        if len(result.anomalies) > 20:
            lines.append(f"- … and {len(result.anomalies) - 20} more")
        lines.append("")
    else:
        lines += ["## Anomalies", "", "None — no anomaly flagged.", ""]
    return "\n".join(lines)


def validate_gate_thresholds(
    max_cabal_capture_ratio: float = 1.5,
    min_trust: float = 0.5,
    min_quality_corr: float = 0.5,
) -> None:
    """Reject non-finite or out-of-range gate thresholds."""
    thresholds = {
        "max_cabal_capture_ratio": max_cabal_capture_ratio,
        "min_trust": min_trust,
        "min_quality_corr": min_quality_corr,
    }
    for name, value in thresholds.items():
        if not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
    if max_cabal_capture_ratio < 0:
        raise ValueError("max_cabal_capture_ratio must be >= 0")
    if not 0.0 <= min_trust <= 1.0:
        raise ValueError("min_trust must be within [0, 1]")
    if not -1.0 <= min_quality_corr <= 1.0:
        raise ValueError("min_quality_corr must be within [-1, 1]")


def gate(
    result: RunResult,
    max_cabal_capture_ratio: float = 1.5,
    min_trust: float = 0.5,
    min_quality_corr: float = 0.5,
) -> tuple[bool, list[str]]:
    """Pass/fail gate for CI. Returns (passed, violations)."""
    validate_gate_thresholds(
        max_cabal_capture_ratio, min_trust, min_quality_corr)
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
