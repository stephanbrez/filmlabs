"""Unit tests for the LLM client: env config and multimodal content.

`complete` is tested through its request body by stubbing urllib, so no
network is touched.
"""

import json
import urllib.request
from typing import Any, cast
from unittest import mock

import pytest

from filmlabs.ingest import llm


class _Response:
    """Minimal urlopen result: an iterable of body chunks, plus read()."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def read(self, n: int = -1) -> bytes:
        return self._body

    def __iter__(self) -> Any:  # json.load iterates the response object
        return iter([self._body])


def _capture_urlopen(captured: list[Any], reply: bytes) -> Any:
    def fake_urlopen(request: urllib.request.Request, timeout: float) -> _Response:
        assert isinstance(request.data, bytes)
        captured.append(json.loads(request.data))
        return _Response(reply)

    return fake_urlopen


def test_config_defaults_vision_model() -> None:
    base_url, model, vision_model, api_key = llm.config_from_env(
        {"FILMLABS_LLM_BASE_URL": "https://llm.example/v1", "FILMLABS_LLM_API_KEY": "k"}
    )
    assert model == llm.DEFAULT_MODEL
    assert vision_model == "gemini-3.8-flash"
    assert base_url == "https://llm.example/v1" and api_key == "k"


def test_complete_text_only_user_content_is_a_string() -> None:
    captured: list[Any] = []
    reply = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
    with mock.patch.object(
        cast(Any, llm).urllib.request, "urlopen", _capture_urlopen(captured, reply)
    ):
        out = llm.complete("https://llm.example/v1", "m1", "k", "sys", "hi")
    body = captured[0]
    assert body["model"] == "m1"
    assert body["messages"][1]["content"] == "hi"
    assert out == "ok"


def test_complete_with_images_sends_image_parts() -> None:
    captured: list[Any] = []
    reply = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
    with mock.patch.object(
        cast(Any, llm).urllib.request, "urlopen", _capture_urlopen(captured, reply)
    ):
        llm.complete(
            "https://llm.example/v1",
            "gemini-3.8-flash",
            "k",
            "sys",
            "read the prices",
            ["https://tally.example/r.jpg"],
        )
    content = captured[0]["messages"][1]["content"]
    assert content == [
        {"type": "text", "text": "read the prices"},
        {"type": "image_url", "image_url": {"url": "https://tally.example/r.jpg"}},
    ]


def test_config_error_names_missing_vars() -> None:
    with pytest.raises(llm.LLMConfigError, match="FILMLABS_LLM_BASE_URL"):
        llm.config_from_env({})
