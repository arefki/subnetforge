"""SubnetForge CLI: ``subnetforge run|scenarios|demo``.

Stdlib only (argparse). Examples:

    subnetforge demo
    subnetforge run --scenario colluding-cabal --epochs 50 --seed 7
    subnetforge run --scenario sybil-ring --epochs 50 --out report.json --md report.md
    subnetforge run --scenario honest-baseline --epochs 50 --fail-on-anomaly
    subnetforge run --scenario sybil-ring --param n_sybils=24 --compare
    subnetforge run --scenario sybil-ring --registration-burn 0.05
"""

from __future__ import annotations

import argparse
import math
import sys

from .report import gate, to_json, to_markdown, validate_gate_thresholds
from .runner import RunConfig, compare, run
from .scenarios import list_scenarios
from .yuma import Hyperparams


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="subnetforge",
        description="Local Bittensor subnet simulator — stress-test incentive "
        "mechanisms with no Docker, no node, no TAO.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Run one scenario for N epochs.")
    p_run.add_argument("--scenario", default="honest-baseline",
                       help="Scenario name (see `subnetforge scenarios`).")
    p_run.add_argument("--consensus", default="yuma", choices=["yuma", "null"],
                       help="Consensus engine (default: yuma).")
    p_run.add_argument("--epochs", type=int, default=50)
    p_run.add_argument("--seed", type=int, default=0)
    p_run.add_argument("--yuma-version", type=int, default=2, choices=[2, 3])
    p_run.add_argument("--kappa", type=float, default=0.5)
    p_run.add_argument("--bonds-penalty", type=float, default=0.5)
    p_run.add_argument("--bonds-moving-avg", type=float, default=0.1)
    p_run.add_argument("--out", help="Write JSON report to this file.")
    p_run.add_argument("--md", help="Write Markdown report to this file.")
    p_run.add_argument("--fail-on-anomaly", action="store_true",
                       help="Exit non-zero when the gate fails (CI use).")
    p_run.add_argument("--param", action="append", default=[],
                       metavar="KEY=VALUE",
                       help="Scenario constructor override, repeatable "
                       "(e.g. --param n_sybils=24; tuples as "
                       "--param offline_epochs=10,20).")
    p_run.add_argument("--compare", action="store_true",
                       help="Also run the honest baseline on the same seed "
                       "and print per-metric deltas (attack - baseline).")
    p_run.add_argument("--registration-burn", type=float, default=0.0,
                       help="Burn cost per registration in emission units "
                       "(prices Sybil rings; default 0 = free).")
    p_run.add_argument("--max-cabal-capture-ratio", type=float, default=1.5,
                       help="CI gate: maximum emission/stake capture ratio.")
    p_run.add_argument("--min-trust", type=float, default=0.5,
                       help="CI gate: minimum worst-epoch trust, within [0, 1].")
    p_run.add_argument("--min-quality-corr", type=float, default=0.5,
                       help="CI gate: minimum quality/incentive correlation, "
                       "within [-1, 1].")

    sub.add_parser("scenarios", help="List all scenarios.")

    p_demo = sub.add_parser(
        "demo", help="Honest baseline vs colluding cabal, side by side.")
    p_demo.add_argument("--epochs", type=int, default=50)
    p_demo.add_argument("--seed", type=int, default=0)
    return parser


def _parse_params(items: list[str]) -> dict:
    """--param KEY=VALUE pairs -> scenario_params. Values: int, float,
    comma-separated tuple of ints, else string."""
    params: dict = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--param needs KEY=VALUE, got {item!r}")
        key, raw = item.split("=", 1)
        if not key:
            raise ValueError(f"--param needs a non-empty key, got {item!r}")
        if key in params:
            raise ValueError(f"--param {key!r} was given more than once")
        if "," in raw:
            params[key] = tuple(int(p) for p in raw.split(","))
            continue
        for caster in (int, float):
            try:
                params[key] = caster(raw)
                break
            except ValueError:
                continue
        else:
            params[key] = raw
        if isinstance(params[key], float) and not math.isfinite(params[key]):
            raise ValueError(f"--param {key!r} must be finite")
    return params


def _do_run(args: argparse.Namespace) -> int:
    hp = Hyperparams(
        kappa=args.kappa,
        bonds_penalty=args.bonds_penalty,
        bonds_moving_avg=args.bonds_moving_avg,
        yuma_version=args.yuma_version,
        registration_burn=args.registration_burn,
    )
    try:
        validate_gate_thresholds(
            args.max_cabal_capture_ratio, args.min_trust,
            args.min_quality_corr)
        params = _parse_params(args.param)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    config = RunConfig(
        scenario=args.scenario,
        consensus=args.consensus,
        epochs=args.epochs,
        seed=args.seed,
        hyperparams=hp,
        scenario_params=params,
    )
    try:
        result = run(config)
    except (TypeError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    comparison = compare(config, attack_result=result) if args.compare else None
    markdown = to_markdown(result, comparison=comparison)
    print(markdown)
    try:
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(to_json(result, comparison=comparison))
            print(f"JSON report written to {args.out}")
        if args.md:
            with open(args.md, "w", encoding="utf-8") as f:
                f.write(markdown)
            print(f"Markdown report written to {args.md}")
    except (OSError, ValueError) as e:
        print(f"error: could not write report: {e}", file=sys.stderr)
        return 2
    if args.fail_on_anomaly:
        try:
            passed, violations = gate(
                result,
                max_cabal_capture_ratio=args.max_cabal_capture_ratio,
                min_trust=args.min_trust,
                min_quality_corr=args.min_quality_corr,
            )
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        if not passed:
            print("GATE FAILED:")
            for v in violations:
                print(f"  - {v}")
            return 1
        print("GATE PASSED")
    return 0


def _do_demo(args: argparse.Namespace) -> int:
    try:
        base = run(RunConfig(scenario="honest-baseline", epochs=args.epochs, seed=args.seed))
        attack = run(RunConfig(scenario="colluding-cabal", epochs=args.epochs, seed=args.seed))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    bs, as_ = base.summary, attack.summary
    print("# SubnetForge demo — honest baseline vs colluding cabal")
    print()
    print(f"Epochs: {args.epochs}, seed: {args.seed}, Yuma v2, kappa=0.5")
    print()
    print("| Metric | Honest baseline | Colluding cabal |")
    print("|---|---|---|")
    print(f"| Mean trust | {bs['mean_trust']:.3f} | {as_['mean_trust']:.3f} |")
    print(f"| Min trust | {bs['min_trust']:.3f} | {as_['min_trust']:.3f} |")
    print(f"| Cabal emission share (mean) | {bs['mean_cabal_emission_share']:.1%} | {as_['mean_cabal_emission_share']:.1%} |")
    print(f"| Cabal stake share | {bs['cabal_stake_share']:.1%} | {as_['cabal_stake_share']:.1%} |")
    print(f"| Quality~incentive corr | {bs['mean_quality_incentive_corr']:.3f} | {as_['mean_quality_incentive_corr']:.3f} |")
    print(f"| Anomalies | {bs['anomaly_count']} | {as_['anomaly_count']} |")
    print()
    print("Reading: the cabal holds ~30% of stake. Yuma's clipping keeps its")
    print("bad miners' emission far below what its raw self-weight (90%+) would")
    print("take — the gap between the two columns is the mechanism working.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "run":
        return _do_run(args)
    if args.command == "scenarios":
        for name, desc in list_scenarios():
            print(f"{name:20s} {desc}")
        return 0
    if args.command == "demo":
        return _do_demo(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
