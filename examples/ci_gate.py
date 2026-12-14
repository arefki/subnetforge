"""Check the Python CI gate against a control and an attack.

The script exits 0 only when the honest control passes and the cabal run
fails. That makes the example safe to copy into a test suite: an unexpected
result is a failed check, not a line somebody has to notice in a log.
"""

from subnetforge.report import gate
from subnetforge.runner import RunConfig, run


def check(scenario: str) -> tuple[bool, list[str]]:
    result = run(RunConfig(scenario=scenario, epochs=50, seed=7))
    return gate(result)


def main() -> int:
    honest_passed, honest_violations = check("honest-baseline")
    cabal_passed, cabal_violations = check("colluding-cabal")

    print(f"honest-baseline: {'PASS' if honest_passed else 'FAIL'}")
    for violation in honest_violations:
        print(f"  - {violation}")
    print(f"colluding-cabal: {'PASS' if cabal_passed else 'FAIL'}")
    for violation in cabal_violations:
        print(f"  - {violation}")

    return 0 if honest_passed and not cabal_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
