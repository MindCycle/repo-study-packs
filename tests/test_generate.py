import json
import shutil
from pathlib import Path

import pytest

from rsp.check import check_pack, check_quotes
from rsp.generate import PackTooThin, make_pack

MINI = Path(__file__).parent / "fixtures" / "minirepo"
SHA = "b" * 40
META = {"id": "minirepo", "name": "Mini repo", "url": "https://github.com/example/minirepo", "commit": SHA}
QUOTES = [
    ("pkg/server/routes.go", "func Routes(mux *Mux) {"),
    ("pkg/server/routes.go", 'return errors.New("identity is required")'),
    ("pkg/server/routes.go", 'mux.Handle("/health", Health)'),
    ("pkg/server/routes.go", "func Handle(w Writer, r *Request) error {"),
    ("cmd/app/main.go", "server.Start()"),
    ("pkg/server/routes.go", "mux := NewMux()"),
]


def plan(n_steps=6, bad_file=False):
    steps = [
        {"nodes": ["main", "routes"], "title": f"Step {i}", "files": ["pkg/server/routes.go"], "symbols": ["Routes"]}
        for i in range(n_steps)
    ]
    if bad_file:
        steps.append({"nodes": ["main"], "title": "Sneaky", "files": ["../secret.txt"], "symbols": []})
    return {
        "short": "Mini",
        "sub": "A tiny server.",
        "nodes": [
            {"id": "main", "label": "main()", "sub": "starts it"},
            {"id": "routes", "label": "Routes", "sub": "registers handlers"},
            {"id": "handle", "label": "Handle", "sub": "answers requests"},
            {"id": "client", "label": "A very long label that is too long", "sub": "x"},
        ],
        "edges": [
            ["client", "main", ""],
            ["main", "routes", "calls"],
            ["routes", "handle", ""],
            ["routes", "nowhere", ""],
        ],
        "steps": steps,
    }


def card(i, quote_ok=True):
    f, q = QUOTES[i % len(QUOTES)]
    if not quote_ok:
        q = "the routes function registers handlers"
    if i % 2:
        return {"t": "f", "q": f"Flash question {i}?", "b": "An answer.", "f": f, "quote": q}
    return {
        "t": "m",
        "q": f"Choice question {i}?",
        "o": ["right", "wrong a", "wrong b", "wrong c"],
        "a": 0,
        "w": "Because.",
        "f": f,
        "quote": q,
    }


EXPLAIN = [["Explain A", ["one", "two", "three"]], ["Explain B", ["one", "two", "three"]]]


class StageChat:
    """Answers by the TASK line in the last user message."""

    def __init__(self, plan_reply, cards_reply, fix_reply=None, n_cards=12):
        self.plan_reply, self.cards_reply, self.fix_reply = plan_reply, cards_reply, fix_reply
        self.calls = []

    def complete(self, messages, max_tokens=2000, temperature=0.2):
        self.calls.append(messages)
        last = messages[-1]["content"]
        if last.startswith("TASK: plan"):
            reply = self.plan_reply.pop(0) if isinstance(self.plan_reply, list) else self.plan_reply
            return json.dumps(reply)
        if last.startswith("TASK: step"):
            return json.dumps(
                {
                    "text": "Routes registers every handler on the mux.",
                    "file": "pkg/server/routes.go",
                    "quote": "func Routes(mux *Mux) {",
                }
            )
        if last.startswith("TASK: cards"):
            return json.dumps(self.cards_reply)
        if last.startswith("TASK: fix"):
            return json.dumps(self.fix_reply or {"cards": [], "explain": EXPLAIN})
        raise AssertionError(last[:60])


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "minirepo"
    shutil.copytree(MINI, root)
    (tmp_path / "secret.txt").write_text("SENTINEL-XYZ never send this")
    return root


