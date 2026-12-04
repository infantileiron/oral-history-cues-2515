from app.jsoncodec import text

from .fingerprints import is_visible, pair_signature, shingles, similar


def evaluate(query, records, policy, context):
    key = text(query.get("clip"), "节选编号", 70)
    cutoff = policy.get("minimum_similarity")
    if type(cutoff) not in (int, float) or not 0.1 <= cutoff <= 1:
        raise ValueError("近重复门槛须在 0.1 到 1 内")
    visible = {row["id"]: row for row in records
               if is_visible(row, policy["allowed"].get(context.get("role", "viewer"), []))}
    source = visible.get(key)
    if source is None:
        return {"items": [], "status": "clip_unavailable"}
    resolved = {tuple(tuple(part) for part in row["pair"]) for row in records
                if row.get("kind") == "resolution" and isinstance(row.get("pair"), list)
                and len(row["pair"]) == 2 and all(isinstance(part, list) and len(part) == 2
                and isinstance(part[0], str) and type(part[1]) is int for part in row["pair"])}
    shape = shingles(source["text"])
    items = []
    for row in visible.values():
        if row["id"] == key or tuple(map(tuple, pair_signature(source, row))) in resolved:
            continue
        score = similar(shape, shingles(row["text"]))
        if score >= cutoff:
            items.append({"id": row["id"], "title": row["title"], "similarity": round(score, 5),
                          "range_ms": [row["start_ms"], row["end_ms"]], "version": row["version"]})
    items.sort(key=lambda row: (-row["similarity"], row["id"]))
    return {"items": items, "source": key, "source_version": source["version"], "status": "ready"}
