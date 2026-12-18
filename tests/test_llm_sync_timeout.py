"""A synchronous LLM call must not be able to hang the game.

The streaming path guards itself (15s to first chunk, 10s between chunks).
The synchronous path did not: `generate_sync_client` built an OpenAI client
with no `timeout=`, inheriting the library default of 600 seconds with two
retries, and held the generation lock throughout.

The goodbye line made that reachable on the worst possible path. It is
generated synchronously while the conversation is closing, and Papyrus gives
up after about 115 seconds - so a slow provider meant the player said
goodbye, the NPC went silent, and the conversation never closed.
"""
import pytest

from src.llm.client_base import ClientBase


class TestTheSyncClientIsBounded:

    def test_a_timeout_is_always_set(self, monkeypatch):
        captured = {}

        class FakeOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr("src.llm.client_base.OpenAI", FakeOpenAI)
        client = ClientBase.__new__(ClientBase)
        client._api_key = "k"
        client._base_url = "u"
        client._header = {}
        client.generate_sync_client()

        assert captured.get("timeout"), "no timeout - inherits the 600s default"
        assert captured["timeout"] <= 180

    def test_retries_are_bounded(self, monkeypatch):
        captured = {}

        class FakeOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr("src.llm.client_base.OpenAI", FakeOpenAI)
        client = ClientBase.__new__(ClientBase)
        client._api_key = "k"
        client._base_url = "u"
        client._header = {}
        client.generate_sync_client()

        # Two retries multiply the wait by three.
        assert captured.get("max_retries") is not None
        assert captured["max_retries"] <= 1

    def test_a_caller_can_ask_for_a_shorter_deadline(self, monkeypatch):
        captured = {}

        class FakeOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr("src.llm.client_base.OpenAI", FakeOpenAI)
        client = ClientBase.__new__(ClientBase)
        client._api_key = "k"
        client._base_url = "u"
        client._header = {}
        client.generate_sync_client(timeout=7.5)

        assert captured["timeout"] == 7.5


class TestATimeoutIsNotAnException:
    """A timed-out goodbye must fall back to the configured list, not
    propagate out of the conversation-ending path."""

    class _Thread:
        """Just enough of message_thread for the request path."""

        def get_openai_messages(self):
            return [{"role": "user", "content": "hi"}]

    def _client(self, monkeypatch, raises):
        class FakeCompletions:
            def create(self, **kwargs):
                raise raises

        class FakeOpenAI:
            def __init__(self, **kwargs):
                self.chat = type("C", (), {"completions": FakeCompletions()})()

            def close(self):
                pass

        monkeypatch.setattr("src.llm.client_base.OpenAI", FakeOpenAI)
        from threading import Lock
        client = ClientBase.__new__(ClientBase)
        client._api_key = "k"
        client._base_url = "u"
        client._header = {}
        client._request_params = {}
        client._generation_lock = Lock()
        client._model_name = "m"
        return client

    def test_a_timeout_returns_none(self, monkeypatch):
        import httpx
        from openai import APITimeoutError
        client = self._client(
            monkeypatch, APITimeoutError(request=httpx.Request("POST", "http://x")))
        assert client._request_call_full(self._Thread()) is None

    def test_a_connection_error_returns_none(self, monkeypatch):
        import httpx
        from openai import APIConnectionError
        client = self._client(
            monkeypatch,
            APIConnectionError(request=httpx.Request("POST", "http://x")))
        assert client._request_call_full(self._Thread()) is None

    def test_the_lock_is_released_after_a_timeout(self, monkeypatch):
        import httpx
        from openai import APITimeoutError
        client = self._client(
            monkeypatch, APITimeoutError(request=httpx.Request("POST", "http://x")))
        client._request_call_full(self._Thread())
        assert client._generation_lock.acquire(blocking=False), "lock was leaked"
        client._generation_lock.release()


class TestTheGoodbyeAsksForAShortDeadline:
    """Even a bounded default is far too long here: the game is waiting on
    the conversation to close."""

    def test_the_goodbye_deadline_is_short(self):
        from src.goodbye import GOODBYE_TIMEOUT
        assert 0 < GOODBYE_TIMEOUT <= 20

    def test_it_is_well_inside_the_games_own_deadline(self):
        from src.goodbye import GOODBYE_TIMEOUT
        # Papyrus gives up at ~115s; the goodbye is one step of the ending.
        assert GOODBYE_TIMEOUT < 115 / 4
