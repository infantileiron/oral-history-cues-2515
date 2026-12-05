import unittest

from app.domain import borrow
from app.domain.contracts import POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.fingerprints import is_visible


def visible(records, role="viewer", policy=POLICY):
    levels = policy["allowed"][role]
    return {row["id"]: row for row in records
            if row.get("kind") != "resolution" and is_visible(row, levels)}


def resolution(key, left, right, decision="duplicate"):
    return {"id": key, "kind": "resolution",
            "pair": sorted([[left[0], left[1]], [right[0], right[1]]]),
            "decision": decision, "reviewed_by": "reviewer"}


def chain(records, clip="G-A", role="viewer", query=None):
    return evaluate(query or {"clip": clip}, records, POLICY, {"role": role})


# Shared fixture: A~B~C~D, where only adjacent clips share directly comparable text.
def fixture():
    records = [
        {"id": "G-A", "title": "甲", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
         "start_ms": 1000, "end_ms": 2000, "license": "archive", "version": 1},
        {"id": "G-B", "title": "乙", "text": "alpha bravo charlie delta echo foxtrot golf hotel",
         "start_ms": 3000, "end_ms": 4000, "license": "archive", "version": 1},
        {"id": "G-C", "title": "丙", "text": "india juliet kilo lima mike november oscar papa",
         "start_ms": 5000, "end_ms": 6000, "license": "archive", "version": 1},
        {"id": "G-D", "title": "丁", "text": "quebec romeo sierra tango uniform victor whiskey xray",
         "start_ms": 7000, "end_ms": 8000, "license": "desk", "version": 1},
        {"id": "G-E", "title": "戊", "text": "zulu yankee xray whiskey victor uniform tango sierra",
         "start_ms": 9000, "end_ms": 10000, "license": "archive", "version": 1},
    ]
    edges = [
        resolution("R-AB", ("G-A", 1), ("G-B", 1)),
        resolution("R-BC", ("G-B", 1), ("G-C", 1)),
        resolution("R-CD", ("G-C", 1), ("G-D", 1)),
        resolution("R-DE", ("G-D", 1), ("G-E", 1)),
    ]
    return records, edges


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.records, self.edges = fixture()

    def test_shortest_path_carries_every_hop_timecode_and_resolution(self):
        rows = self.records + self.edges
        candidates = {item["id"]: item for item in
                      borrow.chain_candidates(rows[0], visible(rows, "editor"), rows)}
        # G-B is already reviewed against the source, so the first candidate is G-C.
        self.assertEqual([item["id"] for item in candidates.values()], ["G-C", "G-D", "G-E"])
        far = candidates["G-E"]
        self.assertEqual(far["hops"], 4)
        self.assertEqual([hop["clip"] for hop in far["path"]], ["G-A", "G-B", "G-C", "G-D", "G-E"])
        self.assertEqual([hop["range_ms"] for hop in far["path"]],
                         [[1000, 2000], [3000, 4000], [5000, 6000], [7000, 8000], [9000, 10000]])
        self.assertEqual([hop.get("resolution") for hop in far["path"]],
                         [None, "R-AB", "R-BC", "R-CD", "R-DE"])

    def test_every_path_segment_is_role_visible(self):
        rows = self.records + self.edges
        viewer = {item["id"] for item in borrow.chain_candidates(rows[0], visible(rows), rows)}
        editor = {item["id"] for item in borrow.chain_candidates(rows[0], visible(rows, "editor"), rows)}
        # G-D is desk-only: the viewer's graph stops at G-C and never reaches G-E either.
        self.assertEqual(viewer, {"G-C"})
        self.assertEqual(editor, {"G-C", "G-D", "G-E"})

    def test_alternate_path_keeps_candidate_when_one_route_breaks(self):
        # B~D shortcut gives G-D a second route that bypasses the withdrawn G-C later.
        shortcut = resolution("R-BD", ("G-B", 1), ("G-D", 1))
        rows = self.records + self.edges + [shortcut]
        candidates = {item["id"]: item for item in
                      borrow.chain_candidates(rows[0], visible(rows, "editor"), rows)}
        # BFS reports the shortest route to G-D (two hops through the shortcut).
        self.assertEqual([hop["clip"] for hop in candidates["G-D"]["path"]], ["G-A", "G-B", "G-D"])
        # With G-C withdrawn, the long chain dies but G-D survives via the shortcut.
        withdrawn = [{**row, "license": "withdrawn"} if row["id"] == "G-C" else row
                     for row in self.records]
        broken = withdrawn + self.edges + [shortcut]
        survivors = {item["id"] for item in
                     borrow.chain_candidates(broken[0], visible(broken, "editor"), broken)}
        self.assertIn("G-D", survivors)
        # Without the shortcut, withdrawing G-C removes every downstream candidate.
        no_shortcut = withdrawn + self.edges
        survivors2 = {item["id"] for item in
                      borrow.chain_candidates(no_shortcut[0], visible(no_shortcut, "editor"), no_shortcut)}
        self.assertNotIn("G-D", survivors2)
        self.assertNotIn("G-E", survivors2)

    def test_only_duplicate_decisions_build_edges(self):
        independent = resolution("R-BC", ("G-B", 1), ("G-C", 1), decision="independent")
        rows = self.records + [self.edges[0], independent]
        candidates = {item["id"] for item in borrow.chain_candidates(rows[0], visible(rows), rows)}
        self.assertEqual(candidates, set())

    def test_version_mismatch_drops_the_edge_and_every_dependent_path(self):
        updated = [{**row, "version": 2} if row["id"] == "G-B" else row for row in self.records]
        rows = updated + self.edges
        candidates = {item["id"] for item in
                      borrow.chain_candidates(rows[0], visible(rows, "editor"), rows)}
        self.assertEqual(candidates, set())
        rechecked = [resolution("R-AB2", ("G-A", 1), ("G-B", 2)),
                     resolution("R-BC2", ("G-B", 2), ("G-C", 1))]
        rows2 = updated + self.edges + rechecked
        candidates2 = {item["id"] for item in
                       borrow.chain_candidates(rows2[0], visible(rows2, "editor"), rows2)}
        self.assertEqual(candidates2, {"G-C", "G-D", "G-E"})

    def test_pair_reviewed_against_source_is_not_recalled(self):
        rows = self.records + self.edges
        from_a = {item["id"] for item in borrow.chain_candidates(rows[0], visible(rows), rows)}
        self.assertNotIn("G-A", from_a)
        self.assertNotIn("G-B", from_a)  # A~B already carries a matching-version decision
        # From G-B's perspective, both neighbours (G-A, G-C) are already reviewed;
        # the still-unreviewed candidates are the clips further along the chain.
        source_b = next(row for row in rows if row["id"] == "G-B")
        from_b = {item["id"] for item in borrow.chain_candidates(source_b, visible(rows, "editor"), rows)}
        self.assertNotIn("G-A", from_b)
        self.assertNotIn("G-C", from_b)
        self.assertEqual(from_b, {"G-D", "G-E"})

    def test_withdrawn_endpoint_invalidates_dependent_routes(self):
        withdrawn = [{**row, "license": "withdrawn"} if row["id"] == "G-C" else row
                     for row in self.records]
        rows = withdrawn + self.edges
        candidates = {item["id"] for item in
                      borrow.chain_candidates(rows[0], visible(rows, "editor"), rows)}
        self.assertEqual(candidates, set())


class EngineIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.records, self.edges = fixture()

    def test_search_returns_borrowed_candidates_without_similarity_score(self):
        result = chain(self.records + self.edges)
        self.assertEqual(result["status"], "ready")
        first = result["items"][0]
        self.assertEqual(first["id"], "G-C")
        self.assertIsNone(first["similarity"])
        self.assertEqual(first["recall"], "borrowed")
        self.assertEqual(first["range_ms"], [5000, 6000])
        self.assertEqual(first["path"][0]["clip"], "G-A")

    def test_borrow_false_keeps_legacy_direct_search_only(self):
        rows = self.records + self.edges
        self.assertEqual(chain(rows, query={"clip": "G-A", "borrow": False})["items"], [])
        self.assertEqual(chain(RECORDS, query={"clip": "OH-A", "borrow": False})["items"][0]["id"], "OH-B")

    def test_borrow_must_be_boolean(self):
        with self.assertRaises(ValueError):
            chain(self.records, query={"clip": "G-A", "borrow": "yes"})

    def test_direct_and_borrowed_mix_sorts_direct_first(self):
        # G-X is an unreviewed direct near-duplicate of G-A; G-D is reachable only by chain.
        direct_hit = {"id": "G-X", "title": "辛", "text": self.records[0]["text"],
                      "start_ms": 11000, "end_ms": 12000, "license": "archive", "version": 1}
        rows = self.records + [direct_hit] + self.edges
        items = chain(rows, "G-A", "editor")["items"]
        ids = [item["id"] for item in items]
        self.assertIn("G-X", ids)
        self.assertIn("G-D", ids)
        x_item = next(item for item in items if item["id"] == "G-X")
        self.assertEqual(x_item["recall"], "direct")
        self.assertEqual(x_item["hops"], 0)
        self.assertIsNone(x_item["path"])
        d_item = next(item for item in items if item["id"] == "G-D")
        self.assertEqual(d_item["recall"], "borrowed")
        self.assertIsNone(d_item["similarity"])
        # Direct hits rank before similarity-less borrowed candidates.
        self.assertLess(ids.index("G-X"), ids.index("G-D"))

    def test_direct_match_keeps_direct_label_even_when_chain_reachable(self):
        # G-C becomes a direct text match while remaining two chain hops away.
        records = [{**row, "text": self.records[0]["text"]} if row["id"] == "G-C" else row
                   for row in self.records]
        rows = records + self.edges
        items = chain(rows, query={"clip": "G-A"})["items"]
        c_item = next(item for item in items if item["id"] == "G-C")
        self.assertEqual(c_item["recall"], "direct")
        self.assertIsNotNone(c_item["similarity"])
        # The supporting borrowed path is still attached for review.
        self.assertEqual([hop["clip"] for hop in c_item["path"]], ["G-A", "G-B", "G-C"])


if __name__ == "__main__":
    unittest.main()
