# Live validation: pinned Bittensor testnet replay

On 15 Dec 2026 we read five recent public epochs from the official testnet
endpoint `wss://test.finney.opentensor.ai:443` with Bittensor SDK 11.3.11.
No wallet, login, transaction, or funds were used. Inputs were pinned to
`epoch_block - 1` and outputs to `epoch_block`: stored u16 weight rows and
bonds, metagraph stake/activity/permits, owner UID, registration blocks,
last Yuma step, stake threshold, mechanism count/split, and hyperparameters.
The public snapshot omits hotkeys and coldkeys:
[`validation/testnet-2026-12-15.json`](../validation/testnet-2026-12-15.json).
Replay is stdlib-only in `subnetforge.live_replay`; the optional read-only
fetch script is `examples/fetch_testnet_snapshot.py`.

The replay applies the runtime matrix rules from `run_epoch.rs`: all UIDs,
permit masking (owner forced), inactive permitted rows retained at zero
active stake, diagonal masked except the owner, outdated weights masked,
and prior bonds masked at the bond cutoff. Bond math follows the runtime
exactly in structure: Yuma2 column-normalises prior bonds, stake-weighted
delta and EMA, then column max-upscales for storage; Yuma3 runs the EMA
directly toward penalised weights (not stake-scaled) and computes dividends
from column-normalised EMA bonds scaled by active stake.

Errors are absolute differences in chain u16 units (65535 = 1.0). Consensus
is mechanism-0 `ConsensusByMechanism`.

| Netuid | Epoch | Yuma / mechanisms | Neurons / nonzero-incentive UIDs | Incentive MAE / max | Consensus max | Dividends max | Validator-trust max | Bonds max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 597 | 8661794 | 3 / 1 | 256 / 185 | 0.039 / 1.000 | 1.000 | 0.000 | 1.000 | 1.000 |
| 259 | 8661607 | 2 / 1 | 73 / 2 | 0.014 / 0.500 | 0.500 | 0.563 | 0.000 | 0.010 |
| 611 | 8661624 | 3 / 2 | 33 / 19 | 0.364 / 0.990 | 0.999 | 4.971* | 77.055* | 0.996 |
| 692 | 8661658 | 3 / 1 | 8 / 3 | 0.125 / 0.662 | 0.920 | 0.565 | 1.000 | 0.783 |
| 504 | 8661561 | 3 / 1 | 43 / 12 | 0.209 / 0.927 | 0.959 | 0.594 | 1.000 | 0.996 |

\* Netuid 611 runs two mechanisms with a 58982/6553 u16 (90/10) emission
split. Legacy `Dividends` and `ValidatorTrust` are mechanism-combined, so a
mechanism-0 replay is not directly comparable there; the residual is the
second mechanism, not tuned away. This also explains the earlier apparent
anomaly: legacy `Consensus` was 0.9x mechanism 0 plus UID 5 from mechanism
1, while `ConsensusByMechanism` matches within 1 u16.

## What this proves

Mechanism-0 miner incentive, consensus, and stored bond state reproduced all
five epochs within **1 u16** (0.00153 percentage points) per entry, including
disagreeing validator rows (611, 692, 504), an inactive permitted validator
(504), 185 nonzero-incentive UIDs (597), and Yuma2 (259). Dividends and
validator trust also stayed within 1 u16 on the four single-mechanism epochs.

## What it does not prove

- Selection was purposive, not random. Five testnet epochs do not cover
  mainnet scale, liquid alpha, Null Consensus, commit-reveal timing,
  registration/deregistration transitions, emission allocation, owner/burn
  accounting, mechanism combination, or final token payouts.
- Float64 versus chain fixed point: within 1 u16 on this sample is not
  bit-identical, and larger or adversarial states may differ more.
- Inputs are pre-epoch public state; state transitions inside the epoch
  block beyond the masked Yuma matrix are not validated.

Regression tests lock these bounds offline. The honest claim is:
mechanism-0 Yuma epoch outputs validated within 1 u16 on this pinned
testnet sample — not full payout fidelity.
