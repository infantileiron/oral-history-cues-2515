from collections import deque


def _node(row):
    return (row["id"], row["version"])


def _valid_duplicate(row):
    pair = row.get("pair")
    return (row.get("kind") == "resolution" and row.get("decision") == "duplicate"
            and isinstance(pair, list) and len(pair) == 2
            and all(isinstance(part, list) and len(part) == 2
                    and isinstance(part[0], str) and type(part[1]) is int for part in pair))


def build_graph(visible, records):
    """Build the undirected graph of human-confirmed duplicate edges.

    ``visible`` maps clip id to the single visible record of that id in the
    current snapshot. An edge only joins the graph when both endpoint versions
    are exactly the versions reviewed by the human and both endpoints are
    visible to the acting role. A withdrawn clip, an unseen license or an
    upstream transcription update therefore invalidates every affected path.
    """
    nodes = {_node(row): row for row in visible.values()}
    adjacency = {key: set() for key in nodes}
    edges = {}
    for row in records:
        if not _valid_duplicate(row):
            continue
        left, right = tuple(row["pair"][0]), tuple(row["pair"][1])
        if left not in nodes or right not in nodes:
            continue
        adjacency[left].add(right)
        adjacency[right].add(left)
        # A pair signature is canonical (sorted), so it keys both directions.
        edges[frozenset((left, right))] = row
    return nodes, adjacency, edges


def _hop(record, resolution):
    hop = {"clip": record["id"], "version": record["version"],
           "range_ms": [record["start_ms"], record["end_ms"]]}
    if resolution is not None:
        hop["resolution"] = resolution["id"]
    return hop


def _path(nodes, edges, order):
    steps = [_hop(nodes[order[0]], None)]
    for index, node in enumerate(order[1:]):
        resolution = edges[frozenset((order[index], node))]
        steps.append(_hop(nodes[node], resolution))
    return steps


def shortest_paths(source, visible, records):
    """BFS over confirmed-duplicate edges from ``source`` (a visible record).

    Returns every reachable clip version mapped to one lexicographically
    smallest shortest path. BFS guarantees fewest hops; the deterministic
    neighbor order keeps the reported path stable across equal-length routes.
    """
    nodes, adjacency, edges = build_graph(visible, records)
    start = _node(source)
    if start not in adjacency:
        return {}
    parents = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        for neighbor in sorted(adjacency[current]):
            if neighbor not in parents:
                parents[neighbor] = current
                queue.append(neighbor)
    paths = {}
    for node in parents:
        if node == start:
            continue
        order = []
        cursor = node
        while cursor is not None:
            order.append(cursor)
            cursor = parents[cursor]
        order.reverse()
        paths[node] = {"hops": len(order) - 1, "path": _path(nodes, edges, order)}
    return paths


def reviewed_pairs(records):
    """Canonical (id, id) pairs that already carry a matching-version decision."""
    pairs = set()
    for row in records:
        if row.get("kind") != "resolution" or not isinstance(row.get("pair"), list):
            continue
        pair = row.get("pair")
        if len(pair) == 2 and all(isinstance(part, list) and len(part) == 2
                                  and isinstance(part[0], str) for part in pair):
            pairs.add(tuple(sorted((pair[0][0], pair[1][0]))))
    return pairs


def already_resolved(source_id, target_id, records):
    return tuple(sorted((source_id, target_id))) in reviewed_pairs(records)


def chain_candidates(source, visible, records):
    """Recall clips reachable by borrowing transcriptions along duplicate edges.

    Only targets that have not yet been paired and reviewed against the source
    clip are returned, each with its shortest valid path and timecodes.
    """
    paths = shortest_paths(source, visible, records)
    candidates = []
    for (target_id, target_version), route in paths.items():
        if already_resolved(source["id"], target_id, records):
            continue
        record = visible[target_id]
        candidates.append({
            "id": target_id,
            "title": record["title"],
            "range_ms": [record["start_ms"], record["end_ms"]],
            "version": target_version,
            "recall": "borrowed",
            "hops": route["hops"],
            "path": route["path"],
        })
    candidates.sort(key=lambda item: (item["hops"], item["id"]))
    return candidates
