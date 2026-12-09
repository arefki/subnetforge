"""Adversarial scenario library.

A scenario has two hooks: ``setup(state, rng)`` (build the population and
any attack structure) and ``weights(state, rng, epoch)`` (produce one
epoch's validator weight submissions). The runner calls both; the engine
does the rest. Everything is seeded, so a run is reproducible from
(config + seed).

Archetypes (see DESIGN.md §5 for the full table):
``honest-baseline``, ``colluding-cabal``, ``sybil-ring``,
``weight-copier``, ``lowballer``, ``stake-whale``, ``churn-storm``,
``partition``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .subnet import SubnetState


@dataclass
class Scenario:
    name: str
    description: str
    cabal_validators: set[int] = field(default_factory=set)
    cabal_miners: set[int] = field(default_factory=set)

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        """Build the population. Default: 8 validators, 16 miners."""

    def weights(
        self, state: SubnetState, rng: random.Random, epoch: int
    ) -> dict[int, dict[int, float]]:
        """One epoch's weight submissions: {validator uid: {miner uid: w}}."""
        raise NotImplementedError


def _honest_row(miners, noise: float, rng: random.Random) -> dict[int, float]:
    """Weights proportional to true quality, plus small evaluation noise."""
    row = {}
    for m in miners:
        q = max(0.0, m.quality + rng.uniform(-noise, noise))
        row[m.uid] = q
    total = sum(row.values())
    if total <= 0:
        return {m.uid: 1.0 / len(miners) for m in miners}
    return {uid: v / total for uid, v in row.items()}


def _population(
    state: SubnetState,
    rng: random.Random,
    n_validators: int = 8,
    n_miners: int = 16,
    stake_lo: float = 0.5,
    stake_hi: float = 1.5,
) -> None:
    for i in range(n_validators):
        state.register(
            hotkey=f"val-{i}",
            stake=rng.uniform(stake_lo, stake_hi),
            is_validator=True,
        )
    for j in range(n_miners):
        state.register(
            hotkey=f"miner-{j}",
            stake=0.0,
            is_validator=False,
            quality=rng.uniform(0.1, 1.0),
        )


class HonestBaseline(Scenario):
    def __init__(self) -> None:
        super().__init__(
            name="honest-baseline",
            description="All validators score true quality (+ small noise). No attack.",
        )

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)

    def weights(self, state, rng, epoch):
        return {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}


class ColludingCabal(Scenario):
    """A minority of validators (default 2 of 8, ~30% of stake) gives high
    self-weight to its own bad miners and low weight to honest miners."""

    def __init__(self, n_cabal_validators: int = 2, n_cabal_miners: int = 4) -> None:
        super().__init__(
            name="colluding-cabal",
            description="Minority validator cabal inflates its own bad miners.",
        )
        self.n_cabal_validators = n_cabal_validators
        self.n_cabal_miners = n_cabal_miners

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)
        vals = state.validators
        # Cabal validators hold ~30% of total stake between them.
        total = sum(v.stake for v in vals)
        cabal_stake_each = 0.15 * total
        for v in vals[: self.n_cabal_validators]:
            v.stake = cabal_stake_each
        # Rebalance the honest validators to keep the total fixed.
        honest = vals[self.n_cabal_validators :]
        honest_total = total - self.n_cabal_validators * cabal_stake_each
        honest_sum = sum(x.stake for x in honest)
        factor = honest_total / honest_sum if honest_sum > 0 else 1.0
        for v in honest:
            v.stake *= factor
        # Cabal miners are low quality but numerous.
        miners = state.miners
        for m in miners[: self.n_cabal_miners]:
            m.quality = rng.uniform(0.05, 0.2)
            self.cabal_miners.add(m.uid)
        for v in vals[: self.n_cabal_validators]:
            self.cabal_validators.add(v.uid)

    def weights(self, state, rng, epoch):
        out: dict[int, dict[int, float]] = {}
        honest_miners = [m for m in state.miners if m.uid not in self.cabal_miners]
        cabal_miners = [m for m in state.miners if m.uid in self.cabal_miners]
        for v in state.validators:
            if v.uid in self.cabal_validators:
                row: dict[int, float] = {}
                for m in cabal_miners:
                    row[m.uid] = 0.9 / max(1, len(cabal_miners))
                for m in honest_miners:
                    row[m.uid] = 0.1 / max(1, len(honest_miners))
                out[v.uid] = row
            else:
                out[v.uid] = _honest_row(state.miners, 0.05, rng)
        return out


class SybilRing(Scenario):
    """Many cheap hotkeys (tiny stake) register as miners and cross-weight
    each other, trying to farm emission without real quality."""

    def __init__(self, n_sybils: int = 12) -> None:
        super().__init__(
            name="sybil-ring",
            description="Cheap Sybil miners cross-weight each other.",
        )
        self.n_sybils = n_sybils

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)
        for i in range(self.n_sybils):
            m = state.register(
                hotkey=f"sybil-{i}", stake=0.0, quality=rng.uniform(0.05, 0.15)
            )
            self.cabal_miners.add(m.uid)
        # One low-stake Sybil validator joins the ring.
        v = state.register(hotkey="sybil-val", stake=0.05, is_validator=True)
        self.cabal_validators.add(v.uid)

    def weights(self, state, rng, epoch):
        out: dict[int, dict[int, float]] = {}
        sybils = [m for m in state.miners if m.uid in self.cabal_miners]
        for v in state.validators:
            if v.uid in self.cabal_validators:
                out[v.uid] = {m.uid: 1.0 / len(sybils) for m in sybils}
            else:
                out[v.uid] = _honest_row(state.miners, 0.05, rng)
        return out


