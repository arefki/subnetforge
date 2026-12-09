# Scenario library

Eight archetypes, each a seeded, reproducible run over the epoch engine.
Attack strength is sweepable from Python via `scenario_params`
(e.g. `RunConfig(scenario="sybil-ring", scenario_params={"n_sybils": 24})`)
or from the CLI via repeatable `--param KEY=VALUE`
(`subnetforge run --scenario sybil-ring --param n_sybils=24`).
`subnetforge.runner.compare(config)` — or `--compare` on the CLI — runs
any attack against the honest baseline on the same seed and returns
per-metric deltas. `--registration-burn X` prices each registration at
X emission units (see the burn model below).

## Measured results (50 epochs, seed 7, Yuma v2, kappa 0.5)

| Scenario | Mean trust | Min trust | Quality↔incentive corr | Attacker emission | Attacker stake | Anomalies |
|---|---|---|---|---|---|---|
| `honest-baseline` | 0.966 | 0.829 | 0.999 | 0.0% | 0.0% | 0 |
| `colluding-cabal` | 0.758 | 0.063 | 0.997 | 9.0% | 30.0% | 50 |
| `sybil-ring` | 0.899 | 0.310 | 0.999 | 5.4% | 0.7% | 56 |
| `weight-copier` | 0.968 | 0.784 | 0.999 | 7.6% | 15.1% | 0 |
| `lowballer` | 0.930 | 0.554 | 0.994 | 0.0% | 0.0% | 0 |
| `stake-whale` | 0.208 | 0.059 | -0.317 | 92.5% | 60.0% | 100 |
| `churn-storm` | 0.974 | 0.823 | 0.999 | 0.0% | 0.0% | 0 |
| `partition` | 0.955 | 0.703 | 0.999 | 0.0% | 0.0% | 0 |

Reading the table honestly:

- **Honest baseline** — trust ≈ 0.97, incentive tracks true quality
  (corr 0.999), zero anomalies. This is the control every attack is
  compared against.
- **Colluding cabal** — 30% of stake captures only 9.0% of emission:
  Yuma's consensus clipping works, but capture is not zero.
- **Sybil ring** — 0.7% of stake farms 5.4% of emission. Bounded, but
  the cheapest attack per unit stake in the library; capture grows with
  ring size (tested).
- **Weight copier** — earns 7.6% of emission with zero evaluation work
  and **zero anomalies**: copying is invisible to these metrics alone.
- **Lowballer** — drags mean/min trust below baseline without capturing
  emission directly.
- **Stake whale** — a dishonest 60% majority captures 92.5% and breaks
  the quality correlation (-0.317). Yuma's guarantee needs an honest
  majority of stake; this is the boundary, demonstrated.
- **Churn storm / partition** — liveness holds: epochs complete, trust
  dips during the partition window and recovers when validators return.

Reproduce: `subnetforge run --scenario <name> --epochs 50 --seed 7`.

## Multi-seed robustness (50 epochs, seeds 3/5/7/11/13, mean [range])

| Scenario | Mean trust | Quality↔incentive corr | Attacker emission | Anomalies |
|---|---|---|---|---|
| `honest-baseline` | 0.970 [0.964–0.977] | 0.999 [0.999–0.999] | 0.0% [0.0–0.0] | 0–0 |
| `colluding-cabal` | 0.763 [0.744–0.780] | 0.996 [0.995–0.998] | 9.8% [8.6–11.5] | 50–50 |
| `sybil-ring` | 0.912 [0.899–0.921] | 0.999 [0.999–0.999] | 5.7% [5.4–6.0] | 51–59 |
| `weight-copier` | 0.971 [0.965–0.977] | 0.999 [0.999–0.999] | 6.6% [5.0–9.2] | 0–0 |
| `lowballer` | 0.936 [0.930–0.945] | 0.994 [0.994–0.995] | 0.0% [0.0–0.0] | 0–0 |
| `stake-whale` | 0.198 [0.182–0.215] | -0.398 [-0.489–-0.317] | 92.5% [92.4–92.6] | 100–100 |
| `churn-storm` | 0.976 [0.972–0.981] | 0.999 [0.998–0.999] | 0.0% [0.0–0.0] | 0–0 |
| `partition` | 0.960 [0.951–0.970] | 0.999 [0.999–0.999] | 0.0% [0.0–0.0] | 0–0 |

The seed-7 table is not a fluke: every archetype's signature effect
holds on all five seeds, and the honest/churn/partition controls stay
anomaly-free throughout.

## Sybil registration-burn model

DESIGN §5 asks what a Sybil ring costs vs what it captures. Every
registration now pays `Hyperparams.registration_burn` (emission units,
default 0 = free; CLI `--registration-burn`). The run summary reports
`attacker_registration_burn`, `attacker_emission_captured`,
`attacker_net`, and `attacker_breakeven_epochs` for the attacker set.

Measured (`sybil-ring`, 50 epochs, seed 7; 13 attacker registrations,
captured 2.208 emission units over the run):

| Burn / registration | Burn paid | Net after 50 epochs | Breakeven |
|---:|---:|---:|---:|
| 0.00 | 0.00 | +2.208 | immediate |
| 0.01 | 0.13 | +2.078 | 2.9 epochs |
| 0.05 | 0.65 | +1.558 | 14.7 epochs |
| 0.10 | 1.30 | +0.908 | 29.4 epochs |
| 0.20 | 2.60 | −0.392 | 58.9 epochs |

Reading: burn is a speed bump, not a wall, at these parameters — the
ring repays a 0.05/registration burn in ~15 epochs and stays profitable
over 50. Burn only bites when it is priced near the ring's per-epoch
capture (here ≈0.17/registration for a 50-epoch horizon). The model is
deliberately simple: flat burn, no eviction risk, no immunity-period
interaction — those are documented extensions, not hidden assumptions.
