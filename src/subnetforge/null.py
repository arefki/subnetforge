"""Null Consensus epoch engine — pure Python, no chain access.

Null Consensus (October 2026, ``docs/guides/null-consensus.mdx`` in the
RaoFoundation/subtensor monorepo) is the opt-in alternative to Yuma: the
registered participant with the highest stake weight becomes the ONLY
validator allowed to submit weights, and the protocol uses those weights
to determine miner rewards. No consensus step, no bond calculations.
Capacity rises from 256 to 2,500 UIDs per mechanism.

This engine models exactly that: one epoch = the top-stake validator's
weight row decides the miner incentive; all validator dividends go to
that validator. The same five-slot emission split applies on top.
"""

from __future__ import annotations

from .yuma import EpochResult, Hyperparams, dequantize_u16, normalize_row, quantize_u16


def null_epoch(
    weights: list[list[float]],
    stakes: list[float],
    hp: Hyperparams | None = None,
) -> EpochResult:
    """Run one Null Consensus epoch.

    ``weights``: validator x miner rows (normalised per row).
    ``stakes``: per-validator stakes (normalised to sum 1.0).
    """
    hp = hp or Hyperparams()
    hp.validate()

    n_val = len(weights)
    n_min = len(weights[0]) if n_val else 0
    if n_val == 0 or n_min == 0:
        return EpochResult([], [], [], [], [], [], [], [], [], hp.yuma_version)

    stake_total = sum(stakes)
    s = [x / stake_total if stake_total > 0 else 0.0 for x in stakes]
    if hp.quantize_weights:
        w = [dequantize_u16(quantize_u16(row)) for row in weights]
    else:
        w = [normalize_row(row) for row in weights]

    # The highest-stake validator decides alone.
    top = max(range(n_val), key=lambda i: s[i])
    incentive = list(w[top])
    total = sum(incentive)
    incentive = [v / total if total > 0 else 0.0 for v in incentive]

    dividends = [0.0] * n_val
    dividends[top] = 1.0

    # No clipping, no bonds: trust/vtrust are 1.0 for the deciding row's
    # supported miners (definitional, not measured) — report them as the
    # top validator's own weights for transparency.
    trust = [1.0 if incentive[j] > 0 else 0.0 for j in range(n_min)]
    vtrust = [1.0 if i == top else 0.0 for i in range(n_val)]
    consensus_weights = list(w[top])
    ranks = list(incentive)
    preranks = list(incentive)
    bonds = [[0.0] * n_min for _ in range(n_val)]
    clipped = [list(row) for row in w]

    return EpochResult(
        incentive=incentive,
        dividends=dividends,
        trust=trust,
        vtrust=vtrust,
        consensus_weights=consensus_weights,
        ranks=ranks,
        preranks=preranks,
        bonds=bonds,
        clipped_weights=clipped,
        yuma_version=hp.yuma_version,
    )
