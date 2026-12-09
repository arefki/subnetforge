# Scenario library

Eight archetypes, each a seeded, reproducible run over the epoch engine.
Attack strength is sweepable from Python via `scenario_params`
(e.g. `RunConfig(scenario="sybil-ring", scenario_params={"n_sybils": 24})`),
and `subnetforge.runner.compare(config)` runs any attack against the
honest baseline on the same seed and returns per-metric deltas.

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
