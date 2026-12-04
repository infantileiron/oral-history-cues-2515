import unittest

from app.domain.contracts import OTHER_POLICY, POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.workflow import apply


class CueTests(unittest.TestCase):
    actor = {"actor": "reviewer", "role": "editor"}
    pair = {"clip": "OH-A", "version": 1, "candidate": "OH-B", "candidate_version": 1,
            "decision": "duplicate"}

    def query(self, key="OH-A", records=RECORDS, policy=POLICY, role="viewer"):
        return evaluate({"clip": key}, records, policy, {"role": role})

    def test_recalls_shared_phrases_with_timecodes(self):
        items = self.query()["items"]
        self.assertEqual([(row["id"], row["range_ms"]) for row in items], [("OH-B", [41000, 46700])])

    def test_private_source_and_missing_source_look_identical(self):
        self.assertEqual(self.query("OH-L"), self.query("unknown"))

    def test_under_length_and_damaged_timecode_degrade(self):
        records = [{**row, "end_ms": 3} if row["id"] == "OH-B" else row for row in RECORDS]
        self.assertEqual(self.query(records=records)["items"], [])

    def test_stricter_threshold_is_live_policy(self):
        self.assertEqual(self.query(policy=OTHER_POLICY)["items"], [])

    def test_pair_resolution_is_symmetric(self):
        stored = apply("resolve-pair", self.pair, RECORDS, POLICY, self.actor)["changes"]
        self.assertEqual(self.query(records=RECORDS + stored)["items"], [])
        self.assertEqual(self.query("OH-B", RECORDS + stored)["items"], [])

    def test_edited_pair_requires_new_resolution(self):
        stored = apply("resolve-pair", self.pair, RECORDS, POLICY, self.actor)["changes"]
        rows = [{**row, "version": 2} if row["id"] == "OH-B" else row for row in RECORDS] + stored
        self.assertEqual(self.query(records=rows)["items"][0]["version"], 2)
        with self.assertRaises(ValueError):
            apply("resolve-pair", self.pair, rows, POLICY, self.actor)

    def test_revoke_closes_both_directions(self):
        revoked = apply("revoke-clip", {"clip": "OH-B", "version": 1}, RECORDS, POLICY, self.actor)["changes"][0]
        records = [revoked if item["id"] == "OH-B" else item for item in RECORDS]
        self.assertEqual(self.query("OH-B", records)["status"], "clip_unavailable")
        self.assertEqual(self.query(records=records)["items"], [])
