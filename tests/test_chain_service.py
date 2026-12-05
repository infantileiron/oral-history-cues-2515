import unittest

from app.domain.contracts import POLICY
from app.errors import BusinessError, Forbidden
from app.domain.workflow import apply
from tests.support import CatalogCase, EDITOR, VIEWER


ACTOR = {"actor": "reviewer", "role": "editor"}


def chain_records():
    # A~B directly comparable; B~C and C~D only confirmable by a human reviewer.
    records = [
        {"id": "CH-A", "title": "链路甲", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
         "start_ms": 1000, "end_ms": 2000, "license": "archive", "version": 1},
        {"id": "CH-B", "title": "链路乙", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
         "start_ms": 3000, "end_ms": 4000, "license": "archive", "version": 1},
        {"id": "CH-C", "title": "链路丙", "text": "india juliet kilo lima mike november oscar papa",
         "start_ms": 5000, "end_ms": 6000, "license": "archive", "version": 1},
        {"id": "CH-D", "title": "链路丁", "text": "quebec romeo sierra tango uniform victor whiskey xray",
         "start_ms": 7000, "end_ms": 8000, "license": "desk", "version": 1},
    ]
    return records


class WorkflowGateTests(unittest.TestCase):
    def setUp(self):
        self.records = chain_records()

    def test_reviewer_can_confirm_pair_without_direct_text_overlap(self):
        # The old gate rejected this pair because direct similarity is below the threshold.
        result = apply("resolve-pair", {"clip": "CH-B", "version": 1, "candidate": "CH-C",
                                        "candidate_version": 1, "decision": "duplicate"},
                       self.records, POLICY, ACTOR)
        self.assertEqual(result["response"]["decision"], "duplicate")
        stored = result["changes"][0]
        self.assertEqual(stored["pair"], sorted([["CH-B", 1], ["CH-C", 1]]))

    def test_role_visibility_still_gates_the_pair(self):
        viewer = {"actor": "reader", "role": "viewer"}
        with self.assertRaises(ValueError):
            apply("resolve-pair", {"clip": "CH-C", "version": 1, "candidate": "CH-D",
                                   "candidate_version": 1, "decision": "duplicate"},
                  self.records, POLICY, viewer)
        # An editor who can see both desk and archive clips may review it.
        ok = apply("resolve-pair", {"clip": "CH-C", "version": 1, "candidate": "CH-D",
                                    "candidate_version": 1, "decision": "duplicate"},
                   self.records, POLICY, ACTOR)
        self.assertEqual(ok["response"]["decision"], "duplicate")

    def test_stale_version_and_double_review_are_rejected(self):
        payload = {"clip": "CH-B", "version": 1, "candidate": "CH-C",
                   "candidate_version": 1, "decision": "duplicate"}
        stored = apply("resolve-pair", payload, self.records, POLICY, ACTOR)["changes"]
        with self.assertRaises(ValueError):
            apply("resolve-pair", payload, self.records + stored, POLICY, ACTOR)
        changed = [{**row, "version": 2} if row["id"] == "CH-C" else row for row in self.records]
        with self.assertRaises(ValueError):
            apply("resolve-pair", payload, changed + stored, POLICY, ACTOR)
        refreshed = {**payload, "candidate_version": 2}
        again = apply("resolve-pair", refreshed, changed + stored, POLICY, ACTOR)
        self.assertEqual(again["changes"][0]["pair"], sorted([["CH-B", 1], ["CH-C", 2]]))


