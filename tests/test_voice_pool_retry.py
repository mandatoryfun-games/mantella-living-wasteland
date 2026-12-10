"""A failed speaker-list fetch must not become a permanently empty voice pool.

`_ensure_voice_pool` once caught the failed fetch and then set the pool to
{"male": [], "female": []} - and because every later call returns early when
the pool "is not None", the empty pool was cached for the life of the process.
So `repair_voice` (which needs a real pool) could never repair anything, and
every settler registered after one slow TTS start was voiceless for good.

Rule: a failure leaves the pool UNKNOWN (None) so the next lookup retries,
bounded by a short backoff so a dead TTS is not hammered per conversation.
"""
import time

import pytest

from src.games.fallout4 import Fallout4


class _Resp:
    def __init__(self, speakers):
        self.status_code = 200
        self._speakers = speakers

    def json(self):
        return {"en": {"speakers": self._speakers}}


@pytest.fixture
def game(default_config):
    # These tests exercise the XTTS speaker-list fetch. (OmniVoice, the
    # default, builds its pool from the manifest instead - see
    # test_voice_pool_omnivoice.py.)
    from src.config.definitions.tts_definitions import TTSEnum
    default_config.tts_service = TTSEnum.XTTS
    return Fallout4(default_config)


def _failing(*a, **k):
    raise ConnectionError("tts not up yet")


class TestAFailureIsNotCachedAsEmpty:

    def test_after_a_failed_fetch_the_pool_is_still_unknown(self, game, monkeypatch):
        import requests
        monkeypatch.setattr(requests, "get", _failing)
        game._ensure_voice_pool()
        assert game._generic_npc_voice_pool is None, \
            "a failed fetch was cached as an empty pool - repair_voice can never work"

    def test_a_later_successful_fetch_builds_the_real_pool(self, game, monkeypatch):
        import requests
        monkeypatch.setattr(requests, "get", _failing)
        game._ensure_voice_pool()
        # allow the retry immediately for the test
        game._voice_pool_next_attempt = 0.0
        monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp(["rand_f01", "rand_m01"]))
        game._ensure_voice_pool()
        pool = game._generic_npc_voice_pool
        assert pool["male"] == ["rand_m01"] and pool["female"] == ["rand_f01"]
        assert pool["male_child"] == [] and pool["female_child"] == []

    def test_repair_voice_gets_the_pool_once_it_exists(self, game, monkeypatch, tmp_path):
        # The end-to-end promise: a settler registered voiceless gets a voice on
        # the first lookup after the TTS comes up.
        import requests
        monkeypatch.setattr(requests, "get", _failing)
        game._ensure_voice_pool()
        game._generic_npc_registry.register("BETTY01", gender=1, race="Human",
                                            original_name="Settler",
                                            voice_pool={"male": [], "female": []})
        assert game._generic_npc_registry.lookup("BETTY01").voice_model == ""
        game._voice_pool_next_attempt = 0.0
        monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp(["rand_f01", "rand_f02", "rand_m01"]))
        game._ensure_voice_pool()
        voice = game._generic_npc_registry.repair_voice("BETTY01", game._generic_npc_voice_pool)
        assert voice in ("rand_f01", "rand_f02")


class TestADeadTTSIsNotHammered:

    def test_a_second_call_inside_the_backoff_does_not_fetch_again(self, game, monkeypatch):
        import requests
        calls = []

        def counting(*a, **k):
            calls.append(1)
            raise ConnectionError("still down")
        monkeypatch.setattr(requests, "get", counting)
        game._ensure_voice_pool()
        game._ensure_voice_pool()
        game._ensure_voice_pool()
        assert len(calls) == 1

    def test_the_backoff_is_short_enough_to_recover_within_a_session(self, game):
        assert 5.0 <= Fallout4.VOICE_POOL_RETRY_SECONDS <= 120.0

    def test_after_the_backoff_it_tries_again(self, game, monkeypatch):
        import requests
        calls = []

        def counting(*a, **k):
            calls.append(1)
            raise ConnectionError("still down")
        monkeypatch.setattr(requests, "get", counting)
        game._ensure_voice_pool()
        game._voice_pool_next_attempt = time.monotonic() - 1.0
        game._ensure_voice_pool()
        assert len(calls) == 2


class TestASuccessfulFetchStillCaches:

    def test_a_good_pool_is_fetched_once(self, game, monkeypatch):
        import requests
        calls = []

        def ok(*a, **k):
            calls.append(1)
            return _Resp(["rand_f01", "rand_m01"])
        monkeypatch.setattr(requests, "get", ok)
        game._ensure_voice_pool()
        game._ensure_voice_pool()
        assert len(calls) == 1

    def test_an_empty_speaker_list_is_treated_as_a_failure_not_a_pool(self, game, monkeypatch):
        # A TTS that answers 200 with no speakers (still loading) is the same
        # situation as no answer: unknown, retry later.
        import requests
        monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp([]))
        game._ensure_voice_pool()
        assert game._generic_npc_voice_pool is None
