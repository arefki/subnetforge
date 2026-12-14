# SubnetForge — Design

A subnet builder should be able, in **a single command and without Docker, a node, or TAO**, to answer: *"is my incentive mechanism robust against a colluding cabal, a Sybil ring, and dead validators over 50 epochs — and how much emission leaks if it is not?"* This document describes how SubnetForge is built to answer that. The research behind it is in `research.md`.

## 1. Design goal

One command, zero infrastructure, a measurable answer: run an incentive mechanism against adversarial scenarios for N epochs and read exactly how much emission leaks, in a report CI can gate on.

## 2. Stack — choices and reasons

| Choice | Reason |
|---|---|
| **Python 3.10+**, core **stdlib only** (no numpy in core) | Bittensor's ecosystem is Python (its SDK is Python); subnet developers already use Python; zero installs = a 30-second demo; full determinism without heavy dependencies. `numpy` is only optional later, for vectorisation (not v1). |
| **Float64 + explicit u16 quantisation** | Rust uses I32F32/I64F64 fixed-point; the pinned testnet replay measured miner incentive within 1 u16 per UID, while also exposing material bond-state differences. Weights are stored as `u16` like on-chain (per-row normalisation → sums to 1.0), so quantisation behaviour is replicated. The claim is incentive-validated on that pinned sample, NOT bit-identical or payout-faithful (see `docs/live-validation.md`). |
| **Seeded RNG everywhere** | Every run is reproducible from (config + seed). Without this, stress-test results cannot be argued about or CI-gated. |
| **`src/` layout** | Modern Python standard (`pyproject.toml`, `src/subnetforge/`); easy to publish to PyPI later; tests separate in `tests/`. |
| **CLI `subnetforge` (argparse, stdlib)** | No external CLI framework; `run`, `scenarios`, `demo` (live replay is a Python module, not a CLI command). |
| **JSON + Markdown reports** | JSON for the CI gate (non-zero exit on anomaly), Markdown for humans + demos. |
| **MIT licence** | The repository is open-source. MIT maximises adoption. |
| **No Bittensor dependency in core** | Core never imports `bittensor` — it runs without the SDK, without a node, without a network. `live_replay.py` is offline and stdlib-only; only the optional fetch example uses SDK v11, read-only. This also keeps unit tests fast and deterministic. |

What is NOT used (and why): Rust (more bit-faithful, but slower builds + harder for Python subnet developers to extend); Docker/localnet in core (heavy — precisely the problem this tool solves); numpy in v1 (an install dependency; pure float64 is fast enough for 256 neurons × hundreds of epochs).

## 3. Module architecture

```
subnetforge/
├── pyproject.toml            # stdlib-only, python>=3.10, entry point `subnetforge`
├── README.md                 # quickstart, examples, architecture, limitations
├── LICENSE (MIT)
├── src/subnetforge/
│   ├── __init__.py           # __version__, main exports
│   ├── yuma.py               # Yuma epoch engine, v2 (classic) + v3 (Yuma3)
│   │                         #   consensus_weight (stake-weighted median, κ)
│   │                         #   clip, rank, trust, vtrust, bonds EMA, dividends, incentive
│   │                         #   + u16 quantisation + row normalisation
│   ├── null.py               # Null Consensus epoch engine (single top-stake validator)
│   ├── subnet.py             # SubnetState: neuron (uid, hotkey, stake, miner/validator),
│   │                         #   weight matrix, bonds, hyperparameters, epoch stepping,
│   │                         #   registration/eviction (immunity period), tempo
│   ├── scenarios.py          # Miner/validator archetypes + network conditions:
│   │                         #   HonestBaseline, ColludingCabal, SybilRing, WeightCopier,
│   │                         #   Lowballer, StakeWhale, ChurnStorm, Partition (validators offline)
│   ├── runner.py             # Runner: run N epochs over (state + scenario),
│   │                         #   collect per-epoch metrics, detect anomalies
│   ├── metrics.py            # Metrics: Gini, cabal emission share, trust/consensus min/mean,
│   │                         #   bonds concentration, churn, liveness
│   ├── report.py             # JSON + Markdown reports, anomaly flags, pass/fail gate
│   ├── cli.py                # `subnetforge run|scenarios|demo`
│   └── live_replay.py        # offline replay of a pinned public-chain snapshot
└── tests/
    ├── test_yuma.py          # golden tests: honest symmetry, minority-cabal clip, trust, bonds EMA
    ├── test_null.py          # Null: only the top-stake validator decides weights
    ├── test_scenarios.py     # scenarios run end-to-end, deterministic (same seed → same result)
    ├── test_report.py        # reports + pass/fail gate
    ├── test_u16.py           # weight quantisation edges
    ├── test_cli_burn.py      # CLI parameters, comparison, burn model
    ├── test_m3_reports_cli.py # saved comparisons and clean input errors
    ├── test_examples.py      # documented Python examples
    └── test_live_replay.py   # pinned testnet incentive regression
```

