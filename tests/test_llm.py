import pytest

from rsp.llm import Chat, ask_json, extract_json


class FakeChat:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages, max_tokens=2000, temperature=0.2):
        self.calls.append(list(messages))
        return self.replies.pop(0)


def test_fenced_json():
    assert extract_json('Here:\n```json\n{"a": 1}\n```') == {"a": 1}


def test_prose_around_json():
    assert extract_json('Sure! {"a": {"b": "}"}} hope that helps') == {"a": {"b": "}"}}


def test_list_json():
    assert extract_json("[1, 2]") == [1, 2]


def test_truncated_raises():
    with pytest.raises(ValueError):
        extract_json('{"a": [1, 2')


def test_ask_json_retries_once():
    chat = FakeChat(['{"a": [1, 2', '{"a": [1, 2]}'])
    assert ask_json(chat, [{"role": "user", "content": "x"}]) == {"a": [1, 2]}
    assert len(chat.calls) == 2
    assert "not valid JSON" in chat.calls[1][-1]["content"]


def test_ask_json_gives_up():
    chat = FakeChat(["nope", "still nope"])
    with pytest.raises(ValueError):
        ask_json(chat, [{"role": "user", "content": "x"}])


@pytest.mark.parametrize("url", ["file:///x", "ftp://x", "localhost:11434"])
def test_chat_needs_http(url):
    with pytest.raises(ValueError):
        Chat(url, "m")


def test_chat_strips_v1_for_tags():
    c = Chat("http://localhost:11434/v1/", "m")
    assert c.base_url == "http://localhost:11434/v1"
    assert c.server_root == "http://localhost:11434"


def test_fence_preferred_over_stray_brackets():
    assert extract_json('Step [1] follows:\n```json\n{"a": 1}\n```') == {"a": 1}


def test_object_preferred_over_earlier_list():
    assert extract_json('See [1] and then {"a": 1}') == {"a": 1}


def test_cut_off_object_raises_even_with_complete_inner_value():
    with pytest.raises(ValueError):
        extract_json('{"nodes":[{"id":"a"},{"id":"b"')


def test_cut_off_reply_gets_the_retry():
    chat = FakeChat(['{"cards":[{"q":"x"},{"q":', '{"cards": []}'])
    assert ask_json(chat, [{"role": "user", "content": "x"}]) == {"cards": []}
