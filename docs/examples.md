# Worked examples

Install the clone first with `pip install -e .`, or prefix each Python
command with `PYTHONPATH=src`. The outputs below were produced from the
scripts in this repository. Unit tests run all three Python examples and
check their key rows.

## One synthetic subnet, four cases

[`examples/example_subnet.py`](../examples/example_subnet.py) fixes seed 7,
50 epochs, Yuma v2, kappa 0.5, bonds penalty 0.5, bonds moving average 0.1,
and registration burn 0.05 emission units. The base population has 8
validators and 16 miners. The Sybil case adds 12 miners and one low-stake
validator.

```bash
python3 examples/example_subnet.py
```

```text
Synthetic subnet: 50 epochs, seed 7, Yuma v2, burn 0.05
| Scenario | Mean trust | Min trust | Attacker emission | Anomalies |
|---|---:|---:|---:|---:|
| honest-baseline | 0.966 | 0.829 | 0.0% | 0 |
| colluding-cabal | 0.758 | 0.063 | 9.0% | 50 |
| sybil-ring | 0.899 | 0.310 | 5.4% | 56 |
| partition | 0.955 | 0.703 | 0.0% | 0 |
```

The cabal has 30.0% of validator stake in its default setup. Its mean
emission share is 9.0%, and minimum trust falls to 0.063. The partition
takes three validators offline for epochs 10 through 19; the run completes
with no anomaly flags. These are synthetic scenario results, not measurements
of a live subnet.

## Sweep attack size and kappa

[`examples/sweep_attack_strength.py`](../examples/sweep_attack_strength.py)
changes the cabal validator count, then holds the default cabal fixed while
changing kappa.

```bash
python3 examples/sweep_attack_strength.py
```

```text
Cabal size (50 epochs, seed 7, kappa 0.5)
| Cabal validators | Stake | Emission | Min trust |
|---:|---:|---:|---:|
| 1 | 15.0% | 5.8% | 0.117 |
| 2 | 30.0% | 9.0% | 0.063 |
| 3 | 45.0% | 13.6% | 0.067 |

Kappa (default two-validator cabal)
| Kappa | Emission | Mean trust | Anomalies |
|---:|---:|---:|---:|
| 0.3 | 30.7% | 0.986 | 0 |
| 0.5 | 9.0% | 0.758 | 50 |
| 0.7 | 8.2% | 0.728 | 50 |
```

Each cabal validator receives 15% of total validator stake in this scenario,
so the first table changes headcount and stake together. Read the kappa rows
as a sensitivity check for this population and seed. They do not establish a
recommended kappa for another subnet.

## Gate a control and an attack

[`examples/ci_gate.py`](../examples/ci_gate.py) uses the Python gate directly.
It exits 0 only when the honest control passes and the cabal fails.

```bash
python3 examples/ci_gate.py
```

```text
honest-baseline: PASS
colluding-cabal: FAIL
  - min trust 0.063 < 0.5 (heavy clipping somewhere — investigate the scenario)
```

The CLI equivalent for the control is:

```bash
subnetforge run --scenario honest-baseline --epochs 50 --seed 7 --fail-on-anomaly
```

Adding `--fail-on-anomaly` to the default cabal run exits 1. Save the cabal
comparison as a report when the job's purpose is review rather than a hard
stop. [`examples/github-actions.yml`](../examples/github-actions.yml) shows
that split.

## Change one thing at a time

Copy a script and keep the seed and epoch count fixed while changing one
parameter. Useful first changes are `n_sybils`, `n_cabal_validators`,
`registration_burn`, and `kappa`. Save the command or script with any report
you intend to compare later; the JSON config does not contain every
hyperparameter field.
