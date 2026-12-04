from app.jsoncodec import digest, integer, text

from .engine import evaluate
from .fingerprints import pair_signature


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
    if target not in {item["id"] for item in evaluate({"clip": source}, records, policy, context)["items"]}:
        raise ValueError("当前无权复核该配对或配对已经处理")
    pair = pair_signature(left, right)
    key = "OH-PAIR-" + digest(pair)[:24]
    resolution = {"id": key, "kind": "resolution", "pair": pair, "decision": decision,
                  "reviewed_by": context["actor"]}
    return {"changes": [resolution], "response": {"resolution": key, "decision": decision}}
