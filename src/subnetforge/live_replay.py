"""Replay a pinned public-chain Yuma snapshot through the local engine.

This module is deliberately stdlib-only and performs no network access.
Fetching is kept in ``examples/fetch_testnet_snapshot.py`` because it needs
the optional Bittensor SDK.  A snapshot contains inputs from the block
immediately before an epoch and the chain outputs stored at the epoch block.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .yuma import Hyperparams, epoch

U16_MAX = 65535


def _metrics(predicted: list[float], actual_u16: list[int]) -> dict[str, float | int]:
    if len(predicted) != len(actual_u16):
        raise ValueError("predicted and actual vectors have different lengths")
    errors = [abs(p * U16_MAX - a) for p, a in zip(predicted, actual_u16)]
    return {
        "mae_u16": sum(errors) / len(errors) if errors else 0.0,
        "max_abs_u16": max(errors, default=0.0),
        "exact_after_rounding": sum(
            round(p * U16_MAX) == a for p, a in zip(predicted, actual_u16)
        ),
        "count": len(errors),
    }


def _dense(rows: dict[str, list[list[int]]], uid: int, n: int, scale: float = 1.0):
    out = [0.0] * n
    for target, value in rows.get(str(uid), []):
        out[target] = value / scale
    return out


def replay_subnet(record: dict[str, Any]) -> dict[str, Any]:
    """Replay one subnet record and return errors in chain u16 units.

    Participating rows are the pre-epoch UIDs that were active, held a
    validator permit, and had a stored weight row.  Stakes are the
    metagraph's pre-epoch ``total_stake`` raw values.  This is a comparison
    of the Yuma epoch math, not of registration, commit-reveal, emission
    allocation, or payout accounting around it.
    """
    before, after = record["before"], record["after"]
    neurons = before["neurons"]
    n = len(neurons)
    validators = [
        int(uid)
        for uid, row in before["weights_u16"].items()
        if row
        and neurons[int(uid)]["active"]
        and neurons[int(uid)]["validator_permit"]
    ]
    validators.sort()
    raw = record["hyperparameters_raw"]
    hp = Hyperparams(
        kappa=raw["kappa"] / U16_MAX,
        bonds_penalty=record["bonds_penalty_raw"] / U16_MAX,
        # The chain stores the retained EMA share per million; the engine's
        # alpha is the instant-bond share.
        bonds_moving_avg=1.0 - raw["bonds_moving_avg"] / 1_000_000,
        yuma_version=raw["yuma_version"],
        tempo=raw["tempo"],
        # Rows are already the chain's stored u16 values.
        quantize_weights=False,
    )
    result = epoch(
        [_dense(before["weights_u16"], uid, n) for uid in validators],
        [neurons[uid]["total_stake_raw"] for uid in validators],
        [_dense(before["bonds_u16"], uid, n, U16_MAX) for uid in validators],
        hp,
    )
    dividends = [0.0] * n
    vtrust = [0.0] * n
    bond_errors = []
    for i, uid in enumerate(validators):
        dividends[uid] = result.dividends[i]
        vtrust[uid] = result.vtrust[i]
        actual = [0] * n
        for target, value in after["bonds_u16"].get(str(uid), []):
            actual[target] = value
        bond_errors.append(_metrics(result.bonds[i], actual))

    return {
        "netuid": record["netuid"],
        "name": record.get("name"),
        "epoch_block": record["epoch_block"],
        "input_block": record["input_block"],
        "yuma_version": raw["yuma_version"],
        "neurons": n,
        "validators": validators,
        "nonzero_incentive": sum(bool(x) for x in after["incentive_u16"]),
        "incentive": _metrics(result.incentive, after["incentive_u16"]),
        "consensus": _metrics(result.consensus_weights, after["consensus_u16"]),
        "dividends": _metrics(dividends, after["dividends_u16"]),
        "validator_trust": _metrics(vtrust, after["validator_trust_u16"]),
        "bonds_max_abs_u16": max((x["max_abs_u16"] for x in bond_errors), default=0.0),
        "bonds_by_validator": bond_errors,
    }


def replay_snapshot(path: str | Path) -> list[dict[str, Any]]:
    snapshot = json.loads(Path(path).read_text())
    return [replay_subnet(record) for record in snapshot["subnets"]]
