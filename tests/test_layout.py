from itertools import pairwise

from rsp.layout import COLUMNS, layout


def test_columns_and_first_row():
    pos, _ = layout(["a"], [])
    assert pos["a"] == (20, 20)
    assert COLUMNS == (20, 190, 380, 570)


def test_edge_moves_target_right():
    pos, _ = layout(["a", "b", "c"], [("a", "b"), ("b", "c")])
    assert pos["a"][0] < pos["b"][0] < pos["c"][0]


def test_long_chain_capped_at_last_column():
    ids = list("abcdef")
    pos, _ = layout(ids, list(pairwise(ids)))
    assert all(x in COLUMNS for x, _ in pos.values())
    assert pos["f"][0] == 570


def test_rows_85_apart_and_unique():
    ids = [f"n{i}" for i in range(9)]
    pos, _ = layout(ids, [])
    assert len(set(pos.values())) == 9
    ys = sorted({y for _, y in pos.values()})
    assert ys[:2] == [20, 105]


def test_height():
    pos, h = layout(["a", "b"], [])
    assert h == max(y for _, y in pos.values()) + 46 + 24


def test_cycle_terminates():
    pos, _ = layout(["a", "b"], [("a", "b"), ("b", "a")])
    assert set(pos) == {"a", "b"}


def test_unknown_edge_ids_ignored():
    pos, _ = layout(["a"], [("a", "zz")])
    assert set(pos) == {"a"}
