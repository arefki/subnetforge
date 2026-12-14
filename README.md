# SubnetForge

**Local Bittensor subnet simulator — stress-test your incentive mechanism before testnet.**

Spin up a mock subnet on your laptop, simulate network conditions, and attack
your own incentive mechanism with colluding cabals, Sybil rings, weight-copiers
and churn storms — then read exactly how much emission leaks, in a report your
CI can gate on. No Docker, no node, no TAO, no wallet.

Built for the **2026 Bittensor Global Hackathon** (HackQuest), Track 2:
Developer Tools & Infrastructure.

## Why this exists

Bittensor 11 removed the SDK's only offline testing path: `MockSubtensor` is
gone (`"removed — test against a local node instead"`), and the official
replacement is a full local chain in Docker (`subtensor-localnet`). That
answers "is my transaction valid" — not "is my incentive mechanism robust
when a cabal colludes for 50 epochs".

SubnetForge is the missing layer: a **pure-Python, subnet-agnostic Yuma epoch
engine** (Yuma v2 + v3 + Null Consensus) with an adversarial scenario library,
network-condition simulation, consensus-anomaly detection, and JSON/Markdown
reports.

## Quickstart (30 seconds)

```bash
git clone https://github.com/arefki/subnetforge.git
cd subnetforge
pip install -e .                            # stdlib only — no other dependencies
subnetforge demo --seed 7                  # honest baseline vs colluding cabal
subnetforge run --scenario colluding-cabal --epochs 50 --seed 7
subnetforge run --scenario sybil-ring --epochs 50 --out report.json --md report.md
subnetforge run --scenario sybil-ring --epochs 50 --seed 7 --compare --registration-burn 0.05
                                            # attack vs honest baseline, Sybil priced in burn
subnetforge run --scenario colluding-cabal --param n_cabal_validators=3 --compare
                                            # sweep attack strength without code edits
subnetforge scenarios                       # list all scenarios
```

Without installing, run the same commands with `PYTHONPATH=src python3 -m subnetforge.cli` in place of `subnetforge` (e.g. `PYTHONPATH=src python3 -m subnetforge.cli demo --seed 7`). Requires Python 3.10+.

## Demo output (real, 3 Dec 2026 — 50 epochs, seed 7)

```
| Metric | Honest baseline | Colluding cabal |
|---|---|---|
| Mean trust | 0.966 | 0.758 |
| Min trust | 0.829 | 0.063 |
| Cabal emission share (mean) | 0.0% | 9.0% |
| Cabal stake share | 0.0% | 30.0% |
| Quality~incentive corr | 0.999 | 0.997 |
| Anomalies | 0 | 50 |
```

The cabal holds ~30% of stake and gives its bad miners 90%+ self-weight.
Yuma's κ-median clipping holds them to 9.0% of emission — the gap between
the two columns is the mechanism working. The gate (`--fail-on-anomaly`)
passes the honest run (exit 0) and fails the cabal run (exit 1, min trust
0.063 < 0.5).

## Tests

Stdlib `unittest`, no pytest needed:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
# 74 tests, all green (15 Dec 2026)
```

Golden tests hand-derive expected numbers from the documented pipeline
(e.g. the cabal-clipping case: consensus 0.9/0.1, incentive 0.63/0.73,
trust 1.0 / 0.10/0.37, cabal dividends ~0.096). One golden test caught a
wrong expectation in the test itself (instant bonds are column-normalised,
so a symmetric case gives ⅓ per validator, not the weight row) — the
engine was right; the test was fixed and the correction is documented
in the test comment.

## Worked examples

Three scripts run from a fresh clone after `pip install -e .`:

```bash
python3 examples/example_subnet.py       # one synthetic config, four cases
python3 examples/sweep_attack_strength.py # cabal size, then kappa
python3 examples/ci_gate.py              # honest control passes, cabal fails
```

[docs/examples.md](docs/examples.md) shows the reproduced output and what
each table can support. [docs/guide.md](docs/guide.md) covers every CLI
option, scenario parameter, exit code, report field, and the Python API.

## What it simulates

- **Yuma Consensus, faithfully**: stake-weighted κ-median consensus weight,
  clipping, trust/vtrust, bonds EMA (α), bonds penalty (β), dividends,
  incentive — reimplemented from `pallets/subtensor/src/epoch/run_epoch.rs`
  (RaoFoundation/subtensor). Supports **Yuma v2 (classic), Yuma v3**
  (`yuma3_enabled`, different bond/dividend math), and **Null Consensus**
  (single top-stake validator, up to 2,500 UIDs).
- **Scenarios**: `honest-baseline`, `colluding-cabal`, `sybil-ring`,
  `weight-copier`, `lowballer`, `stake-whale`, `churn-storm`, `partition`
  — measured results in [docs/scenarios.md](docs/scenarios.md).
- **Network conditions**: validator downtime, churn/registration/eviction
  (immunity period), tempo/epoch stepping.
- **Reports**: per-epoch metrics (incentive/trust/consensus distributions,
  Gini, cabal emission share, bond concentration), anomaly flags, and a
  pass/fail gate for CI (`--fail-on-anomaly`, with CLI-tunable capture,
  trust, and quality-correlation thresholds). `--compare` is included in
  saved JSON and Markdown reports, alongside scenario parameters and
  attacker burn/capture/net/breakeven economics.

## Fidelity — stated honestly

- The chain computes in fixed point (I32F32/I64F64) and stores weights as
  `u16`. This engine uses float64 with **explicit u16 quantisation** of
  weight rows. It is NOT bit-identical to the chain. In a pinned replay of
  five public testnet epochs, mechanism-0 incentive, consensus and stored
  bonds matched within 1 u16, including disagreeing validator rows;
  dividends/trust also matched on the four single-mechanism epochs. Final
  payout fidelity is not claimed. See
  [`docs/live-validation.md`](docs/live-validation.md).
- Emission per epoch is a **parameter**, not a hardcoded chain value.
  The live replay compares normalized Yuma outputs; it does not validate
  the chain emission schedule or final token payouts.
- Yuma v3 is implemented per the documented branch (no liquid alpha in v1;
  liquid alpha is a documented extension).
- A neuron is miner *or* validator in v1 (dual-role hotkeys are a
  documented extension, not yet modelled).

## Layout

```
src/subnetforge/
  yuma.py       Yuma v2 + v3 epoch engine (pure functions)
  null.py       Null Consensus epoch engine
  subnet.py     SubnetState: neurons, weights, bonds, tempo, registration/eviction
  scenarios.py  Adversarial archetypes + network conditions
  runner.py     Deterministic multi-epoch runner (seeded)
  metrics.py    Gini, shares, concentration
  report.py     JSON + Markdown reports, pass/fail gate
  cli.py        `subnetforge run|scenarios|demo`
  live_replay.py  offline replay of a pinned public-chain snapshot
validation/     public testnet snapshot (no hotkeys or coldkeys)
examples/       runnable Python examples + a GitHub Actions job
tests/          unittest, stdlib only — `python3 -m unittest discover -s tests`
```

## Docs

- [User guide](docs/guide.md): CLI, Python API, reports, CI, limits
- [Worked examples](docs/examples.md): scripts with reproduced output
- [Scenarios](docs/scenarios.md): measured results, multi-seed, burn economics
- [Research](docs/research.md): what exists, why the gap is real, limitations
- [Design](docs/design.md): architecture, epoch engine, validation, roadmap
- [Live validation](docs/live-validation.md): pinned testnet replay, measured errors, limits
