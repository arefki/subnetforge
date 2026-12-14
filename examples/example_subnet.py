"""Run one synthetic subnet configuration through four scenarios.

This is a worked example, not a model of a named live subnet. The built-in
population has 8 validators and 16 miners before a scenario adds attackers.
Every run uses seed 7, 50 epochs, Yuma v2, and a registration burn of 0.05
emission units, so the table can be reproduced exactly.
"""

from subnetforge.runner import RunConfig, run
from subnetforge.yuma import Hyperparams


CONFIG = Hyperparams(
    kappa=0.5,
    bonds_penalty=0.5,
    bonds_moving_avg=0.1,
    yuma_version=2,
    registration_burn=0.05,
)

CASES = [
    ("honest-baseline", {}),
    ("colluding-cabal", {}),
    ("sybil-ring", {"n_sybils": 12}),
    ("partition", {"offline_epochs": (10, 20)}),
]


def main() -> None:
    print("Synthetic subnet: 50 epochs, seed 7, Yuma v2, burn 0.05")
    print("| Scenario | Mean trust | Min trust | Attacker emission | Anomalies |")
    print("|---|---:|---:|---:|---:|")
    for scenario, params in CASES:
        result = run(
            RunConfig(
                scenario=scenario,
                epochs=50,
                seed=7,
                hyperparams=CONFIG,
                scenario_params=params,
            )
        )
        s = result.summary
        print(
            f"| {scenario} | {s['mean_trust']:.3f} | {s['min_trust']:.3f} | "
            f"{s['mean_cabal_emission_share']:.1%} | {s['anomaly_count']} |"
        )


if __name__ == "__main__":
    main()
