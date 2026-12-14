# User guide

SubnetForge runs locally with Python 3.10 or newer. It has no runtime
dependencies and does not connect to a chain.

## Install

```bash
git clone https://github.com/arefki/subnetforge.git
cd subnetforge
pip install -e .
subnetforge demo --seed 7
```

The package is not on PyPI yet. To try a clone without installing it, put
`PYTHONPATH=src` before the module command:

```bash
PYTHONPATH=src python3 -m subnetforge.cli demo --seed 7
PYTHONPATH=src python3 examples/example_subnet.py
```

## Commands

### `subnetforge scenarios`

Lists the eight built-in scenarios. Their measured seed-7 and five-seed
results are in [scenarios.md](scenarios.md).

### `subnetforge demo`

Runs the honest baseline and colluding cabal side by side.

```bash
subnetforge demo --epochs 50 --seed 7
```

`--epochs` must be a positive integer. The seed can be any integer accepted
by Python's `random.Random`.

### `subnetforge run`

Runs one scenario and prints a Markdown report. Add `--out` or `--md` to
save that run.

```bash
subnetforge run --scenario sybil-ring --epochs 50 --seed 7 \
  --compare --registration-burn 0.05 \
  --out report.json --md report.md
```

| Option | Default | Meaning |
|---|---:|---|
| `--scenario NAME` | `honest-baseline` | Built-in scenario name |
| `--consensus yuma\|null` | `yuma` | Epoch engine |
| `--epochs N` | `50` | Positive number of epochs |
| `--seed N` | `0` | RNG seed |
| `--yuma-version 2\|3` | `2` | Yuma bond and dividend path |
| `--kappa X` | `0.5` | Consensus threshold |
| `--bonds-penalty X` | `0.5` | Bonds penalty, beta |
| `--bonds-moving-avg X` | `0.1` | Bonds EMA weight, alpha |
| `--param KEY=VALUE` | none | Scenario constructor override; repeat the option for more keys |
| `--compare` | off | Add an honest run with the same seed, epochs, consensus, and hyperparameters |
| `--registration-burn X` | `0.0` | Burn per registration, in emission units |
| `--out FILE` | none | Save JSON |
| `--md FILE` | none | Save Markdown |
| `--fail-on-anomaly` | off | Apply the CI gate after printing and saving the report |
| `--max-cabal-capture-ratio X` | `1.5` | Gate limit for mean emission share divided by stake share |
| `--min-trust X` | `0.5` | Gate limit for worst-epoch minimum trust |
| `--min-quality-corr X` | `0.5` | Gate limit for mean quality/incentive correlation |

Run `subnetforge run --help` for the parser's own list.

## Scenario parameters

Only three built-in scenarios take constructor parameters today:

| Scenario | Parameter | Default |
|---|---|---:|
| `colluding-cabal` | `n_cabal_validators` | `2` |
| `colluding-cabal` | `n_cabal_miners` | `4` |
| `sybil-ring` | `n_sybils` | `12` |
| `partition` | `offline_epochs` | `(10, 20)` |

Examples:

```bash
subnetforge run --scenario colluding-cabal --param n_cabal_validators=3 --compare
subnetforge run --scenario sybil-ring --param n_sybils=24 --compare
subnetforge run --scenario partition --param offline_epochs=10,20
```

The other five scenarios have fixed populations in this version. An unknown
scenario, unknown parameter, duplicate `--param` key, non-finite number, or
out-of-range gate threshold exits with code 2 and an error message.

## Exit codes

| Code | Meaning |
|---:|---|
| `0` | Command finished; the gate passed if it was enabled |
| `1` | `--fail-on-anomaly` was enabled and the gate found a violation |
| `2` | Invalid input or a report file could not be written |

Argparse also uses code 2 for malformed command lines.

## Reports

