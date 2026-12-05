from app.jsoncodec import digest, integer, text

from .fingerprints import is_visible, pair_signature


def _visible(by_id, key, policy, role):
    row = by_id.get(key)
    levels = policy["allowed"].get(role, [])
    return row if row is not None and row.get("kind") != "resolution" and is_visible(row, levels) else None


def _pair_decided(left, right, records):
    signature = tuple(map(tuple, pair_signature(left, right)))
    return any(tuple(tuple(part) for part in row["pair"]) == signature
               for row in records if row.get("kind") == "resolution"
               and isinstance(row.get("pair"), list) and len(row["pair"]) == 2)


def apply(command, payload, records, policy, context):
    source = text(payload.get("clip"), "节选编号", 70)
    by_id = {row["id"]: row for row in records}
    left = by_id.get(source)
    if not left or "version" not in left or left["version"] != integer(payload.get("version"), "节选版本", 1):
        raise ValueError("节选不存在或版本已变化")
    if command == "revoke-clip":
        return {"changes": [{**left, "license": "withdrawn", "version": left["version"] + 1}],
                "response": {"revoked": source}}
    if command != "resolve-pair":
        raise ValueError("未知配对操作")
    target = text(payload.get("candidate"), "候选节选", 70)
    right = by_id.get(target)
    if not right or right.get("version") != integer(payload.get("candidate_version"), "候选版本", 1):
        raise ValueError("候选节选不存在或版本已变化")
    decision = payload.get("decision")
    if decision not in ("duplicate", "independent"):
        raise ValueError("请输入 duplicate 或 independent")
    role = context.get("role", "viewer")
    # Human judgement may confirm a pair even when direct transcript comparison
    # misses it. The gate keeps the two hard guarantees: role visibility on both
    # ends, and a pair version that still matches the live, unrevised records.
    if _visible(by_id, source, policy, role) is None or _visible(by_id, target, policy, role) is None:
        raise ValueError("当前无权复核该配对或配对已经处理")
    if _pair_decided(left, right, records):
        raise ValueError("当前无权复核该配对或配对已经处理")
    pair = pair_signature(left, right)
    key = "OH-PAIR-" + digest(pair)[:24]
    resolution = {"id": key, "kind": "resolution", "pair": pair, "decision": decision,
                  "reviewed_by": context["actor"]}
    return {"changes": [resolution], "response": {"resolution": key, "decision": decision}}
