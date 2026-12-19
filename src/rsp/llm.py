"""Minimal client for any OpenAI-compatible chat endpoint, and tolerant JSON extraction from replies."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Protocol


class ChatLike(Protocol):
    def complete(self, messages: list[dict[str, str]], max_tokens: int = 2000, temperature: float = 0.2) -> str: ...


class Chat:
    def __init__(self, base_url: str, model: str, api_key: str = "none", timeout: float = 600, json_mode: bool = True):
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("endpoint must be an http or https URL")
        self.base_url = base_url.rstrip("/")
        self.server_root = self.base_url.removesuffix("/v1")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.json_mode = json_mode

    def complete(self, messages: list[dict[str, str]], max_tokens: int = 2000, temperature: float = 0.2) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "seed": 7,
            "max_tokens": max_tokens,
        }
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(  # noqa: S310 - scheme checked in __init__
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - scheme checked in __init__
            data = json.load(resp)
        return (data["choices"][0]["message"].get("content") or "").strip()

    def info(self) -> dict[str, str]:
        """Endpoint, model name and, from an Ollama server, the model's content digest."""
        digest = ""
        try:
            with urllib.request.urlopen(f"{self.server_root}/api/tags", timeout=10) as resp:  # noqa: S310
                for m in json.load(resp).get("models", []):
                    if self.model in (m.get("name"), m.get("model")):
                        digest = m.get("digest") or ""
        except (OSError, ValueError, urllib.error.URLError):
            pass
        return {"endpoint": self.base_url, "name": self.model, "digest": digest}


FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> Any:
    """Return the JSON a reply carries: a ```json fence if there is one, else the first top-level object (or, with
    no object at all, the first array). A value that is opened but never closed raises, so the caller can ask again."""
    for m in FENCE_RE.finditer(text):
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
    for opener in "{[":
        start = text.find(opener)
        while start != -1:
            end = _match(text, start)
            if end is None:
                raise ValueError("the JSON in the reply is cut off")
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                start = text.find(opener, end + 1)
    raise ValueError("no JSON found")


def _match(text: str, start: int) -> int | None:
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
            if depth == 0:
                return i
    return None


def ask_json(chat: ChatLike, messages: list[dict[str, str]], retries: int = 1, max_tokens: int = 3000) -> Any:
    msgs = list(messages)
    for attempt in range(retries + 1):
        reply = chat.complete(msgs, max_tokens=max_tokens)
        try:
            return extract_json(reply)
        except ValueError as e:
            if attempt == retries:
                raise ValueError(f"model reply was not valid JSON after {retries + 1} tries") from e
            msgs = [
                *msgs,
                {"role": "assistant", "content": reply[:4000]},
                {"role": "user", "content": "That reply was not valid JSON. Reply again with only the complete JSON."},
            ]
    raise AssertionError("unreachable")