### Contracts between modules

- `yuma.epoch(weights, stakes, bonds_prev, hp=None) -> EpochResult` — a pure function: given a weight matrix + stakes + previous bonds, it returns the new incentive/dividends/trust/bonds. No I/O, no RNG. This is what the golden tests lock down.
- `subnet.SubnetState` — the sole owner of mutable state (neurons, stake, bonds, block). Scenarios only read state and propose weights/actions through a narrow interface (`set_weights(validator, weights)`, `register(...)`); an offline validator is modelled by submitting no weights for that epoch.
- `runner.run(config)` — fully deterministic (the config carries scenario, epochs, seed, and hyperparameters); returns a `RunResult` (per-epoch metrics + anomalies + summary).
- `report` never changes results — it only formats them and scores thresholds.

## 4. Epoch engine — specification (from `run_epoch.rs` + `docs/internals/consensus.mdx`)

### Yuma v2 (classic)

Input per epoch: weight matrix `W` (validator × miner, normalised u16), stake `S` (normalised), bonds `B(t-1)`, hyperparameters (`kappa` default 0.5; `bonds_penalty` β default 0.5; `bonds_moving_avg` α default 0.1; 5-slot emission vector).

1. Prerank `P_j = Σ_i S_i·W_ij`.
2. Consensus weight `W̄_j` = stake-weighted median at threshold κ (cumulative stake as weights sorted descending reaches `1−κ`).
3. Clip `W̄_ij = min(W_ij, W̄_j)`.
4. Rank `R_j = Σ_i S_i·W̄_ij`; trust `T_j = R_j/P_j`; vtrust `Tv_i = Σ_j W̄_ij`.
5. Incentive `I_j = R_j/Σ_k R_k`.
6. Penalised weight `W̃_ij = (1−β)·W_ij + β·W̄_ij`; instant bond `ΔB_ij = S_i·W̃_ij/Σ_k S_k·W̃_kj`; EMA `B(t) = α·ΔB + (1−α)·B(t−1)`.
7. Dividends `D_i = Σ_j B_ij·I_j`.
8. Per-epoch emission is split by the 5-slot vector (burn/recycle/owner/validator/miner) — a parameter, not hardcoded. Default split: miner 0.41 / validator 0.41 / owner 0.18.

### Yuma v3 (flag `yuma3_enabled`)

The differences are only in steps 6–7: bonds are read as fixed proportions (no column normalisation), EMA goes through the `compute_bonds` path (this is where liquid alpha can apply — v1 implements the Yuma3 path **without** liquid alpha, with liquid alpha as a documented extension), EMA toward penalised weights (not stake-scaled), dividends = row-sum of column-normalised EMA bonds × incentive, scaled by each validator's active stake, then renormalised. The engine picks the path via the `yuma_version` flag (2/3) in the config.

### Null Consensus

A single validator (highest stake weight) sets all weights; no consensus clipping, no bonds. Emission follows that validator's weights (with the same slot split). Capacity up to 2,500 UIDs.

### Quantisation & tolerance (stated honestly in the README)

- Weights are stored as `u16` (0–65535) like on-chain; float→u16 conversion uses the documented max-upscale normalisation in `epoch/math.rs` (`vec_max_upscale_to_u16`, `vec_u16_max_upscale_to_u16`).
- Core computation uses float64; the v1 claim is economic equivalence within tolerance (default 1e-6 relative on incentive), not bit-identical to Rust fixed-point. Golden tests lock documented behaviour (not Rust bits).
- In v1, each neuron is either a miner or a validator.