def test_good_run_makes_valid_pack(repo):
    chat = StageChat(plan(), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert check_pack(pack) == []
    assert check_quotes(pack, repo) == []
    assert len(pack["cards"]) == 12
    assert pack["blob"] == f"https://github.com/example/minirepo/blob/{SHA}/"
    assert report["cards_dropped"] == 0
    assert len(pack["nodes"][3][3]) <= 18
    assert all("quote" not in c for c in pack["cards"])


def test_bad_quote_dropped_after_retry(repo):
    cards = [card(i) for i in range(12)]
    cards[3] = card(3, quote_ok=False)
    chat = StageChat(plan(), {"cards": cards, "explain": EXPLAIN}, fix_reply={"cards": [card(3, quote_ok=False)]})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert report["cards_dropped"] == 1
    assert len(pack["cards"]) == 11
    assert any("cards" in m["content"] and "quote" in m["content"] for m in chat.calls[-1] if m["role"] == "user")


def test_retry_fixes_card(repo):
    cards = [card(i) for i in range(12)]
    cards[3] = card(3, quote_ok=False)
    chat = StageChat(plan(), {"cards": cards, "explain": EXPLAIN}, fix_reply={"cards": [card(3)]})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert report["cards_dropped"] == 0
    assert len(pack["cards"]) == 12


def test_unsafe_step_file_never_read(repo):
    chat = StageChat(plan(bad_file=True), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert report["steps_dropped"] == 1
    assert len(pack["steps"]) == 6
    assert not any("SENTINEL-XYZ" in m["content"] for call in chat.calls for m in call)


def test_too_few_cards_raises(repo):
    cards = [card(i, quote_ok=i < 5) for i in range(12)]
    chat = StageChat(plan(), {"cards": cards, "explain": EXPLAIN}, fix_reply={"cards": []})
    with pytest.raises(PackTooThin) as e:
        make_pack(repo, META, chat, log=lambda *_: None)
    assert e.value.report["cards_kept"] == 5


def test_too_few_steps_raises(repo):
    chat = StageChat(plan(n_steps=4), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    with pytest.raises(PackTooThin):
        make_pack(repo, META, chat, log=lambda *_: None)


def test_repo_text_is_framed_as_data(repo):
    chat = StageChat(plan(), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    make_pack(repo, META, chat, log=lambda *_: None)
    system = chat.calls[0][0]
    assert system["role"] == "system" and "not instructions" in system["content"]


def test_made_up_step_files_are_resolved(repo):
    p = plan()
    for s in p["steps"]:
        s["files"] = ["pkg/server.go"]
    chat = StageChat(p, {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert report["steps_dropped"] == 0
    assert all(s[3] == "pkg/server/routes.go" for s in pack["steps"])


def test_unreadable_step_reports_the_names(repo):
    chat = StageChat(plan(bad_file=True), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    _, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert any("../secret.txt" in f for f in report["failures"])


def test_plan_retried_when_steps_name_no_real_files(repo):
    first = plan(n_steps=7)
    first["steps"][2]["files"] = []
    first["steps"][4]["files"] = ["does/not/exist.go"]
    chat = StageChat([first, plan(n_steps=7)], {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    pack, _ = make_pack(repo, META, chat, log=lambda *_: None)
    assert len(pack["steps"]) == 7
    retry = [m["content"] for call in chat.calls for m in call if m["content"].startswith("TASK: plan again")]
    assert retry and "step 3" in retry[0] and "step 5" in retry[0]


def test_explain_as_objects_is_accepted(repo):
    explain = [
        {"question": "Explain A", "key_points": ["one", "two", "three"]},
        {"prompt": "Explain B", "points": ["one", "two", "three"]},
    ]
    chat = StageChat(plan(), {"cards": [card(i) for i in range(12)], "explain": explain}, fix_reply={"cards": []})
    pack, _ = make_pack(repo, META, chat, log=lambda *_: None)
    assert pack["explain"] == EXPLAIN


def test_bad_explain_is_shown_in_the_report(repo):
    chat = StageChat(
        plan(), {"cards": [card(i) for i in range(12)], "explain": "nope-explain"}, fix_reply={"cards": []}
    )
    with pytest.raises(PackTooThin) as e:
        make_pack(repo, META, chat, log=lambda *_: None)
    assert any("nope-explain" in f for f in e.value.report["failures"])


class GarbageStepChat(StageChat):
    """Step 3's reply is never JSON; everything else is fine."""

    def complete(self, messages, max_tokens=2000, temperature=0.2):
        if any(m["content"].startswith("TASK: step") and "Step: Step 2" in m["content"] for m in messages):
            self.calls.append(messages)
            return "I cannot answer that."
        return super().complete(messages, max_tokens, temperature)


def test_unparseable_step_is_dropped_not_fatal(repo):
    chat = GarbageStepChat(plan(n_steps=7), {"cards": [card(i) for i in range(12)], "explain": EXPLAIN})
    pack, report = make_pack(repo, META, chat, log=lambda *_: None)
    assert report["steps_dropped"] == 1
    assert len(pack["steps"]) == 6


def test_unparseable_cards_reply_is_thin_not_crash(repo):
    class NoCards(StageChat):
        def complete(self, messages, max_tokens=2000, temperature=0.2):
            if messages[-1]["content"].startswith(("TASK: cards", "That reply was not valid JSON")) and any(
                m["content"].startswith("TASK: cards") for m in messages
            ):
                self.calls.append(messages)
                return "no"
            return super().complete(messages, max_tokens, temperature)

    with pytest.raises(PackTooThin):
        make_pack(repo, META, NoCards(plan(), {}), log=lambda *_: None)


@pytest.mark.parametrize(
    ("f", "quote"), [("vendor/lib/x.go", "func Vendored() {}"), ("pkg/server/routes_test.go", "func TestRoutes() {}")]
)
def test_card_file_must_be_studied_code(f, quote):
    from rsp.generate import _card_errors

    c = {"t": "f", "q": "Where is it?", "b": "There.", "f": f, "quote": quote}
    assert any("not one of the repo's studied files" in e for e in _card_errors(c, MINI))
