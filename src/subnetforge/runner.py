"""Deterministic multi-epoch runner.

``run(config)`` builds the population, applies one scenario for N epochs,
and collects per-epoch metrics plus anomaly flags. Fully reproducible
from (config + seed): the same seed always yields byte-identical JSON.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .metrics import gini, herfindahl, pearson, top_share
from .scenarios import Scenario, make_scenario
from .subnet import SubnetState
from .yuma import EpochResult, Hyperparams


@dataclass
class EpochMetrics:
    epoch: int
    block: int
    incentive_gini: float
    incentive_top1_share: float
    trust_min: float
    trust_mean: float
    consensus_min: float
    cabal_emission_share: float  # share of THIS epoch's emission to cabal
    cabal_stake_share: float
    bond_concentration: float  # max single bond value across the matrix
    active_miners: int
    active_validators: int
    quality_incentive_corr: float


@dataclass
class RunResult:
    scenario: str
    consensus: str
    yuma_version: int
    epochs: int
    seed: int
    epoch_metrics: list[EpochMetrics]
    anomalies: list[str]
    summary: dict
    config: dict = field(default_factory=dict)


@dataclass
class RunConfig:
    scenario: str = "honest-baseline"
    consensus: str = "yuma"  # "yuma" or "null"
    epochs: int = 50
    seed: int = 0
    hyperparams: Hyperparams = field(default_factory=Hyperparams)
    # Constructor overrides for the scenario archetype, e.g.
    # {"n_sybils": 24} or {"n_cabal_validators": 3} — attack-strength sweeps.
    scenario_params: dict = field(default_factory=dict)


def _cabal_emission_share(
    state: SubnetState,
    result: EpochResult,
    scenario: Scenario,
) -> float:
    """Share of this epoch's distributed emission (miner + validator pools)
    captured by cabal members."""
    split = state.hp.emission_split
    emission = state.hp.emission_per_epoch
    miner_pool = split["miner"] * emission
    validator_pool = split["validator"] * emission
    total = miner_pool + validator_pool
    if total <= 0:
        return 0.0
    uid_to_neuron = {n.uid: n for n in state.neurons}
    _, val_uids, min_uids = state.weight_matrix()
    captured = 0.0
    for j, m_uid in enumerate(min_uids):
        if m_uid in scenario.cabal_miners:
            captured += result.incentive[j] * miner_pool
    for i, v_uid in enumerate(val_uids):
        if v_uid in scenario.cabal_validators:
            captured += result.dividends[i] * validator_pool
    return captured / total


def _cabal_stake_share(state: SubnetState, scenario: Scenario) -> float:
    vals = state.validators
    total = sum(v.stake for v in vals)
    if total <= 0:
        return 0.0
    return sum(v.stake for v in vals if v.uid in scenario.cabal_validators) / total


def run(config: RunConfig) -> RunResult:
    if isinstance(config.epochs, bool) or not isinstance(config.epochs, int) or config.epochs <= 0:
        raise ValueError("epochs must be a positive integer")
    scenario = make_scenario(config.scenario, **config.scenario_params)
    rng = random.Random(config.seed)
    state = SubnetState(hp=config.hyperparams, consensus=config.consensus)
    scenario.setup(state, rng)

    metrics: list[EpochMetrics] = []
    anomalies: list[str] = []

    for epoch in range(config.epochs):
        weights = scenario.weights(state, rng, epoch)
        result = state.step_epoch(weights)

        _, val_uids, min_uids = state.weight_matrix()
        qualities = [
            next(n.quality for n in state.neurons if n.uid == u) for u in min_uids
        ]
        cabal_share = _cabal_emission_share(state, result, scenario)
        cabal_stake = _cabal_stake_share(state, scenario)
        max_bond = max(
            (b for row in result.bonds for b in row), default=0.0
        )

        m = EpochMetrics(
            epoch=epoch,
            block=state.block,
            incentive_gini=gini(result.incentive),
            incentive_top1_share=top_share(result.incentive, 1),
            trust_min=min(result.trust) if result.trust else 0.0,
            trust_mean=(
                sum(result.trust) / len(result.trust) if result.trust else 0.0
            ),
            consensus_min=min(result.consensus_weights)
            if result.consensus_weights
            else 0.0,
            cabal_emission_share=cabal_share,
            cabal_stake_share=cabal_stake,
            bond_concentration=max_bond,
            active_miners=len(state.miners),
            active_validators=len(state.validators),
            quality_incentive_corr=pearson(qualities, result.incentive),
        )
        metrics.append(m)

        # Anomaly flags (thresholds documented in report.py).
        if m.trust_min < 0.5:
            anomalies.append(
                f"epoch {epoch}: min trust {m.trust_min:.3f} < 0.50 "
                "(a miner's weight was heavily clipped — check for lowballing/cabal)"
            )
        if cabal_share > cabal_stake * 1.5 and cabal_stake > 0:
            anomalies.append(
                f"epoch {epoch}: cabal captured {cabal_share:.1%} of emission "
                f"with only {cabal_stake:.1%} of stake (>1.5x — capture)"
            )
        # Real disagreement: some miner's raw stake-weighted mean weight
        # (prerank) is far above what consensus allows — validators
        # strongly disagree about it. (Absolute consensus level alone is
        # NOT an anomaly: the weakest of 16 honest miners legitimately
        # sits below 0.05.)
        if result.preranks and result.consensus_weights:
            gap = max(
                p - c
                for p, c in zip(result.preranks, result.consensus_weights)
            )
            if gap > 0.15:
                anomalies.append(
                    f"epoch {epoch}: validators strongly disagree — "
                    f"prerank-consensus gap {gap:.3f} on some miner"
                )

    n = len(metrics) or 1
    # M2 burn-cost model (DESIGN §5): what the attacker paid to register
    # its hotkeys vs the emission it captured over the run, in emission
    # units. Captured = sum over epochs of share x (miner+validator pool).
    split = config.hyperparams.emission_split
    pool_per_epoch = (split["miner"] + split["validator"]) * (
        config.hyperparams.emission_per_epoch
    )
    captured_total = sum(m.cabal_emission_share for m in metrics) * pool_per_epoch
    attacker_uids = scenario.cabal_miners | scenario.cabal_validators
    attacker_burn = sum(
        neuron.registration_burn_paid
        for neuron in state.neurons
        if neuron.uid in attacker_uids
    )
    captured_per_epoch = captured_total / n
    summary = {
        "mean_trust": sum(m.trust_mean for m in metrics) / n,
        "min_trust": min(m.trust_min for m in metrics),
        "mean_cabal_emission_share": sum(m.cabal_emission_share for m in metrics) / n,
        "max_cabal_emission_share": max(m.cabal_emission_share for m in metrics),
        "cabal_stake_share": metrics[-1].cabal_stake_share if metrics else 0.0,
        "mean_quality_incentive_corr": sum(m.quality_incentive_corr for m in metrics) / n,
        "mean_incentive_gini": sum(m.incentive_gini for m in metrics) / n,
        "final_active_miners": metrics[-1].active_miners if metrics else 0,
        "final_active_validators": metrics[-1].active_validators if metrics else 0,
        "anomaly_count": len(anomalies),
        "attacker_registration_burn": attacker_burn,
        "attacker_emission_captured": captured_total,
        "attacker_net": captured_total - attacker_burn,
        # Epochs of capture needed to repay the burn; None = never
        # (captures nothing), 0.0 = registration was free.
        "attacker_breakeven_epochs": (
            attacker_burn / captured_per_epoch if captured_per_epoch > 0 else None
        ),
    }

    return RunResult(
        scenario=config.scenario,
        consensus=config.consensus,
        yuma_version=config.hyperparams.yuma_version,
        epochs=config.epochs,
        seed=config.seed,
        epoch_metrics=metrics,
        anomalies=anomalies,
        summary=summary,
        config={
            "kappa": config.hyperparams.kappa,
            "bonds_penalty": config.hyperparams.bonds_penalty,
            "bonds_moving_avg": config.hyperparams.bonds_moving_avg,
            "tempo": config.hyperparams.tempo,
            "emission_split": config.hyperparams.emission_split,
            "registration_burn": config.hyperparams.registration_burn,
            "scenario_params": {
                k: list(v) if isinstance(v, tuple) else v
                for k, v in config.scenario_params.items()
            },
        },
    )


def compare(attack: RunConfig, attack_result: RunResult | None = None) -> dict:
    """Run ``attack`` against the honest baseline on the SAME seed/epochs/
    hyperparams and return both summaries plus per-metric deltas
    (attack - baseline). The side-by-side a subnet builder actually reads:
    what did the attack change, holding everything else fixed?"""
    baseline_cfg = RunConfig(
        scenario="honest-baseline",
        consensus=attack.consensus,
        epochs=attack.epochs,
        seed=attack.seed,
        hyperparams=attack.hyperparams,
    )
    base = run(baseline_cfg)
    atk = attack_result if attack_result is not None else run(attack)
    deltas = {
        k: atk.summary[k] - base.summary[k]
        for k in base.summary
        if isinstance(base.summary[k], (int, float))
        and isinstance(atk.summary[k], (int, float))
    }
    return {
        "baseline": base.summary,
        "attack": atk.summary,
        "deltas": deltas,
        "attack_scenario": attack.scenario,
        "seed": attack.seed,
        "epochs": attack.epochs,
    }
