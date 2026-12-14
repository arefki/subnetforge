"""Yuma Consensus epoch engine — pure Python, no chain access.

Faithful reimplementation of the on-chain epoch in
``pallets/subtensor/src/epoch/run_epoch.rs`` (RaoFoundation/subtensor),
as documented in ``docs/internals/consensus.mdx`` of the same repo.

Pipeline per epoch (see RESEARCH.md §1.1 for the full derivation):

1. Prerank ``P_j = sum_i S_i * W_ij``.
2. Consensus weight ``Wbar_j``: the stake-weighted median — the largest
   weight level ``w`` supported by at least kappa of total stake.
3. Clip ``Wbar_ij = min(W_ij, Wbar_j)``.
4. Rank ``R_j = sum_i S_i * Wbar_ij``; trust ``T_j = R_j / P_j``;
   validator trust ``Tv_i = sum_j Wbar_ij``.
5. Incentive ``I_j = R_j / sum_k R_k``.
6. Bonds: penalised weight ``Wtilde_ij = (1-beta) * W_ij + beta * Wbar_ij``;
   instant bond ``dB_ij``; EMA ``B(t) = alpha * dB + (1-alpha) * B(t-1)``.
7. Dividends ``D_i = sum_j B_ij * I_j``.

Yuma v2 (classic) vs v3 (``yuma3_enabled``) differ only in steps 6-7:
v2 column-normalises prior bonds, delta and EMA, then column
max-upscales for storage; v3 runs the EMA toward penalised weights and
scales column-normalised-bond dividends by active stake. Liquid alpha (v3-only) is NOT implemented in v1 — see DESIGN.md §4.

Fidelity note (honest): the chain computes in fixed point (I32F32/I64F64)
and stores weights as u16. This engine uses float64 with explicit u16
quantisation of weight rows: at epoch entry each row passes through
quantize→dequantize (``Hyperparams.quantize_weights``, default True);
False reproduces the pure-float path for comparison. Claim: economically
equivalent within tolerance (default 1e-6 relative on incentive), NOT
bit-identical.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

U16_MAX = 65535

# ---------------------------------------------------------------------------
# Hyperparameters
# ---------------------------------------------------------------------------


@dataclass
class Hyperparams:
    """Subnet hyperparameters for one epoch.

    Defaults mirror the documented on-chain defaults. ``emission_per_epoch``
    is deliberately a parameter: the chain emission schedule is read from
    the chain at validation time, never hardcoded here.
    """

    kappa: float = 0.5  # consensus threshold: stake fraction that must agree
    bonds_penalty: float = 0.5  # beta: penalty on out-of-consensus bonding
    bonds_moving_avg: float = 0.1  # alpha: EMA weight of the instant bond
    yuma_version: int = 2  # 2 = classic Yuma, 3 = Yuma3 bond math
    tempo: int = 360  # blocks per epoch (default 360 ~= 72 min)
    emission_per_epoch: float = 1.0  # emission units per epoch (parameter)
    # Five-slot emission split; must sum to 1.0. Defaults: miner .41 /
    # validator .41 / owner .18 (the classic on-chain default).
    emission_split: dict = field(
        default_factory=lambda: {
            "burn": 0.0,
            "recycle": 0.0,
            "owner": 0.18,
            "validator": 0.41,
            "miner": 0.41,
        }
    )
    max_neurons: int = 256
    min_allowed_weights: int = 1  # min miners a validator must weight > 0
    # M1: quantize weight rows to u16 at epoch entry (what the chain sees:
    # validators submit u16 weights). True = quantize->dequantize each row;
    # False = pure-float normalisation (comparison / golden-test path).
    quantize_weights: bool = True
    # M2: registration burn cost per neuron, in emission units (the chain
    # burns TAO/alpha to register a hotkey; amount is a parameter read
    # from the subnet, never hardcoded). 0 = free registration (default,
    # preserves pre-M2 behaviour). Used to price Sybil rings: burn paid
    # vs emission captured (DESIGN §5).
    registration_burn: float = 0.0

    def validate(self) -> None:
        """Mirror the on-chain emission-split checks (cf. SDK emission_weights.py)."""
        s = self.emission_split
        total = sum(s.values())
        if abs(total - 1.0) > 1e-9:
            raise ValueError(f"emission_split must sum to 1.0, got {total}")
        if s["burn"] + s["recycle"] > 0.33 + 1e-9:
            raise ValueError("burn + recycle must be <= 0.33")
        if not 0.0 <= s["owner"] <= 0.33 + 1e-9:
            raise ValueError("owner share must be within [0, 0.33]")
        if not 0.0 <= s["validator"] <= 0.50 + 1e-9:
            raise ValueError("validator share must be within [0, 0.50]")
        if s["miner"] < 0.33 - 1e-9:
            raise ValueError("miner share must be >= 0.33")
        if self.yuma_version not in (2, 3):
            raise ValueError("yuma_version must be 2 or 3")
        if not 0.0 < self.kappa <= 1.0:
            raise ValueError("kappa must be within (0, 1]")
        if self.registration_burn < 0:
            raise ValueError("registration_burn must be >= 0")
        numeric = {
            "kappa": self.kappa,
            "bonds_penalty": self.bonds_penalty,
            "bonds_moving_avg": self.bonds_moving_avg,
            "emission_per_epoch": self.emission_per_epoch,
            "registration_burn": self.registration_burn,
            **{f"emission_split[{k}]": v for k, v in s.items()},
        }
        for name, value in numeric.items():
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
        if not 0.0 <= self.bonds_penalty <= 1.0:
            raise ValueError("bonds_penalty must be within [0, 1]")
        if not 0.0 <= self.bonds_moving_avg <= 1.0:
            raise ValueError("bonds_moving_avg must be within [0, 1]")
        if self.emission_per_epoch < 0:
            raise ValueError("emission_per_epoch must be >= 0")


# ---------------------------------------------------------------------------
# u16 weight quantisation (weights live on-chain as u16)
# ---------------------------------------------------------------------------


def quantize_u16(row: list[float]) -> list[int]:
    """Float weights (sum ~1.0) -> u16, max-upscale like ``vec_max_upscale_to_u16``.

    The largest entry maps to U16_MAX; the rest scale proportionally.
    A zero row stays zero. Rounding is half away from zero and the
    result is clamped to [0, U16_MAX], matching the canonical
    saturating cast (``epoch/math.rs``): a u16 is never negative and
    never above U16_MAX, so negative inputs clamp to 0.
    """
    if not row:
        return []
    m = max(row)
    if m <= 0:
        return [0] * len(row)
    return [min(U16_MAX, max(0, math.floor(v / m * U16_MAX + 0.5))) for v in row]


def dequantize_u16(row: list[int]) -> list[float]:
    """u16 weights -> floats normalised to sum 1.0 (zero row stays zero)."""
    total = sum(row)
    if total <= 0:
        return [0.0] * len(row)
    return [v / total for v in row]


def normalize_row(row: list[float]) -> list[float]:
    """Normalise one validator's weight row to sum 1.0 (zero row stays zero)."""
    total = sum(row)
    if total <= 0:
        return [0.0] * len(row)
    return [v / total for v in row]