JSON contains the package version, scenario, consensus, Yuma version,
epochs, seed, recorded config, summary, anomalies, and one
`epochs_detail` object per epoch. With `--compare`, it also contains
`comparison_vs_honest_baseline` with baseline, attack, and delta summaries.

The summary contains `mean_trust`, `min_trust`,
`mean_cabal_emission_share`, `max_cabal_emission_share`,
`cabal_stake_share`, `mean_quality_incentive_corr`, `mean_incentive_gini`,
`final_active_miners`, `final_active_validators`, `anomaly_count`,
`attacker_registration_burn`, `attacker_emission_captured`, `attacker_net`,
and `attacker_breakeven_epochs`. Each epoch object contains `epoch`, `block`,
`incentive_gini`, `incentive_top1_share`, `trust_min`, `trust_mean`,
`consensus_min`, `cabal_emission_share`, `cabal_stake_share`,
`bond_concentration`, `active_miners`, `active_validators`, and
`quality_incentive_corr`.

Summary fields use fractions for shares. For example, `0.090157...` is
9.0157%. Attacker burn, captured emission, and net use the configured
emission units. `attacker_breakeven_epochs` is `null` when the attacker set
captures nothing.

The recorded config includes kappa, bonds penalty, bonds moving average,
tempo, emission split, registration burn, and scenario parameters. It does
not record every `Hyperparams` field, so keep the script or command that
created a report when exact reproduction matters.

## Python API

The entry points used by the examples are `RunConfig`, `run`,
`compare`, `Hyperparams`, `gate`, `to_json`, and `to_markdown`.

```python
from subnetforge.report import gate, to_json
from subnetforge.runner import RunConfig, compare, run
from subnetforge.yuma import Hyperparams

config = RunConfig(
    scenario="sybil-ring",
    epochs=50,
    seed=7,
    hyperparams=Hyperparams(registration_burn=0.05),
    scenario_params={"n_sybils": 12},
)
result = run(config)
comparison = compare(config, attack_result=result)
passed, violations = gate(result)
print(result.summary["mean_cabal_emission_share"])
print(to_json(result, comparison=comparison))
```

`run` accepts the eight registered scenario names. This version has no
public registration function for custom scenarios. The scenario classes in
`subnetforge.scenarios` show the internal `setup` and `weights` hooks, and
the design document marks user-written scenarios as a direction for the
library, but code outside this repo should not depend on mutating the
internal registry.

For one epoch without the runner, the package exports `yuma_epoch`,
`null_epoch`, `Hyperparams`, and `EpochResult`:

```python
from subnetforge import Hyperparams, yuma_epoch

result = yuma_epoch(
    weights=[[0.8, 0.2], [0.7, 0.3]],
    stakes=[0.6, 0.4],
    bonds_prev=None,
    hp=Hyperparams(),
)
print(result.incentive)
```

## CI

Start with a control that should pass, then save attack reports for review.
Failing every attack job by default would make the expected cabal result
look like a broken build.

```bash
subnetforge run --scenario honest-baseline --epochs 50 --seed 7 --fail-on-anomaly
subnetforge run --scenario colluding-cabal --epochs 50 --seed 7 \
  --compare --out subnetforge-cabal.json --md subnetforge-cabal.md
```

[`examples/github-actions.yml`](../examples/github-actions.yml) contains the
same check as a GitHub Actions job. It installs from GitHub because there is
no PyPI release yet.

## Limits to keep in view

- Populations and miner quality are synthetic. A result describes the
  configured scenario, not a named subnet.
- Core arithmetic uses float64 with u16 weight quantisation. It is not
  bit-identical to the chain's fixed-point arithmetic.
- A neuron is a miner or a validator in this version.
- Yuma v3 does not model liquid alpha.
- Registration burn is flat. It does not model eviction risk or immunity
  period interaction in the burn calculation.
- Live validation covers five pinned public testnet epochs. Miner incentive
  matched within 1 u16 per UID, but bond state differed materially in four
  epochs; see `docs/live-validation.md` before relying on payout fidelity.
