"""Sweep cabal size and kappa without editing SubnetForge itself.

Each cabal validator in this built-in scenario is assigned 15% of total
validator stake, so changing the validator count also changes stake share.
The kappa rows keep the default two-validator cabal fixed.
"""

from subnetforge.runner import RunConfig, run
from subnetforge.yuma import Hyperparams


def cabal(**overrides):
    return run(
        RunConfig(
            scenario="colluding-cabal",
            epochs=50,
            seed=7,
            **overrides,
        )
    ).summary


def main() -> None:
    print("Cabal size (50 epochs, seed 7, kappa 0.5)")
    print("| Cabal validators | Stake | Emission | Min trust |")
    print("|---:|---:|---:|---:|")
    for count in (1, 2, 3):
        s = cabal(scenario_params={"n_cabal_validators": count})
        print(
            f"| {count} | {s['cabal_stake_share']:.1%} | "
            f"{s['mean_cabal_emission_share']:.1%} | {s['min_trust']:.3f} |"
        )

    print()
    print("Kappa (default two-validator cabal)")
    print("| Kappa | Emission | Mean trust | Anomalies |")
    print("|---:|---:|---:|---:|")
    for kappa in (0.3, 0.5, 0.7):
        s = cabal(hyperparams=Hyperparams(kappa=kappa))
        print(
            f"| {kappa:.1f} | {s['mean_cabal_emission_share']:.1%} | "
            f"{s['mean_trust']:.3f} | {s['anomaly_count']} |"
        )


if __name__ == "__main__":
    main()
