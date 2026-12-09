"""Making a raw recording into something worth keeping.

The game polls for a reply every few seconds, so most of a recorded session
is the same continue_conversation request repeated with the same answer.
That is bulk, not information: it makes the file too big to keep as a test
fixture and tells you nothing a single poll would not.

Trimming collapses those runs while preserving the SEQUENCE, which is the
only reason the recording exists. The first and last poll of each run are
kept - the first because it is the one that produced the transition, the
last because the reply that ends a run is the interesting one.
"""
import json

import pytest

from src.http.communication_constants import communication_constants as comm_consts
from src.wire_recorder import Exchange
from src.wire_tools import summarise, trim

CONTINUE = comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION
START = comm_consts.KEY_REQUESTTYPE_STARTCONVERSATION
PLAYER = comm_consts.KEY_REQUESTTYPE_PLAYERINPUT
NPC_TALK = comm_consts.KEY_REPLYTYPE_NPCTALK
PLAYER_TALK = comm_consts.KEY_REPLYTYPE_PLAYERTALK


def exchange(seq, request_type, reply_type):
    return Exchange(seq=seq,
                    request={comm_consts.KEY_REQUESTTYPE: request_type},
                    response={comm_consts.KEY_REPLYTYPE: reply_type},
                    t=float(seq))


class TestSummarising:

    def test_it_counts_the_request_types(self):
        report = summarise([exchange(0, START, NPC_TALK)]
                           + [exchange(i, CONTINUE, PLAYER_TALK) for i in range(1, 5)])
        assert report["total"] == 5
        assert report["by_request_type"][CONTINUE] == 4
        assert report["by_request_type"][START] == 1

    def test_it_reports_the_span_in_seconds(self):
        report = summarise([exchange(0, START, NPC_TALK), exchange(30, CONTINUE, PLAYER_TALK)])
        assert report["seconds"] == 30

    def test_an_empty_recording_summarises_to_nothing(self):
        report = summarise([])
        assert report["total"] == 0
        assert report["seconds"] == 0

    def test_it_counts_errors_because_those_are_the_point(self):
        report = summarise([exchange(0, START, "error"), exchange(1, CONTINUE, NPC_TALK)])
        assert report["errors"] == 1


class TestTrimming:

    def test_a_long_run_of_identical_polls_collapses(self):
        polls = [exchange(i, CONTINUE, PLAYER_TALK) for i in range(50)]
        kept = trim(polls)
        assert len(kept) < len(polls)
        assert len(kept) == 2                    # first and last of the run

    def test_the_first_and_last_of_a_run_are_the_ones_kept(self):
        polls = [exchange(i, CONTINUE, PLAYER_TALK) for i in range(10)]
        kept = trim(polls)
        assert [e.seq for e in kept] == [0, 9]

    def test_a_short_run_is_left_alone(self):
        polls = [exchange(i, CONTINUE, PLAYER_TALK) for i in range(2)]
        assert len(trim(polls)) == 2

    def test_transitions_are_never_collapsed(self):
        # The reply type changing IS the event worth keeping.
        events = ([exchange(i, CONTINUE, PLAYER_TALK) for i in range(5)]
                  + [exchange(5, PLAYER, NPC_TALK)]
                  + [exchange(i, CONTINUE, NPC_TALK) for i in range(6, 11)])
        kept = trim(events)
        assert exchange(5, PLAYER, NPC_TALK).seq in [e.seq for e in kept]
        types = [e.response.get(comm_consts.KEY_REPLYTYPE) for e in kept]
        assert PLAYER_TALK in types and NPC_TALK in types

    def test_nothing_but_polls_still_leaves_something(self):
        assert trim([exchange(i, CONTINUE, PLAYER_TALK) for i in range(100)])

    def test_an_error_is_never_trimmed_away(self):
        events = ([exchange(i, CONTINUE, PLAYER_TALK) for i in range(20)]
                  + [exchange(20, CONTINUE, "error")]
                  + [exchange(i, CONTINUE, PLAYER_TALK) for i in range(21, 40)])
        kept = trim(events)
        assert any(e.response.get(comm_consts.KEY_REPLYTYPE) == "error" for e in kept)

    def test_requests_that_are_not_polls_are_all_kept(self):
        events = [exchange(0, START, NPC_TALK), exchange(1, PLAYER, NPC_TALK),
                  exchange(2, PLAYER, NPC_TALK)]
        assert len(trim(events)) == 3

    def test_order_is_preserved(self):
        events = ([exchange(i, CONTINUE, PLAYER_TALK) for i in range(5)]
                  + [exchange(5, PLAYER, NPC_TALK)]
                  + [exchange(i, CONTINUE, NPC_TALK) for i in range(6, 11)])
        kept = trim(events)
        assert [e.seq for e in kept] == sorted(e.seq for e in kept)

    def test_trimming_twice_changes_nothing_further(self):
        events = [exchange(i, CONTINUE, PLAYER_TALK) for i in range(30)]
        once = trim(events)
        assert [e.seq for e in trim(once)] == [e.seq for e in once]

    def test_an_empty_recording_trims_to_empty(self):
        assert trim([]) == []


class TestTheCommandLine:

    def test_it_reports_on_a_recording(self, tmp_path, capsys):
        from src.wire_recorder import WireRecorder
        from src.wire_tools import main
        recorder = WireRecorder(tmp_path / "s.jsonl")
        for i in range(20):
            recorder.record({comm_consts.KEY_REQUESTTYPE: CONTINUE},
                            {comm_consts.KEY_REPLYTYPE: PLAYER_TALK})
        assert main([str(tmp_path / "s.jsonl")]) == 0
        assert "20" in capsys.readouterr().out

    def test_it_writes_a_trimmed_copy(self, tmp_path):
        from src.wire_recorder import WireRecorder, load_recording
        from src.wire_tools import main
        recorder = WireRecorder(tmp_path / "s.jsonl")
        for i in range(40):
            recorder.record({comm_consts.KEY_REQUESTTYPE: CONTINUE},
                            {comm_consts.KEY_REPLYTYPE: PLAYER_TALK})
        out = tmp_path / "trimmed.jsonl"
        assert main([str(tmp_path / "s.jsonl"), "--trim", "--out", str(out)]) == 0
        assert len(load_recording(out)) < 40

    def test_a_missing_file_is_reported_not_crashed(self, tmp_path, capsys):
        from src.wire_tools import main
        assert main([str(tmp_path / "nope.jsonl")]) != 0