## 5. Scenario library (v1)

| Scenario | What it tests | Key metrics |
|---|---|---|
| `honest-baseline` | All validators score true quality; no attack. | Incentive distribution vs quality (correlation), trust ≈ 1. |
| `colluding-cabal` | A minority validator cabal gives high self-weight to its bad miners + low weight to honest miners. | Cabal emission share vs cabal stake share; honest-miner trust; whether Yuma clipping holds the cabal. |
| `sybil-ring` | Many cheap hotkeys (small stake) register as miners + validators that score each other. | Registration cost (burn) vs emission captured; how well burn works as a defence. |
| `weight-copier` | A validator copies the top validator's weights (no evaluation of its own). | Whether the copier earns dividends without doing work (bonds attach to the same miners). |
| `lowballer` | A validator gives low weight to all miners except one favourite. | Impact on consensus weight + trust. |
| `stake-whale` | One validator holds majority stake and scores unilaterally. | Whether an honest stake majority is still required — a demonstration of Yuma's guarantee boundary (the honest majority must hold the stake). |
| `churn-storm` | Mass registration/eviction + immunity period. | Metagraph stability; whether good newcomers get emission in time. |
| `partition` | A subset of validators offline for several epochs (latency/partition). | Liveness: epochs keep running; impact on consensus when validators return. |

Each built-in scenario is a Python archetype driven by `RunConfig` (scenario, epochs, seed, hyperparameters). A public registration function for user-written scenarios is future work; this version accepts the eight registered names. The `demo` command compares the honest baseline and the colluding cabal side by side; `run` supports `--epochs N --seed S` for any single scenario.

## 6. Validation & golden tests

1. **Golden tests from the documentation**: the symmetric case (all validators agree → incentive proportional to quality; trust = 1); the minority-cabal case (high self-weight clipped to consensus; cabal emission share ≤ the share the majority supports); Yuma3 vs v2 on the same minimal example (dividends differ when validators disagree — per the hyperparameter docs); the Null case (one top-stake validator decides everything).
2. **Determinism**: the same seed → byte-identical (JSON) across two runs.
3. **Live validation (read-only, pinned sample)**: five public testnet epochs were replayed from pre-epoch rows, stake, bonds, and hyperparameters. Mechanism-0 incentive, consensus and bonds matched within 1 u16; limits are reported in `docs/live-validation.md`, not hidden. This does not establish mainnet, liquid-alpha, Null, multi-mechanism, or final-payout fidelity.
4. **CI gate**: unit tests (`unittest`) + demo/gate smoke tests; `subnetforge run --fail-on-anomaly`.

## 7. Roadmap (phases, no dates)

| Phase | Milestone | Delivered |
|---|---|---|
| **1 — Engine** | Yuma epoch engine | `yuma.py` (v2+v3) + `null.py` + `subnet.py` + green golden tests |
| **2 — Scenarios** | Adversarial scenarios | `scenarios.py` (8 scenarios) + `runner.py` + `metrics.py` |
| **3 — Reports + CLI** | Reports and CLI | `report.py` (JSON/Markdown + gate) + complete `cli.py`; first internal demo (cabal caught) |
| **4 — Docs + examples** | Documentation and examples | Complete README, example subnet (config + results), polish; public GitHub repo |
| **5 — Live validation (read-only)** | Calibration against the chain | `live_replay.py`, pinned testnet snapshot, discrepancies reported; bond semantics remain the next fidelity target |
| **6 — Demo + pitch** | Demo and pitch | Screen-only walkthrough video + pitch deck/summary (go-to-market) |
| **7 — Submit** | Submission | Submit well ahead of the deadline, with buffer days |

## 8. Distribution

- **Users**: every Bittensor subnet builder (100+ active subnets; dozens of new subnets each year) + incentive-mechanism auditors + subnet teams preparing for testnet.
- **Distribution**: PyPI (`subnetforge`), GitHub, documentation; CI integration (GitHub Action: `subnetforge run --fail-on-anomaly` on every PR that changes the incentive mechanism).
- **Later paths (roadmap, not a revenue claim)**: v1 is free and open-source. Later possibilities include paid support, incentive-mechanism audits, and hosted replay over live snapshots.
