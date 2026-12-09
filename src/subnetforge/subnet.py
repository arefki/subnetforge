"""Subnet state: neurons, weights, bonds, tempo, registration/eviction.

One ``SubnetState`` owns everything that changes across epochs. Scenarios
only read it and propose weights/actions through the narrow methods below;
the epoch engines (``yuma`` / ``null``) are pure functions over the state.

Simplification (documented, v1): a neuron is a miner OR a validator.
Dual-role hotkeys (same key mining and validating) are a documented
extension, not yet modelled.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .null import null_epoch
from .yuma import EpochResult, Hyperparams


@dataclass
class Neuron:
    uid: int
    hotkey: str
    stake: float = 0.0
    is_validator: bool = False
    active: bool = True
    registered_block: int = 0
    quality: float = 0.0  # miners only: true quality (0..1), for honest scoring
    cumulative_emission: float = 0.0
    registration_burn_paid: float = 0.0  # burn paid to register (M2)
    last_epoch_incentive: float = 0.0
    last_epoch_dividends: float = 0.0


class SubnetState:
    """A simulated subnet: neurons, weight matrix, EMA bonds, block height."""

    def __init__(self, hp: Hyperparams | None = None, consensus: str = "yuma"):
        self.hp = hp or Hyperparams()
        self.hp.validate()
        if consensus not in ("yuma", "null"):
            raise ValueError("consensus must be 'yuma' or 'null'")
        self.consensus = consensus
        self.neurons: list[Neuron] = []
        self.weights: dict[int, dict[int, float]] = {}  # val uid -> {miner uid: w}
        self.bonds: dict[int, dict[int, float]] = {}  # val uid -> {miner uid: b}
        self.block: int = 0
        self.epoch: int = 0
        self.owner_emission: float = 0.0
        self.burned_emission: float = 0.0
        self.total_registration_burn: float = 0.0
        self._next_uid: int = 0

    # -- population ---------------------------------------------------------
    def register(
        self,
        hotkey: str,
        stake: float = 0.0,
        is_validator: bool = False,
        quality: float = 0.0,
    ) -> Neuron:
        """Register a neuron; evicts the lowest-ranked miner outside the
        immunity period when the subnet is at capacity."""
        if len([n for n in self.neurons if n.active]) >= self.hp.max_neurons:
            self._evict_lowest()
        neuron = Neuron(
            uid=self._next_uid,
            hotkey=hotkey,
            stake=stake,
            is_validator=is_validator,
            registered_block=self.block,
            quality=quality,
            registration_burn_paid=self.hp.registration_burn,
        )
        self.total_registration_burn += self.hp.registration_burn
        self._next_uid += 1
        self.neurons.append(neuron)
        return neuron

    def _evict_lowest(self) -> Neuron | None:
        """Evict the lowest-cumulative-emission active miner that is past
        the immunity period (``tempo`` blocks after registration)."""
        candidates = [
            n
            for n in self.neurons
            if n.active
            and not n.is_validator
            and (self.block - n.registered_block) >= self.hp.tempo
        ]
        if not candidates:
            return None
        victim = min(candidates, key=lambda n: n.cumulative_emission)
        victim.active = False
        return victim

    def deregister(self, uid: int) -> None:
        for n in self.neurons:
            if n.uid == uid:
                n.active = False

    @property
    def validators(self) -> list[Neuron]:
        return [n for n in self.neurons if n.active and n.is_validator]

    @property
    def miners(self) -> list[Neuron]:
        return [n for n in self.neurons if n.active and not n.is_validator]

    # -- weights / bonds ----------------------------------------------------
    def set_weights(self, validator_uid: int, weights: dict[int, float]) -> None:
        """Validator ``validator_uid`` submits weights on miners (raw floats;
        normalised by the epoch engine)."""
        self.weights[validator_uid] = dict(weights)

    def weight_matrix(self) -> tuple[list[list[float]], list[int], list[int]]:
        """Return (matrix, validator uids, miner uids) aligned for the engine."""
        vals = self.validators
        mins = self.miners
        matrix = []
        for v in vals:
            row = self.weights.get(v.uid, {})
            matrix.append([row.get(m.uid, 0.0) for m in mins])
        return matrix, [v.uid for v in vals], [m.uid for m in mins]

    def _bonds_matrix(
        self, val_uids: list[int], min_uids: list[int]
    ) -> list[list[float]]:
        return [
            [self.bonds.get(v, {}).get(m, 0.0) for m in min_uids] for v in val_uids
        ]

    # -- epoch --------------------------------------------------------------
    def step_epoch(
        self, weights: dict[int, dict[int, float]] | None = None
    ) -> EpochResult:
        """Advance one epoch: apply weights, run the consensus engine,
        distribute emission, advance the block by ``tempo``."""
        if weights is not None:
            for uid, row in weights.items():
                self.set_weights(uid, row)

        matrix, val_uids, min_uids = self.weight_matrix()
        stakes = [next(n.stake for n in self.validators if n.uid == u) for u in val_uids]
        bonds_prev = self._bonds_matrix(val_uids, min_uids)

        if self.consensus == "null":
            result = null_epoch(matrix, stakes, self.hp)
        else:
            from .yuma import epoch as yuma_epoch

            result = yuma_epoch(matrix, stakes, bonds_prev, self.hp)

        # Persist bonds back into state.
        for i, v_uid in enumerate(val_uids):
            self.bonds[v_uid] = {
                m_uid: result.bonds[i][j] for j, m_uid in enumerate(min_uids)
            }

        # Distribute emission per the five-slot split.
        split = self.hp.emission_split
        emission = self.hp.emission_per_epoch
        self.owner_emission += split["owner"] * emission
        self.burned_emission += (split["burn"] + split["recycle"]) * emission
        miner_pool = split["miner"] * emission
        validator_pool = split["validator"] * emission

        uid_to_neuron = {n.uid: n for n in self.neurons}
        for j, m_uid in enumerate(min_uids):
            neuron = uid_to_neuron[m_uid]
            neuron.last_epoch_incentive = result.incentive[j]
            neuron.cumulative_emission += result.incentive[j] * miner_pool
        for i, v_uid in enumerate(val_uids):
            neuron = uid_to_neuron[v_uid]
            neuron.last_epoch_dividends = result.dividends[i]
            neuron.cumulative_emission += result.dividends[i] * validator_pool

        self.block += self.hp.tempo
        self.epoch += 1
        return result
