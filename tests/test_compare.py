import copy
import json
from pathlib import Path

from rsp.compare import compare

PACK = json.loads((Path(__file__).parent / "fixtures" / "pack_min.json").read_text())


def test_identical():
    r = compare(PACK, PACK)
    assert r["files_overlap"] == 1.0
    assert r["step_file_recall"] == 1.0
    assert r["card_count"] == 12
    assert r["check_errors"] == 0


def test_disjoint():
    other = copy.deepcopy(PACK)
    for s in other["steps"]:
        s[3] = "other/file.go"
    for c in other["cards"]:
        c["f"] = "other/file.go"
    r = compare(other, PACK)
    assert r["files_overlap"] == 0.0
    assert r["step_file_recall"] == 0.0