class ChainServiceTests(CatalogCase):
    def _ingest_chain(self):
        generation = self.seed()
        for row in chain_records():
            self.edit("ingest", {"events": [{"id": row["id"], "sequence": 1, "record": row}]}, f"ing-{row['id']}")
        return self.edit("publish", {"revision": 1, "expected_generation": generation}, "chain-pub")["generation"]

    def _resolve(self, clip, cv, candidate, candv, generation):
        return self.edit("operate", {
            "command": "resolve-pair", "expected_generation": generation,
            "payload": {"clip": clip, "version": cv, "candidate": candidate,
                        "candidate_version": candv, "decision": "duplicate"}},
            f"res-{clip}-{cv}-{candidate}-{candv}")["generation"]

    def test_search_recalls_unreviewed_chain_candidates_with_paths(self):
        generation = self._ingest_chain()
        generation = self._resolve("CH-A", 1, "CH-B", 1, generation)
        generation = self._resolve("CH-B", 1, "CH-C", 1, generation)
        result = self.catalog.search(VIEWER, {"clip": "CH-A"})
        [candidate] = result["items"]
        self.assertEqual(candidate["id"], "CH-C")
        self.assertEqual(candidate["recall"], "borrowed")
        self.assertEqual([hop["clip"] for hop in candidate["path"]], ["CH-A", "CH-B", "CH-C"])
        self.assertEqual(result["generation"], generation)

    def test_viewer_cannot_traverse_desk_only_segment(self):
        generation = self._ingest_chain()
        for edge in (("CH-A", 1, "CH-B", 1), ("CH-B", 1, "CH-C", 1), ("CH-C", 1, "CH-D", 1)):
            generation = self._resolve(*edge, generation)
        viewer = {item["id"] for item in self.catalog.search(VIEWER, {"clip": "CH-A"})["items"]}
        editor = {item["id"] for item in self.catalog.search(EDITOR, {"clip": "CH-A"})["items"]}
        self.assertEqual(viewer, {"CH-C"})
        self.assertEqual(editor, {"CH-C", "CH-D"})

    def test_transcription_update_breaks_paths_until_reconfirmed(self):
        generation = self._ingest_chain()
        generation = self._resolve("CH-A", 1, "CH-B", 1, generation)
        generation = self._resolve("CH-B", 1, "CH-C", 1, generation)
        updated = {**next(row for row in chain_records() if row["id"] == "CH-B"), "version": 2}
        self.edit("ingest", {"events": [{"id": "CH-B", "sequence": 2, "record": updated}]}, "ing-b2")
        generation = self.edit("publish", {"revision": 1, "expected_generation": generation}, "pub-b2")["generation"]
        # Bv2 is a direct text hit but the borrowed route to C no longer has a valid first edge.
        items = self.catalog.search(EDITOR, {"clip": "CH-A"})["items"]
        self.assertEqual([(item["id"], item["recall"]) for item in items], [("CH-B", "direct")])
        # Both edges touching the revised version must be reconfirmed on current versions.
        generation = self._resolve("CH-A", 1, "CH-B", 2, generation)
        generation = self._resolve("CH-B", 2, "CH-C", 1, generation)
        restored = {item["id"] for item in self.catalog.search(EDITOR, {"clip": "CH-A"})["items"]}
        self.assertEqual(restored, {"CH-C"})

    def test_rollback_keeps_later_decisions_on_still_registered_clips(self):
        generation = self._ingest_chain()
        before = self._resolve("CH-A", 1, "CH-B", 1, generation)
        generation = self._resolve("CH-B", 1, "CH-C", 1, before)
        generation = self._resolve("CH-C", 1, "CH-D", 1, generation)
        # Roll back to the release that only knew the first edge.
        rolled = self.edit("rollback", {"expected_generation": generation, "target_generation": before}, "rollback")
        items = self.catalog.search(EDITOR, {"clip": "CH-A"})["items"]
        ids = {item["id"] for item in items}
        self.assertEqual(ids, {"CH-C", "CH-D"})
        far = next(item for item in items if item["id"] == "CH-D")
        self.assertEqual([hop["clip"] for hop in far["path"]], ["CH-A", "CH-B", "CH-C", "CH-D"])
        # Every borrowed hop is backed by a human-confirmed duplicate decision.
        self.assertTrue(all(hop["resolution"].startswith("OH-PAIR-") for hop in far["path"][1:]))
        self.assertNotIn("resolution", far["path"][0])
        self.assertEqual(rolled["reason"], "rollback")

    def test_viewer_operate_permission_matches_workflow_role(self):
        generation = self._ingest_chain()
        with self.assertRaises(Forbidden):
            self.catalog.edit(VIEWER, "operate", {
                "command": "resolve-pair", "expected_generation": generation,
                "payload": {"clip": "CH-A", "version": 1, "candidate": "CH-B",
                            "candidate_version": 1, "decision": "duplicate"}}, "viewer-attempt")

    def test_legacy_seed_behavior_remains_intact(self):
        self.seed()
        result = self.catalog.search(VIEWER, {"clip": "OH-A"})
        self.assertEqual(result["items"][0]["id"], "OH-B")
        self.assertEqual(result["items"][0]["recall"], "direct")
        with self.assertRaises(BusinessError):
            self.catalog.search(VIEWER, {"clip": "OH-A", "borrow": 1})
