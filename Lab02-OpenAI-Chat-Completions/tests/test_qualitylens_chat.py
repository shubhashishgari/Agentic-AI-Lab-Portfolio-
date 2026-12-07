"""Offline tests for qualitylens_chat.py.

A fake client replaces the real API, so these tests need no key and no
network. They check memory, the sliding window, input validation and the
exception handling, including retries that are hard to trigger on demand.

Run: pytest -q
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import openai
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import qualitylens_chat as ql  # noqa: E402


def api_error(cls, message="error"):
    """Build an SDK exception without a real HTTP response.

    The SDK's exception constructors need a response object whose type
    changes between SDK versions, so the tests skip the constructor and
    set the message directly.
    """
    err = cls.__new__(cls)
    Exception.__init__(err, message)
    err.message = message
    return err


class FakeClient:
    """Mimics client.chat.completions.create(). Each item in `script` is
    either a reply string or an exception to raise."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        message = SimpleNamespace(content=item)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(ql.time, "sleep", lambda s: None)


def test_single_turn_sends_system_and_user_only():
    client = FakeClient(["answer"])
    assert ql.single_turn(client, "What is Cpk?", "m", system_prompt="SYS") == "answer"
    msgs = client.calls[0]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user"]


def test_session_remembers_previous_exchange():
    client = FakeClient(["first reply", "second reply"])
    s = ql.ChatSession(client, "m", system_prompt="SYS")
    s.ask("Spec is 20.00 +/- 0.05")
    s.ask("What spec did I give?")
    msgs = client.calls[1]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[1]["content"] == "Spec is 20.00 +/- 0.05"
    assert s.turns == 2


def test_sliding_window_drops_oldest_exchange():
    client = FakeClient(["r1", "r2", "r3"])
    s = ql.ChatSession(client, "m", system_prompt="SYS", max_turns=1)
    s.ask("q1")
    s.ask("q2")
    s.ask("q3")
    sent = [m["content"] for m in client.calls[2]["messages"]]
    assert sent == ["SYS", "q2", "r2", "q3"]   # q1 is outside the window
    assert s.turns == 3                          # but still kept in full history


def test_reset_clears_memory():
    client = FakeClient(["r1", "r2"])
    s = ql.ChatSession(client, "m", system_prompt="SYS")
    s.ask("q1")
    s.reset()
    s.ask("q2")
    assert len(client.calls[1]["messages"]) == 2


@pytest.mark.parametrize("bad", ["", "   ", None, "x" * (ql.MAX_INPUT_CHARS + 1)])
def test_invalid_input_rejected_without_api_call(bad):
    client = FakeClient([])
    with pytest.raises(ValueError):
        ql.single_turn(client, bad, "m", system_prompt="SYS")
    assert client.calls == []


def test_rate_limit_is_retried_then_succeeds():
    err = api_error(openai.RateLimitError, "slow down")
    client = FakeClient([err, err, "ok"])
    assert ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", verbose=False) == "ok"
    assert len(client.calls) == 3


def test_gives_up_after_max_retries():
    err = api_error(openai.InternalServerError, "down")
    client = FakeClient([err] * 4)
    with pytest.raises(ql.QualityLensError, match="still unavailable"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", retries=3, verbose=False)
    assert len(client.calls) == 4


def test_bad_key_is_not_retried():
    err = api_error(openai.AuthenticationError, "bad key")
    client = FakeClient([err])
    with pytest.raises(ql.QualityLensError, match="API key was rejected"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", verbose=False)
    assert len(client.calls) == 1


def test_invalid_key_reported_as_400_is_recognised():
    """Gemini returns 400 for a bad key; the user should still be told it is the key."""
    err = api_error(openai.BadRequestError, "Error code: 400")
    err.body = [{"error": {"message": "API key not valid. Please pass a valid API key.",
                           "status": "INVALID_ARGUMENT"}}]
    client = FakeClient([err])
    with pytest.raises(ql.QualityLensError, match="API key was rejected"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", verbose=False)


def test_other_bad_request_keeps_its_message():
    err = api_error(openai.BadRequestError, "Error code: 400 - temperature out of range")
    err.body = None
    client = FakeClient([err])
    with pytest.raises(ql.QualityLensError, match="request was rejected"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", verbose=False)


def test_unknown_model_message():
    err = api_error(openai.NotFoundError, "no model")
    client = FakeClient([err])
    with pytest.raises(ql.QualityLensError, match="not found"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "missing-model", verbose=False)


def test_failed_call_is_not_saved_to_memory():
    err = api_error(openai.AuthenticationError, "bad key")
    client = FakeClient([err])
    s = ql.ChatSession(client, "m", system_prompt="SYS")
    with pytest.raises(ql.QualityLensError):
        s.ask("q1")
    assert s.history == []


def test_empty_reply_raises():
    client = FakeClient([""])
    with pytest.raises(ql.QualityLensError, match="empty reply"):
        ql.call_chat(client, [{"role": "user", "content": "hi"}], "m", verbose=False)


def test_missing_key_gives_setup_instructions(monkeypatch):
    monkeypatch.delenv(ql.API_KEY_NAME, raising=False)
    with pytest.raises(RuntimeError, match="add a secret"):
        ql.load_api_key()


def test_mask_key_hides_key():
    masked = ql.mask_key("AIzaSyExampleExampleExample")
    assert masked.startswith("AIza...") and "Example" not in masked


def test_system_prompt_file_is_loaded():
    assert "QualityLens" in ql.load_system_prompt()
    assert "PRIORITY RULES" in ql.load_system_prompt()
