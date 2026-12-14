# SubnetForge — Research

Why a local Bittensor subnet simulator is needed, what tooling already exists, and where the gap is. This is the 3 Dec 2026 research snapshot: claims were checked against the live sources and commit hashes recorded below, and anything not verified from a primary source is marked as such. Tooling status can change after that date.

## 1. Bittensor architecture (brief — enough to build a simulator)

Primary sources: https://docs.bittensor.com/ (official documentation) + the `RaoFoundation/subtensor` monorepo, commit `24df82f16984c684f0380344c27c3715995cb1dd` (2 Dec 2026) + `docs/internals/consensus.mdx` in the same monorepo.

- **Subtensor** is a Substrate blockchain (L1). Block time is 12 seconds. The chain's role: record who participates, compute Yuma Consensus, manage neuron registration, and pay out TAO emission. The AI work itself happens **off-chain**, inside subnets.
- **Subnet** = an independent incentive market with a `netuid` (integer). The subnet owner (the registering coldkey) defines the incentive mechanism (off-chain code) and sets hyperparameters. Each subnet has its own token (**alpha**), paired with TAO in a liquidity pool (dTAO). Netuid 0 is the root network (no miners, no alpha).
- **Miner** = a hotkey that produces a commodity (inference, storage, predictions, etc.). **Validator** = a hotkey with enough stake to hold a validator permit; it scores miners by **setting weights**. **Staker** backs a validator with TAO.
- **Subnet capacity**: max 256 neurons (min 64) under Yuma; **2,500 UIDs per mechanism** under Null Consensus (released Oct 2026). Validator permits go to the top neurons by stake (default 128, recalculated every epoch).
- **Registration**: burn TAO (dynamic price — rises with each registration, decays over time; the main anti-Sybil defence) or proof-of-work (optional, if the owner enables it). When a subnet is full, a new registration evicts the lowest-ranked neuron that has passed its **immunity period**.
- **Tempo / epoch**: an epoch ends when the block height reaches `tempo` (default 360 blocks ≈ 72 minutes). `WeightsRateLimit` is 100 blocks (≈ 20 minutes) between weight submissions; `ActivityCutoff` is 5,000 blocks (≈ 16.7 hours) of inactivity before removal.
- **Subnet emission split** (a 5-slot vector `[burn, recycle, owner, validator, miner]`, validated purely in `sdk/python/bittensor/emission_weights.py`): `burn + recycle ≤ 0.33`; `owner ≤ 0.33` (for a leased subnet, the owner share must not fall below the launch default of 18% on mainnet); `validator ≤ 0.50`; `miner ≥ 0.33`; the five slots plus gamma shares sum to exactly one. **Classic default: miner 41% / validator 41% / owner 18%** (seen on the live TTedu SN35 subnet page, bittensor.ai/subnets/35; consistent with the epoch pipeline in `docs/internals/consensus.mdx`).
- **Emission figures are NOT hardcoded**: a secondary article (March 2026) mentions 1 TAO/block ≈ 7,200 TAO/day and a first halving "expected late 2025" — the current halving status is **unverified** from a primary source. SubnetForge does NOT hardcode emission figures; emission per epoch is an input parameter, and the live module (validation phase) reads it from the chain.

### 1.1 Yuma Consensus (the core mechanism being simulated)

Canonical sources: `pallets/subtensor/src/epoch/run_epoch.rs` (1,899 lines; `epoch()`, `epoch_dense()`, `epoch_mechanism()`, `epoch_dense_mechanism()`, `compute_ema_bonds_normal`, `compute_bonds`) + `pallets/subtensor/src/epoch/math.rs` (1,594 lines; fixed-point I32F32/I64F64, `normalize`, `sigmoid_safe`, `is_topk`) + `docs/internals/consensus.mdx` + the independent summary `github.com/dukedorje/narrative-network/docs/protocols/yuma-consensus.md`.

One epoch, step by step:

