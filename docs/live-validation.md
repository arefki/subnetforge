# Live validation: pinned Bittensor testnet replay

On 15 Dec 2026 we read five recent public epochs from the official testnet
endpoint `wss://test.finney.opentensor.ai:443` with Bittensor SDK 11.3.11.
No wallet, login, transaction, or funds were used. For each subnet, inputs
were pinned to `epoch_block - 1` and chain outputs to `epoch_block`:
active/permitted stored u16 weight rows, metagraph total stake, prior bonds,
kappa, bonds penalty, bonds moving average, tempo, and Yuma version. The
public snapshot omits hotkeys and coldkeys:
[`validation/testnet-2026-12-15.json`](../validation/testnet-2026-12-15.json).
Replay is stdlib-only in `subnetforge.live_replay`; the optional read-only
fetch script is `examples/fetch_testnet_snapshot.py`.

Errors below are absolute differences in chain u16 units (65535 = 1.0).

| Netuid | Epoch | Yuma | Neurons / validators / nonzero-incentive UIDs | Incentive MAE / max | Consensus max | Dividends max | Validator-trust max | Bonds max |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 597 | 8661794 | 3 | 256 / 1 / 185 | 0.039 / 1.000 | 1.000 | 0.000 | 1.000 | 1.000 |
| 259 | 8661607 | 2 | 73 / 2 / 2 | 0.014 / 0.500 | 0.500 | 1.102 | 0.000 | 6553.500 |
| 611 | 8661624 | 3 | 33 / 4 / 19 | 0.364 / 0.990 | 6552.000 | 106.513 | 77.055 | 582.240 |
| 692 | 8661658 | 3 | 8 / 2 / 3 | 0.125 / 0.662 | 0.920 | 144.989 | 1.000 | 3877.740 |
| 504 | 8661561 | 3 | 43 / 2 / 12 | 0.209 / 0.927 | 0.959 | 2.049 | 384.000 | 6419.120 |

## What this proves

The miner-incentive result reproduced all five epochs within **1 u16**
(0.00153 percentage points) per UID. This was not only agreement: netuids
611, 692, and 504 contain different active-validator rows, so stake
weighting and clipping were exercised; 597 adds 185 nonzero-incentive UIDs and 259
is Yuma2. Consensus also stayed within 1 u16 except netuid 611.

## What it does not prove

- **Bonds are not chain-faithful yet.** Four epochs have material bond-state
  differences, up to 6553.500 u16 (10.00 percentage points). Dividends were
  closer, but still differed by up to 144.989 u16 (0.221 percentage points).
  We therefore do not claim full epoch or payout fidelity.
- Netuid 611 chain `Consensus` assigns 6552 u16 to UID 5 although no
  participating pre-epoch row weights UID 5; the cause was not established
  in this run and is reported rather than tuned away.
- Selection was purposive, not random: a read-only scan looked for nonzero
  incentive and useful rows. Five mechanism-0 testnet epochs do not cover
  mainnet scale, liquid alpha, Null Consensus, multiple mechanisms,
  registration/deregistration, commit-reveal timing, emission allocation,
  owner/burn accounting, or final token payouts.
- Inputs use pre-epoch metagraph total stake and stored rows. This validates
  the comparable Yuma math, not every state transition the runtime performs
  inside the epoch block.

The regression tests lock the incentive bound and the presence of
disagreeing rows without network access. Bond semantics are the next
fidelity target; until they match, SubnetForge should be described as
incentive-validated on this pinned sample, not bit-identical to the chain.
