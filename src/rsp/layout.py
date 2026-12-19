"""Place diagram boxes on the study lab's four-column grid. Positions come from code, never the model."""

from __future__ import annotations

COLUMNS = (20, 190, 380, 570)
ROW_GAP = 85
TOP = 20
NODE_H = 46
PAD = 24


def layout(node_ids: list[str], edges: list[tuple[str, str]]) -> tuple[dict[str, tuple[int, int]], int]:
    ids = list(dict.fromkeys(node_ids))
    known = set(ids)
    links = [(a, b) for a, b in edges if a in known and b in known and a != b]
    depth = dict.fromkeys(ids, 0)
    # Longest-path layering; at most len(ids) rounds, so a cycle cannot loop forever.
    for _ in range(len(ids)):
        changed = False
        for a, b in links:
            want = min(depth[a] + 1, len(COLUMNS) - 1)
            if depth[b] < want:
                depth[b] = want
                changed = True
        if not changed:
            break
    rows = [0] * len(COLUMNS)
    pos: dict[str, tuple[int, int]] = {}
    for i in ids:
        col = depth[i]
        pos[i] = (COLUMNS[col], TOP + ROW_GAP * rows[col])
        rows[col] += 1
    height = max((y for _, y in pos.values()), default=TOP) + NODE_H + PAD
    return pos, height