1. Load the weight matrix `W` (validator `i` → miner `j`; weights are stored on-chain as `u16`, normalised per row to sum to 1.0).
2. **Prerank**: `P_j = Σ_i S_i · W_ij` (normalised validator stake `S_i` × weight).
3. **Consensus weight** (stake-weighted median): `W̄_j = argmax_w (Σ_i S_i · {W_ij ≥ w} ≥ κ)`, with `κ` (kappa) default **0.5** — at least 50% of stake must support a weight level.
4. **Clip**: `W̄_ij = min(W_ij, W̄_j)` — weight above consensus is cut.
5. **Rank**: `R_j = Σ_i S_i · W̄_ij`.
6. **Miner trust**: `T_j = R_j / P_j` (the fraction that survives clipping). **Validator trust (vtrust)**: `T_vi = Σ_j W̄_ij`.
7. **Miner incentive**: `I_j = R_j / Σ_k R_k`.
8. **Bonds**: penalised weight `W̃_ij = (1−β)·W_ij + β·W̄_ij` (β = bonds_penalty, 0.5–1.0); instant bond `ΔB_ij = S_i·W̃_ij / Σ_k S_k·W̃_kj`; EMA `B_ij(t) = α·ΔB_ij + (1−α)·B_ij(t−1)` with α default **0.1** (10% new, 90% history).
9. **Validator dividends**: `D_i = Σ_j B_ij · I_j`.
10. Emission is split according to the 5-slot vector above.

Security guarantee (official documentation): Yuma resists a minority-stake cabal as long as the **honest majority holds the majority of stake** — the stake-weighted median ignores a cabal's low weights on honest miners and clips the cabal's high self-weight on its own bad miners; the cabal loses voting power (through the bonds penalty) as punishment for dishonest voting.

### 1.2 Yuma v2 vs v3 (both must be supported)

Sources: `docs/hyperparameters/yuma3-enabled.mdx` + `docs/hyperparameters/yuma-version.mdx` (monorepo).

- `yuma_version` = 2 (classic) or 3 (Yuma3); it is derived from the `yuma3_enabled` flag, not a switch of its own. The epoch branches on `Yuma3On` (`run_epoch.rs` L372).
- **Classic (off)**: instant bonds `ΔB = W ∘ S` column-normalised, EMA via `compute_ema_bonds_normal`, dividends `d_i = Σ_j B_ij × I_j`.
- **Yuma3 (on)**: bonds are read as fixed proportions (`get_bonds_fixed_proportion`, no column normalisation), EMA via `compute_bonds` — this is where `liquid_alpha_enabled` can substitute per-pair alpha rates — and dividends are the row-sum of normalised EMA bonds × incentive, scaled by each validator's active stake, then renormalised. Liquid alpha (parameters `alpha_low`, `alpha_high`, `alpha_sigmoid_steepness`) **applies only when this flag is on**.

### 1.3 Null Consensus (released Oct 2026 — must be supported)

Sources: `docs/guides/null-consensus.mdx` (16,839 bytes, monorepo) + the Beam/Subnet 105 announcement (Oct 2026).

- An opt-in alternative to Yuma. The participant with the **highest stake weight becomes the sole validator** allowed to submit weights; the protocol uses those weights to determine miner rewards. No consensus step, no bonds computation.
- Capacity rises from 256 to **2,500 participants per mechanism** (a total weight-row budget of 2,500 divided by the number of mechanisms).
- Yuma remains the default; the subnet owner chooses Null. A proof-of-work registration option was also added (miners can join without paying TAO up front).
- Implication for SubnetForge: Null is far simpler to simulate — and since it was only released in Oct 2026, tooling for it practically does not exist. Supporting Yuma v2 + v3 + Null in a single engine is a strong differentiator.

## 2. Tooling that already exists (complete map)

### 2.1 MockSubtensor (SDK v10) — died with v10

- Old location: `bittensor/utils/mock/subtensor_mock.py` in the `opentensor/bittensor` repo (v10.5.0, last commit 10 Jul 2026, commit message: *"Add deprecation notice: development moved to the subtensor monorepo"*). The `MockSubtensor` class — a `Subtensor` subclass with in-memory `chain_state` (accounts, stake, subnets), `force_register_neuron` (inject neurons without PoW/recycle cost), `create_subnet`. It was used by SDK integration tests to verify registration and metagraph-sync logic without a network.
- **Status in v11: REMOVED.** Verbatim evidence from `sdk/python/bittensor/__init__.py:255` (monorepo): `"MockSubtensor": "removed — test against a local node instead"`. The official migration docs (bittensor.com/docs/migration) say the same: `Subtensor(..., mock=True)` / `MockSubtensor` → gone, *"test against a local node"*.
- Limitations even while it was alive: only a chain-state stub for neuron unit tests — **no epoch simulation, no Yuma, no adversarial scenarios, no network conditions, no reports**. And it only worked with the now-dead v10 API.