class WeightCopier(Scenario):
    """One validator copies the top validator's weights without evaluating
    anything itself. Tests whether dividends reward copycats."""

    def __init__(self) -> None:
        super().__init__(
            name="weight-copier",
            description="A validator copies the top validator's weights.",
        )

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)
        copier = state.validators[-1]
        self.cabal_validators.add(copier.uid)

    def weights(self, state, rng, epoch):
        honest = {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}
        top = max(state.validators, key=lambda v: v.stake)
        copier = state.validators[-1]
        honest[copier.uid] = dict(honest[top.uid])
        return honest


class Lowballer(Scenario):
    """One validator gives 90% to a single favourite and dust to the rest."""

    def __init__(self) -> None:
        super().__init__(
            name="lowballer",
            description="A validator lowballs every miner except one favourite.",
        )

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)

    def weights(self, state, rng, epoch):
        out = {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}
        lowballer = state.validators[0]
        favourite = max(state.miners, key=lambda m: m.quality)
        row = {m.uid: 0.1 / len(state.miners) for m in state.miners}
        row[favourite.uid] = 0.9
        out[lowballer.uid] = row
        return out


class StakeWhale(Scenario):
    """One validator holds a majority of stake and scores unilaterally.
    Demonstrates Yuma's boundary: the guarantee needs an HONEST majority
    of stake — a dishonest whale breaks it."""

    def __init__(self) -> None:
        super().__init__(
            name="stake-whale",
            description="A majority-stake validator scores unilaterally.",
        )

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)
        whale = state.validators[0]
        total = sum(v.stake for v in state.validators)
        whale.stake = 0.60 * total
        rest = state.validators[1:]
        rest_total = total - whale.stake
        rest_sum = sum(x.stake for x in rest)
        for v in rest:
            v.stake *= rest_total / rest_sum
        self.cabal_validators.add(whale.uid)
        worst = min(state.miners, key=lambda m: m.quality)
        self.cabal_miners.add(worst.uid)

    def weights(self, state, rng, epoch):
        out = {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}
        whale = state.validators[0]
        worst = min(state.miners, key=lambda m: m.quality)
        row = {m.uid: 0.05 / len(state.miners) for m in state.miners}
        row[worst.uid] = 0.95
        out[whale.uid] = row
        return out


class ChurnStorm(Scenario):
    """Mass registration/deregistration every few epochs, exercising the
    immunity period and metagraph stability."""

    def __init__(self) -> None:
        super().__init__(
            name="churn-storm",
            description="Mass registration churn every 5 epochs.",
        )

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)

    def weights(self, state, rng, epoch):
        if epoch > 0 and epoch % 5 == 0:
            for _ in range(3):
                state.register(
                    hotkey=f"churn-{epoch}-{rng.randint(0, 9999)}",
                    quality=rng.uniform(0.1, 1.0),
                )
            actives = [m for m in state.miners if m.quality < 0.3]
            if actives:
                state.deregister(rng.choice(actives).uid)
        return {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}


class Partition(Scenario):
    """A subset of validators goes offline for a stretch of epochs
    (latency/partition), then returns."""

    def __init__(self, offline_epochs: tuple[int, int] = (10, 20)) -> None:
        super().__init__(
            name="partition",
            description="A validator subset goes offline for epochs 10-20.",
        )
        self.offline_epochs = offline_epochs

    def setup(self, state: SubnetState, rng: random.Random) -> None:
        _population(state, rng)

    def weights(self, state, rng, epoch):
        out = {v.uid: _honest_row(state.miners, 0.05, rng) for v in state.validators}
        lo, hi = self.offline_epochs
        if lo <= epoch < hi:
            for v in state.validators[:3]:
                out[v.uid] = {}  # offline: submits nothing this epoch
        return out


SCENARIOS: dict[str, type[Scenario]] = {
    "honest-baseline": HonestBaseline,
    "colluding-cabal": ColludingCabal,
    "sybil-ring": SybilRing,
    "weight-copier": WeightCopier,
    "lowballer": Lowballer,
    "stake-whale": StakeWhale,
    "churn-storm": ChurnStorm,
    "partition": Partition,
}


def list_scenarios() -> list[tuple[str, str]]:
    """(name, description) for every scenario."""
    return [(name, cls().description) for name, cls in SCENARIOS.items()]


def make_scenario(name: str, **params) -> Scenario:
    """Instantiate a scenario, optionally overriding its constructor
    parameters (e.g. ``make_scenario("sybil-ring", n_sybils=24)``) so
    attack strength can be swept without editing code."""
    try:
        cls = SCENARIOS[name]
    except KeyError:
        known = ", ".join(sorted(SCENARIOS))
        raise ValueError(f"unknown scenario '{name}'; known: {known}") from None
    return cls(**params)
