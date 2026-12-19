import copy
import json
from pathlib import Path

import pytest

from rsp.check import check_card, check_pack, check_step, normalise, quote_found, safe_path

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def pack():
    return json.loads((FIX / "pack_min.json").read_text())


def test_normalise_collapses_whitespace():
    assert normalise("  a\n\t b  ") == "a b"


def test_quote_ignores_whitespace(tmp_path):
    (tmp_path / "a.go").write_text("func  Handle(ctx context.Context,\n\treq Request) error {")
    assert quote_found(tmp_path, "a.go", "func Handle(ctx context.Context, req Request) error")


def test_paraphrase_rejected(tmp_path):
    (tmp_path / "a.go").write_text('return errors.New("identity is required")')
    assert not quote_found(tmp_path, "a.go", "returns an error saying identity is required")


def test_short_quote_rejected(tmp_path):
    (tmp_path / "a.go").write_text("x := 1")
    assert not quote_found(tmp_path, "a.go", "x := 1")


def test_quote_outside_root_rejected(tmp_path):
    (tmp_path / "secret.txt").write_text("the secret value is here")
    root = tmp_path / "repo"
    root.mkdir()
    assert not quote_found(root, "../secret.txt", "the secret value is here")


@pytest.mark.parametrize("rel", ["../x", "/etc/passwd", "C:/x", "a/../../x", ""])
def test_safe_path_refuses(tmp_path, rel):
    assert safe_path(tmp_path, rel) is None


def test_safe_path_accepts_inside(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.go").write_text("x")
    assert safe_path(tmp_path, "a/b.go") == (tmp_path / "a" / "b.go").resolve()


def test_mcq_needs_four_distinct_options():
    errs = check_card({"t": "m", "q": "Q?", "o": ["a", "a", "b", "c"], "a": 0, "w": "x", "f": "a.go"})
    assert any("4" in e for e in errs)


def test_mcq_answer_in_range():
    assert check_card({"t": "m", "q": "Q?", "o": ["a", "b", "c", "d"], "a": 4, "w": "x", "f": "a.go"})


def test_card_file_must_be_relative():
    assert check_card({"t": "f", "q": "Q?", "b": "B", "f": "../x.go"})


def test_step_unknown_node():
    assert check_step([["nope"], "T", "text", "a.go"], {"x"})


def test_valid_pack_passes(pack):
    assert check_pack(pack) == []


def test_pack_rejects_non_github_link(pack):
    pack["url"] = "javascript:alert(1)"
    assert any("url" in e for e in check_pack(pack))


def test_pack_rejects_bad_id(pack):
    pack["id"] = "Bad Id!"
    assert any("id" in e for e in check_pack(pack))


def test_pack_needs_eight_cards(pack):
    pack["cards"] = pack["cards"][:7]
    pack["evidence"]["cards"] = pack["evidence"]["cards"][:7]
    assert any("cards" in e for e in check_pack(pack))


def test_pack_label_too_long(pack):
    p = copy.deepcopy(pack)
    p["nodes"][0][3] = "x" * 19
    assert any("nodes[0]" in e for e in check_pack(p))


def test_pack_edge_unknown_node(pack):
    pack["edges"].append(["n0", "zz", ""])
    assert any("edges" in e for e in check_pack(pack))


def test_pack_steps_count(pack):
    pack["steps"] = pack["steps"][:5]
    pack["evidence"]["steps"] = pack["evidence"]["steps"][:5]
    assert any("steps" in e for e in check_pack(pack))


@pytest.mark.parametrize("rel", ["a\x00b", "a\nb.go", "a\tb.go"])
def test_control_characters_refused(tmp_path, rel):
    assert safe_path(tmp_path, rel) is None
    assert not quote_found(tmp_path, rel, "some quote long enough")
