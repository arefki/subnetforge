import json
import unittest
from pathlib import Path

from subnetforge.live_replay import replay_snapshot

ROOT = Path(__file__).parents[1]
SNAPSHOT = ROOT / "validation/testnet-2026-12-15.json"


class TestLiveReplay(unittest.TestCase):
    def test_pinned_testnet_incentive_replay(self):
        rows = replay_snapshot(SNAPSHOT)
        self.assertEqual([r["netuid"] for r in rows], [597, 259, 611, 692, 504])
        self.assertTrue(all(r["incentive"]["max_abs_u16"] <= 1.01 for r in rows))
        self.assertEqual(sum(r["nonzero_incentive"] for r in rows), 221)

    def test_snapshot_really_contains_disagreeing_rows(self):
        data = json.loads(SNAPSHOT.read_text())
        by = {r["netuid"]: r for r in data["subnets"]}
        for net in (611, 692, 504):
            rows = list(by[net]["before"]["weights_u16"].values())
            self.assertGreater(len({json.dumps(r) for r in rows}), 1)

    def test_snapshot_has_no_identity_or_secret_fields(self):
        text = SNAPSHOT.read_text().lower()
        for field in ("hotkey", "coldkey", "private_key", "mnemonic", "password"):
            self.assertNotIn(field, text)


if __name__ == "__main__":
    unittest.main()