# ---------------------------------------------------------------------------
# Epoch result
# ---------------------------------------------------------------------------


@dataclass
class EpochResult:
    """Everything one epoch computes. All vectors are normalised to sum 1
    where the chain normalises them (incentive, dividends)."""

    incentive: list[float]  # per miner, sums to 1 (or all 0 if no rank)
    dividends: list[float]  # per validator, sums to 1 (or all 0)
    trust: list[float]  # per miner
    vtrust: list[float]  # per validator
    consensus_weights: list[float]  # per miner: Wbar_j
    ranks: list[float]  # per miner: R_j
    preranks: list[float]  # per miner: P_j
    bonds: list[list[float]]  # validator x miner EMA bonds after this epoch
    clipped_weights: list[list[float]]  # validator x miner, post-clip
    yuma_version: int = 2


# ---------------------------------------------------------------------------
# Consensus weight (stake-weighted median)
# ---------------------------------------------------------------------------


def consensus_weight(column: list[float], stakes: list[float], kappa: float) -> float:
    """Largest weight level ``w`` with at least ``kappa`` of total stake
    supporting ``W_ij >= w``.

    ``column`` holds one miner's weights, one entry per validator.
    ``stakes`` holds the validators' normalised stakes (sum 1.0).
    """
    levels = sorted(set(column), reverse=True)
    for w in levels:
        support = sum(s for wi, s in zip(column, stakes) if wi >= w - 1e-12)
        if support + 1e-12 >= kappa:
            return w
    return 0.0


# ---------------------------------------------------------------------------
# Epoch
# ---------------------------------------------------------------------------


