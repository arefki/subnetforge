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

    The matrix is all UIDs, masked as the runtime does (permits, diagonal,
    outdated weights, bond cutoff); inactive permitted rows keep zero
    active stake.  Stakes are the
    metagraph's pre-epoch ``total_stake`` raw values.  This is a comparison
    of the Yuma epoch math, not of registration, commit-reveal, emission
    allocation, or payout accounting around it.
    """
    before, after = record["before"], record["after"]
    neurons = before["neurons"]
    n = len(neurons)
    raw = record["hyperparameters_raw"]
    owner = record.get("owner_uid")
    registered = record.get("block_at_registration") or [0] * n
    permits = [bool(x["validator_permit"]) for x in neurons]
    if owner is not None:
        permits[owner] = True  # runtime forces the owner permit
    validators = [uid for uid in range(n) if permits[uid]]
    hp = Hyperparams(
        kappa=raw["kappa"] / U16_MAX,
        bonds_penalty=record["bonds_penalty_raw"] / U16_MAX,
        bonds_moving_avg=1.0 - raw["bonds_moving_avg"] / 1_000_000,
        yuma_version=raw["yuma_version"],
        tempo=raw["tempo"],
        quantize_weights=False,
    )
    # Runtime matrix is all UIDs. Only permitted rows survive, but inactive
    # permitted rows stay (zero active stake) and still earn validator
    # trust / bond updates. Diagonal is masked except the owner, and a
    # weight is outdated when the validator last updated at or before the
    # target's registration block.
    weights = []
    for uid in range(n):
        row = _dense(before["weights_u16"], uid, n) if permits[uid] else [0.0] * n
        if uid != owner:
            row[uid] = 0.0
        updated = neurons[uid]["last_update"]
        weights.append([0.0 if updated <= registered[j] else v for j, v in enumerate(row)])
    # Prior bonds to neurons registered at/after the bond cutoff
    # (LastYumaStepBlock + 1) are masked.
    cutoff = (record.get("last_yuma_step_block") or 0) + 1
    bonds_prev = []
    for uid in range(n):
        row = _dense(before["bonds_u16"], uid, n, U16_MAX)
        bonds_prev.append([0.0 if cutoff <= registered[j] else v for j, v in enumerate(row)])
    threshold = record.get("stake_threshold_raw") or 0
    stakes = [
        neurons[uid]["total_stake_raw"]
        if permits[uid] and neurons[uid]["active"]
        and (uid == owner or neurons[uid]["total_stake_raw"] >= threshold)
        else 0
        for uid in range(n)
    ]
    result = epoch(weights, stakes, bonds_prev, hp)
    dividends, vtrust = result.dividends, result.vtrust
    bond_errors = []
    for uid in range(n):
        actual = [0] * n
        for target, value in after["bonds_u16"].get(str(uid), []):
            actual[target] = value
        if any(actual) or any(result.bonds[uid]):
            bond_errors.append(_metrics(result.bonds[uid], actual))

    return {
        "netuid": record["netuid"],
        "name": record.get("name"),
        "epoch_block": record["epoch_block"],
        "input_block": record["input_block"],
        "yuma_version": raw["yuma_version"],
        "neurons": n,
        "validators": validators,
        "mechanism_count": record.get("mechanism_count", 1),
        "nonzero_incentive": sum(bool(x) for x in after["incentive_u16"]),
        "incentive": _metrics(result.incentive, after["incentive_u16"]),
        "consensus": _metrics(result.consensus_weights, after.get("consensus_mechanism_u16", after["consensus_u16"])),
        "dividends": _metrics(dividends, after["dividends_u16"]),
        "validator_trust": _metrics(vtrust, after["validator_trust_u16"]),
        "bonds_max_abs_u16": max((x["max_abs_u16"] for x in bond_errors), default=0.0),
        "bonds_by_validator": bond_errors,
    }


def replay_snapshot(path: str | Path) -> list[dict[str, Any]]:
    snapshot = json.loads(Path(path).read_text())
    return [replay_subnet(record) for record in snapshot["subnets"]]