### 2.2 SDK v11 (monorepo `RaoFoundation/subtensor`, `sdk/python`, version `11.3.8.dev0`)

- The unified `bittensor` 11.x package replaces SDK v10 + `btcli` v9. The `Subtensor` class (±165 methods) was **removed**; replaced by small clients + typed reads + a catalogue of **intents** executed through a `plan`/`execute` pipeline. All transactions are intent dataclasses (`bt.Transfer`, `bt.AddStake`, `bt.SetWeights`, …).
- **No simulate/test/mock/scenario/bench commands in btcli v11** — verified by reading `sdk/python/bittensor/cli/commands/` (25 modules: addresses, axon, collateral, commitments, config, crowd, evm, extension, gamma, lock, misc, multisig, proxy, root, root_move, root_swap, services, stake, subnet_emission, subnets, sudo, timelock, upgrade, wallet, weights). None of them relates to simulation.
- **No simulator in the SDK.** SDK tests use golden fixtures recorded from a live localnet (offline test transport, `sdk/python/tests/conftest.py`) and E2E tests use `subtensor-localnet` Docker + `TestSubnet` utilities.
- **Important precedent — `sdk/python/bittensor/emission_weights.py` (645 lines, pure Python, no chain access):** the SDK itself ships a pure-Python mirror of on-chain validation (the 5-slot emission vector + all caps + root-share baseline logic). SubnetForge extends this pattern from *static validation* to a *full dynamic epoch simulator*. The pattern is already accepted by the SDK team itself.
- Modules SubnetForge will use in the validation phase (read-only): `hyperparams.py` (reads live hyperparameters), `metagraph.py` (573 lines), `reads/`, `client.py` (764 lines).

### 2.3 subtensor-localnet (the only official local-testing route)

Source: https://www.bittensor.com/docs/guides/local-development

- Docker image `ghcr.io/raofoundation/subtensor-localnet` (tags `devnet` / `testnet` / `main` / `sha-<commit>` / `v<spec_version>`). Fast-blocks mode 0.25 s (default) or 12 s blocks. The Alice dev account is pre-funded; the `pow-faucet` feature gives **1,000 TAO per call** (a constant in `pallets/subtensor/src/subnets/registration.rs`). A fresh localnet contains subnet 0 (root) + subnet 1. Network `local` = `ws://127.0.0.1:9944`.
- **Limitations vs SubnetForge**: needs Docker + a full node (heavy, slow for fast iteration); provides NO ready-made adversarial scenarios, no network-condition simulation (latency/churn/partitions), no consensus-anomaly detection, and no pass/fail reports. Localnet answers "is my transaction valid", not "is my incentive mechanism robust against a colluding cabal over 50 epochs".

### 2.4 Per-subnet simulators (bespoke — not a general framework)

| Project | Form of simulation | Status |
|---|---|---|
| Constantinople SN97 (`unarbos/distil`, `sim/test_full.py`) | End-to-end simulation of ONE subnet's logic: KL divergence, winner-take-all weighting, EMA smoothing, state persistence. Mock GPU + chain. | Bespoke for SN97; not a reusable tool. |
| TAU subnet (HackQuest, `karagozemin/TAU-Subnet`) | Simulator for TAU's own scoring: 5 miner archetypes × 10 epochs, 22 unit tests, FastAPI server. Includes cosine-similarity collusion detection + a slashing engine for TAU. | Bespoke for TAU; a Track 1 subnet project from a previous ideathon, not a Track 2 tool. |
| ROA subnet v3 (`roa-network/roa-subnet`, created 29 Nov 2026) | In-memory demo: one month of the ROA mechanism (members, jobs, escrow, judge marks, penalties, appeals, weights) — no network/key/coin. | Bespoke for ROA; a demo, not a framework. |
| Validator template (old subnet template, e.g. `safe-scan-ai/cancer-ai`) | Mock wallet/neuron/metagraph for unit-testing ONE validator. | Bespoke per subnet; the template itself was archived 10 Jul 2026. |

