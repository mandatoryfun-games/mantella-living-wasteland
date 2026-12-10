"""Recording what the game and Python actually said to each other.

Unit tests only ever check what somebody thought to check. The bugs that
cost real play-testing time this week all lived BETWEEN requests - a second
radio call reusing the first call's operator, an event cooldown spent by one
read and lost by the next, a hang-up followed by a redial. No unit test was
ever going to find those, because each request in isolation was correct.

So: record every exchange during a real session, replay it offline. One play
session becomes a permanent regression test of the one seam that keeps
breaking.

Recording must never be able to damage a session. It is off unless asked
for, it never raises, and it never delays a reply.
"""
import json
import pathlib

import pytest

from src.wire_recorder import WireRecorder


class TestItRecordsExchanges:

    def test_one_exchange_is_one_line(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({"mantella_request_type": "mantella_initialize"},
                        {"mantella_reply_type": "mantella_init_completed"})
        lines = (tmp_path / "session.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["request"]["mantella_request_type"] == "mantella_initialize"
        assert entry["response"]["mantella_reply_type"] == "mantella_init_completed"

    def test_exchanges_keep_their_order(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        for i in range(5):
            recorder.record({"n": i}, {"n": i})
        entries = [json.loads(l) for l in
                   (tmp_path / "session.jsonl").read_text(encoding="utf-8").splitlines()]
        assert [e["request"]["n"] for e in entries] == [0, 1, 2, 3, 4]
        assert [e["seq"] for e in entries] == [0, 1, 2, 3, 4]

    def test_each_entry_is_timestamped(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({}, {})
        entry = json.loads((tmp_path / "session.jsonl").read_text(encoding="utf-8"))
        assert isinstance(entry["t"], (int, float))

    def test_the_directory_is_created(self, tmp_path):
        recorder = WireRecorder(tmp_path / "deep" / "down" / "session.jsonl")
        recorder.record({}, {})
        assert (tmp_path / "deep" / "down" / "session.jsonl").is_file()


class TestItCannotBreakASession:
    """A diagnostic that can end a conversation is worse than no diagnostic."""

    def test_an_unwritable_path_does_not_raise(self, tmp_path):
        # A directory where the file should be.
        target = tmp_path / "session.jsonl"
        target.mkdir()
        recorder = WireRecorder(target)
        recorder.record({"a": 1}, {"b": 2})          # must not raise

    def test_unserialisable_content_does_not_raise(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({"bad": object()}, {"ok": 1})

    def test_it_keeps_working_after_a_failure(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({"bad": object()}, {})
        recorder.record({"good": 1}, {})
        text = (tmp_path / "session.jsonl").read_text(encoding="utf-8")
        assert "good" in text

    def test_recording_is_off_unless_asked_for(self, monkeypatch):
        from src.wire_recorder import recorder_from_environment
        monkeypatch.delenv("MANTELLA_RECORD_WIRE", raising=False)
        assert recorder_from_environment() is None

    def test_the_environment_switch_turns_it_on(self, monkeypatch, tmp_path):
        from src.wire_recorder import recorder_from_environment
        monkeypatch.setenv("MANTELLA_RECORD_WIRE", str(tmp_path / "s.jsonl"))
        recorder = recorder_from_environment()
        assert recorder is not None
        recorder.record({}, {})
        assert (tmp_path / "s.jsonl").is_file()


class TestSecretsStayOut:
    """A recording is meant to be shareable - attached to a bug report,
    committed as a fixture. Nothing in it may be a credential."""

    def test_anything_that_looks_like_a_key_is_redacted(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record(
            {"api_key": "sk-secret", "nested": {"secret_key": "sk-also-secret"}},
            {"authorization": "Bearer sk-nope", "harmless": "keep me"})
        text = (tmp_path / "session.jsonl").read_text(encoding="utf-8")
        assert "sk-secret" not in text
        assert "sk-also-secret" not in text
        assert "sk-nope" not in text
        assert "keep me" in text

    def test_ordinary_game_data_is_untouched(self, tmp_path):
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({"mantella_actor_name": "Piper"}, {})
        assert "Piper" in (tmp_path / "session.jsonl").read_text(encoding="utf-8")


class TestReadingARecordingBack:

    def test_a_recording_round_trips(self, tmp_path):
        from src.wire_recorder import load_recording
        recorder = WireRecorder(tmp_path / "session.jsonl")
        recorder.record({"mantella_request_type": "a"}, {"mantella_reply_type": "x"})
        recorder.record({"mantella_request_type": "b"}, {"mantella_reply_type": "y"})
        exchanges = load_recording(tmp_path / "session.jsonl")
        assert [e.request["mantella_request_type"] for e in exchanges] == ["a", "b"]
        assert [e.response["mantella_reply_type"] for e in exchanges] == ["x", "y"]

    def test_a_truncated_last_line_is_ignored(self, tmp_path):
        from src.wire_recorder import load_recording
        path = tmp_path / "session.jsonl"
        path.write_text('{"seq": 0, "request": {}, "response": {}}\n{"seq": 1, "req',
                        encoding="utf-8")
        # A session that ended in a crash - the interesting kind - stops
        # mid-write. The rest of the recording is still usable.
        assert len(load_recording(path)) == 1

    def test_a_missing_file_reads_as_empty(self, tmp_path):
        from src.wire_recorder import load_recording
        assert load_recording(tmp_path / "nope.jsonl") == []