def epoch(
    weights: list[list[float]],
    stakes: list[float],
    bonds_prev: list[list[float]] | None,
    hp: Hyperparams | None = None,
) -> EpochResult:
    """Run one Yuma epoch.

    ``weights``: validator x miner rows (will be normalised per row).
    ``stakes``: per-validator stakes (will be normalised to sum 1.0).
    ``bonds_prev``: validator x miner EMA bonds from the previous epoch
    (``None`` on the first epoch -> starts at zero).
    """
    hp = hp or Hyperparams()
    hp.validate()

    n_val = len(weights)
    n_min = len(weights[0]) if n_val else 0
    if n_val == 0 or n_min == 0:
        return EpochResult([], [], [], [], [], [], [], [], [], hp.yuma_version)

    # Normalise stakes and weight rows. With quantize_weights (default),
    # each row passes through u16 quantisation first — exactly what the
    # chain stores — then dequantises back to floats summing to 1.0.
    stake_total = sum(stakes)
    s = [x / stake_total if stake_total > 0 else 0.0 for x in stakes]
    if hp.quantize_weights:
        w = [dequantize_u16(quantize_u16(row)) for row in weights]
    else:
        w = [normalize_row(row) for row in weights]

    # 1. Preranks.
    prerank = [sum(s[i] * w[i][j] for i in range(n_val)) for j in range(n_min)]

    # 2. Consensus weights (stake-weighted median per miner).
    cons = [
        consensus_weight([w[i][j] for i in range(n_val)], s, hp.kappa)
        for j in range(n_min)
    ]

    # 3. Clip.
    clipped = [[min(w[i][j], cons[j]) for j in range(n_min)] for i in range(n_val)]

    # 4. Ranks, trust, vtrust.
    rank = [sum(s[i] * clipped[i][j] for i in range(n_val)) for j in range(n_min)]
    trust = [
        (rank[j] / prerank[j] if prerank[j] > 0 else 0.0) for j in range(n_min)
    ]
    vtrust = [sum(clipped[i][j] for j in range(n_min)) for i in range(n_val)]

    # 5. Incentive (normalised rank).
    rank_total = sum(rank)
    incentive = [r / rank_total if rank_total > 0 else 0.0 for r in rank]

    # 6-7. Bonds + dividends (branch on Yuma version).
    beta = hp.bonds_penalty
    alpha = hp.bonds_moving_avg
    penalised = [
        [(1.0 - beta) * w[i][j] + beta * clipped[i][j] for j in range(n_min)]
        for i in range(n_val)
    ]
    prev = bonds_prev if bonds_prev is not None else [[0.0] * n_min for _ in range(n_val)]

    def col_normalize(m):
        out = [[0.0] * n_min for _ in range(n_val)]
        for j in range(n_min):
            total = sum(m[i][j] for i in range(n_val))
            for i in range(n_val):
                out[i][j] = m[i][j] / total if total > 0 else 0.0
        return out

    if hp.yuma_version == 2:
        # Chain (run_epoch.rs): prior bonds and the stake-weighted delta are
        # each column-normalised, EMA is column-normalised again for
        # dividends, then column max-upscaled for storage.
        instant = col_normalize(
            [[s[i] * penalised[i][j] for j in range(n_min)] for i in range(n_val)]
        )
        prior = col_normalize(prev)
        ema = col_normalize([
            [alpha * instant[i][j] + (1.0 - alpha) * prior[i][j] for j in range(n_min)]
            for i in range(n_val)
        ])
        dividends = [sum(ema[i][j] * incentive[j] for j in range(n_min)) for i in range(n_val)]
        bonds = [[0.0] * n_min for _ in range(n_val)]
        for j in range(n_min):
            peak = max((ema[i][j] for i in range(n_val)), default=0.0)
            for i in range(n_val):
                bonds[i][j] = ema[i][j] / peak if peak > 0 else 0.0
    else:
        # Yuma3 chain: EMA directly toward weights_for_bonds (NOT
        # stake-scaled); dividends use column-normalised EMA bonds times
        # incentive, scaled by active stake. Liquid alpha excluded.
        bonds = [
            [alpha * penalised[i][j] + (1.0 - alpha) * prev[i][j] for j in range(n_min)]
            for i in range(n_val)
        ]
        normed = col_normalize(bonds)
        dividends = [
            s[i] * sum(normed[i][j] * incentive[j] for j in range(n_min))
            for i in range(n_val)
        ]

    div_total = sum(dividends)
    dividends = [d / div_total if div_total > 0 else 0.0 for d in dividends]

    return EpochResult(
        incentive=incentive,
        dividends=dividends,
        trust=trust,
        vtrust=vtrust,
        consensus_weights=cons,
        ranks=rank,
        preranks=prerank,
        bonds=bonds,
        clipped_weights=clipped,
        yuma_version=hp.yuma_version,
    )
