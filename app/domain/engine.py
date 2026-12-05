from app.jsoncodec import text

from . import borrow
from .fingerprints import is_visible, pair_signature, shingles, similar


def _resolved_signatures(records):
    return {tuple(tuple(part) for part in row["pair"]) for row in records
            if row.get("kind") == "resolution" and isinstance(row.get("pair"), list)
            and len(row["pair"]) == 2 and all(isinstance(part, list) and len(part) == 2
            and isinstance(part[0], str) and type(part[1]) is int for part in row["pair"])}


def evaluate(query, records, policy, context):
    key = text(query.get("clip"), "节选编号", 70)
    cutoff = policy.get("minimum_similarity")
    if type(cutoff) not in (int, float) or not 0.1 <= cutoff <= 1:
        raise ValueError("近重复门槛须在 0.1 到 1 内")
    chain_enabled = query.get("borrow", True)
    if type(chain_enabled) is not bool:
        raise ValueError("borrow 必须为布尔值")
    levels = policy["allowed"].get(context.get("role", "viewer"), [])
    visible = {row["id"]: row for row in records
               if row.get("kind") != "resolution" and is_visible(row, levels)}
    source = visible.get(key)
    if source is None:
        return {"items": [], "status": "clip_unavailable"}
    resolved = _resolved_signatures(records)
    shape = shingles(source["text"])
    routes = borrow.shortest_paths(source, visible, records) if chain_enabled else {}
    items = {}

    def add(item):
        items.setdefault(item["id"], item)

    for row in visible.values():
        if row["id"] == key or tuple(map(tuple, pair_signature(source, row))) in resolved:
            continue
        score = similar(shape, shingles(row["text"]))
        if score >= cutoff:
            route = routes.get((row["id"], row["version"]))
            # A direct text match is recalled as direct even when a borrowed route also exists;
            # the route is still attached as supporting evidence.
            add({"id": row["id"], "title": row["title"], "similarity": round(score, 5),
                 "range_ms": [row["start_ms"], row["end_ms"]], "version": row["version"],
                 "recall": "direct", "hops": route["hops"] if route else 0,
                 "path": route["path"] if route else None})
    if chain_enabled:
        # Clips that cannot be compared directly are reached by borrowing the
        # transcription hop by hop along human-confirmed duplicate edges.
        for candidate in borrow.chain_candidates(source, visible, records):
            add({**candidate, "similarity": None})
    # Direct near-duplicates (with a similarity score) lead; transcription-borrowed
    # candidates have no comparable text and follow, each group ordered deterministically.
    result = sorted(items.values(),
                    key=lambda row: (1 if row["similarity"] is None else 0,
                                     -(row["similarity"] or 0), row["hops"], row["id"]))
    return {"items": result, "source": key, "source_version": source["version"], "status": "ready"}
