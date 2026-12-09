"""Replaying a recorded session, with no game running.

A recording is a list of exactly what the game sent. Feeding it back through
the same endpoint, with the LLM and TTS faked, exercises the real request
handling, the real conversation state machine and the real prompt building -
in the real order. That order is the point: every expensive bug this week
lived between requests, not inside one.

What is compared is a NORMALISED trace, not the raw reply. An NPC's actual
words come from a model and a voiceline path has a timestamp in it; neither
is stable and neither is what broke. What is stable, and what did break, is
the shape of the exchange: which reply type came back, who spoke, what
actions were attached.
"""
import json
import pathlib

import pytest

from src.http.communication_constants import communication_constants as comm_consts
from src.wire_recorder import Exchange, WireRecorder, load_recording
from src.wire_replay import replay, trace_of

RECORDINGS = pathlib.Path(__file__).resolve().parent / "recordings"


class TestTheTrace:
    """What a reply is reduced to before comparison."""

    def test_the_reply_type_is_kept(self):
        entry = trace_of({comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK})
        assert entry["reply_type"] == comm_consts.KEY_REPLYTYPE_NPCTALK

    def test_the_speaker_is_kept(self):
        entry = trace_of({
            comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK,
            comm_consts.KEY_ACTOR_SPEAKER: "Piper",
        })
        assert entry["speaker"] == "Piper"

    def test_the_spoken_words_are_not(self):
        # Model output. Different every run, and never the thing that broke.
        entry = trace_of({
            comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK,
            comm_consts.KEY_ACTOR_LINETOSPEAK: "Whatever the model said this time",
        })
        assert "Whatever the model said this time" not in json.dumps(entry)

    def test_actions_are_kept_because_they_are_the_contract(self):
        entry = trace_of({
            comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK,
            comm_consts.KEY_ACTOR_ACTIONS: [comm_consts.ACTION_ENDCONVERSATION],
        })
        assert entry["actions"] == [comm_consts.ACTION_ENDCONVERSATION]

    def test_an_error_reply_is_never_silently_equal_to_a_good_one(self):
        good = trace_of({comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK})
        bad = trace_of({comm_consts.KEY_REPLYTYPE: "error"})
        assert good != bad

    def test_it_survives_a_junk_reply(self):
        for reply in ({}, None, {"unexpected": 1}):
            trace_of(reply)


class TestReplayingASession:

    def _recording(self, tmp_path, requests):
        recorder = WireRecorder(tmp_path / "s.jsonl")
        for request in requests:
            recorder.record(request, {})
        return load_recording(tmp_path / "s.jsonl")

    def test_every_request_is_sent_in_order(self, production_like_client, tmp_path):
        sent = []
        original = production_like_client.post

        def spy(url, json=None, **kwargs):
            sent.append(json.get(comm_consts.KEY_REQUESTTYPE))
            return original(url, json=json, **kwargs)

        production_like_client.post = spy
        exchanges = self._recording(tmp_path, [
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
        ])
        replay(production_like_client, exchanges)
        assert sent == [comm_consts.KEY_REQUESTTYPE_INIT] * 2

    def test_it_returns_one_trace_entry_per_exchange(self, production_like_client,
                                                     tmp_path):
        exchanges = self._recording(tmp_path, [
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
        ])
        assert len(replay(production_like_client, exchanges)) == 2

    def test_an_init_replays_to_an_init_completed(self, production_like_client,
                                                  tmp_path):
        exchanges = self._recording(tmp_path, [
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
        ])
        got = replay(production_like_client, exchanges)
        assert got[0]["reply_type"] == comm_consts.KEY_REPLYTTYPE_INITCOMPLETED

    def test_an_empty_recording_is_not_an_error(self, production_like_client):
        assert replay(production_like_client, []) == []

    def test_a_replay_never_reaches_the_network(self, production_like_client,
                                                tmp_path):
        # The whole point is that it runs with nothing but the recording.
        exchanges = self._recording(tmp_path, [
            {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_INIT},
        ])
        replay(production_like_client, exchanges)      # conftest blocks outbound


class TestARecordedSessionIsAFixture:
    """Real recordings are dropped into tests/recordings/ and replay from
    there. Until one exists this proves the loader handles the directory."""

    def test_the_directory_exists_with_a_readme(self):
        assert RECORDINGS.is_dir()
        assert (RECORDINGS / "README.md").is_file()

    def test_every_recorded_session_still_replays(self, production_like_client):
        # Looped rather than parametrized: an empty parametrize is reported
        # as a SKIP, and the suite is meant to have none - a skip here would
        # look exactly like a passing replay.
        recordings = sorted(RECORDINGS.glob("*.jsonl"))
        for recording in recordings:
            exchanges = load_recording(recording)
            assert exchanges, f"{recording.name} is empty"
            got = replay(production_like_client, exchanges)
            assert len(got) == len(exchanges)
            errors = [i for i, entry in enumerate(got)
                      if entry.get("reply_type") == "error"]
            assert not errors, (
                f"{recording.name}: replay produced errors at exchanges {errors}")

    def test_it_says_so_when_there_is_nothing_to_replay(self):
        # Not a failure - there may genuinely be no recordings yet - but it
        # should be visible rather than looking like coverage that exists.
        recordings = sorted(RECORDINGS.glob("*.jsonl"))
        if not recordings:
            print("No recorded sessions yet - see tests/recordings/README.md")
        assert RECORDINGS.is_dir()