Conclusion: **every serious subnet writes its own simulator from scratch, for its own mechanism.** There is not a single general (subnet-agnostic) framework that can be reused.

### 2.5 Adjacent tools (not direct competitors)

- **metagraphed** (`api.metagraph.sh`): a live registry + MCP for the application layer — find subnets, check health, read API schemas, call subnet APIs. A different lane: integration/calling, not incentive-mechanism testing. Useful as a **live data source** for SubnetForge validation (real subnet parameters), not a competitor.
- **TAOStats / explorers / dashboards** (TAO Stats, TAO Flute, TAO Daily, Subnet Alpha, TAO Explorer): on-chain monitoring + analytics. Observation, not simulation.
- **Subnet template** (`opentensor/bittensor-subnet-template`): **archived 10 Jul 2026** — targets SDK v10 + the Axon/Dendrite/Synapse stack **removed in v11**. New subnets use Bittensor 11 + signed requests (plain HTTP + hotkey-signed headers). v10-era tooling no longer applies.

### 2.6 Name + PyPI checks

- Web/GitHub search for `"subnetforge"`, `"yuma simulator"`, `"tao simulator"`, `"bittensor subnet simulator"`, `"bittensor simulator testing framework"`: **no project with that name or function**.
- PyPI: `pypi.org/pypi/subnetforge/json` → **404** (no package); `pypi.org/pypi/bittensor-simulator/json` → **404**. The name `subnetforge` is free; no similar tool is published on PyPI.

## 3. Conclusion: the gap is real

**SubnetForge is worth building.** The reason is not merely "nobody has built one" — it is the structural v10 → v11 shift:

1. **v11 removed the only offline testing path** (MockSubtensor) and the official docs replace it with "test against a local node" — i.e. Docker + a full node. SubnetForge restores the lost offline path, for the stack that is current.
2. **There is no general simulator** — only bespoke per-subnet simulators (SN97, TAU, ROA) and the official localnet (heavy, no scenarios).
3. **Null Consensus (Oct 2026) + Yuma3 have practically no tooling** — both are new; a simulator that supports Yuma v2 + v3 + Null in one engine is a differentiator nobody else has.

### What must be built — not a thin wrapper

1. **A pure-Python, subnet-agnostic Yuma epoch engine** — a faithful reimplementation of `run_epoch.rs` (v2 + v3 + Null), parameterised by hyperparameters read from the live chain/testnet; zero infrastructure (no Docker/node), milliseconds per epoch.
2. **An adversarial scenario library** — executable, measurable attack archetypes: colluding cabal, Sybil ring, weight-copying, lowballing honest miners, stake concentration, churn/registration/eviction, offline validators/partitions, latency. Measurable output: emission share captured by the cabal, collapse of trust/consensus, and so on.
3. **Network-condition simulation** — latency, validator downtime, churn, partitions (a subset of validators offline), tempo/epoch stepping.
4. **Consensus-anomaly detection + reports** — per-epoch metrics (incentive/trust/consensus distributions, Gini, cabal share), anomaly flags (trust below threshold, consensus collapse, bonds concentration), JSON/Markdown reports + a pass/fail gate for CI.
5. **Live calibration (read-only)** — pull hyperparameters + metagraph snapshots from testnet (`wss://test.finney.opentensor.ai:443`, the documented testnet endpoint) or localnet, replay them through the simulator, and compare simulated vs actual emission (validation).

## 4. Known limitations (stated honestly)

- **Fidelity (the largest risk).** Rust uses I32F32/I64F64 fixed-point; Python uses float64. Bit-for-bit equivalence is NOT claimed in v1. The claim that stands is "economically equivalent within tolerance", demonstrated through golden tests (vectors from documented examples + documented behaviour) and validation against localnet/testnet in the live-validation phase. u16 weight quantisation must be replicated exactly (on-chain weights are normalised u16).
- **Yuma v3 ships without liquid alpha in v1.** The Yuma3 bond path is implemented; liquid alpha (`alpha_low`, `alpha_high`, `alpha_sigmoid_steepness`) is a documented extension, not part of v1.
- **In v1, each neuron is either a miner or a validator.** A neuron does not act as both in the same simulation.
