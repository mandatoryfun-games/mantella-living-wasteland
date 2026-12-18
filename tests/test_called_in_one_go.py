"""Everyone called in one line is brought in at one go (scripts v196).

The game adds one person a round trip: the words go back to it with who to bring in, it adds them and sends the
words again, and only then is the next one asked for. About 1.3 s each - "Hey guys" to four people waited five
seconds before anyone answered. The server now hands the game everyone the line calls at once; scripts that know
the list add them all and say so, and the line is answered once. Scripts that do not take the first, as before, and
the rest are asked for one round trip at a time.
"""
import copy

import pytest

from src.http.communication_constants import communication_constants as cc
from src.live_link import KEY_OPEN_MIC_JOIN, KEY_OPEN_MIC_JOINED_ALL, KEY_OPEN_MIC_JOINS
from tests.test_mic_turns import _player_input
from tests.test_open_mic_join import LYDIA, LYDIA_REF, _names, called  # noqa: F401  (fixture)
from tests.test_two_called_at_once import QueueLink

FARKAS, FARKAS_REF = "000A2C8D", 0x000A2C8D
TEXT = "Lydia, Farkas, over here"


def farkas_of(lydia):
    farkas = copy.deepcopy(lydia)
    farkas[cc.KEY_ACTOR_NAME], farkas[cc.KEY_ACTOR_REFID], farkas[cc.KEY_ACTOR_BASEID] = "Farkas", FARKAS_REF, 0x000A2C8B
    return farkas


def back(reply, start, people, all_joined):
    words = _player_input(reply[cc.KEY_TRANSCRIBE])
    words[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(p) for p in people]
    words[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
    if all_joined:
        words[KEY_OPEN_MIC_JOINED_ALL] = True
    return words


@pytest.fixture
def two_called(called, monkeypatch):
    import src.live_link as live_module
    gm, stt, _, asked, start, lydia = called
    monkeypatch.setattr(live_module, "live_link", QueueLink(TEXT, [LYDIA, FARKAS]))
    stt.say(TEXT)
    first = gm.player_input(_player_input())
    return gm, asked, start, lydia, first


class TestTheGameIsHandedEveryoneAtOnce:

    def test_the_words_go_back_with_all_of_them(self, two_called):
        gm, asked, start, lydia, first = two_called
        assert first[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS
        assert first[KEY_OPEN_MIC_JOINS] == [LYDIA_REF, FARKAS_REF]
        assert first[KEY_OPEN_MIC_JOIN] == LYDIA_REF                 # scripts that know only one still get one

    def test_scripts_that_added_them_all_have_the_line_answered_once(self, two_called):
        gm, asked, start, lydia, first = two_called
        before = len(asked)
        reply = gm.player_input(back(first, start, [lydia, farkas_of(lydia)], all_joined=True))
        assert reply.get(cc.KEY_REPLYTYPE) != cc.KEY_REQUESTTYPE_TTS, "a second round trip for one already added"
        assert _names(gm) == ["Farkas", "Guard", "Lydia"]
        assert len(asked) == before + 1
        events = asked[-1].split("<events>", 1)[1]
        assert events.count("who answers") == 1 and "Lydia" in events and "Farkas" in events and "as well" in events

    def test_one_the_game_would_not_bring_in_is_not_asked_for_again(self, two_called):
        gm, asked, start, lydia, first = two_called
        reply = gm.player_input(back(first, start, [lydia], all_joined=True))
        assert reply.get(cc.KEY_REPLYTYPE) != cc.KEY_REQUESTTYPE_TTS
        assert _names(gm) == ["Guard", "Lydia"]


class TestScriptsThatTakeOneAtATime:

    def test_the_rest_are_asked_for_on_the_next_round_trip(self, two_called):
        gm, asked, start, lydia, first = two_called
        before = len(asked)
        second = gm.player_input(back(first, start, [lydia], all_joined=False))
        assert second[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS and second[KEY_OPEN_MIC_JOIN] == FARKAS_REF
        assert len(asked) == before, "answered before everyone called was in"
        gm.player_input(back(second, start, [lydia, farkas_of(lydia)], all_joined=False))
        assert _names(gm) == ["Farkas", "Guard", "Lydia"]
        assert len(asked) == before + 1


class TestTheGameSide:
    """The game's scripts are not run here: what they say is read."""

    import pathlib as _p
    PSC = (_p.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
    CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())

    def _body(self, name):
        import re
        m = re.search(r"(?im)^\s*(?:bool\s+)?function\s+" + name + r"\b.*?^\s*endfunction", self.CODE, re.S)
        assert m, name
        return m.group(0)

    def test_the_reply_with_everyone_is_read(self):
        assert 'F4SE_HTTP.getIntArray(handle, "' + KEY_OPEN_MIC_JOINS + '")' in self.CODE
        assert "OpenMicJoinAll(transcribe, callsInAll)" in self.CODE

    def test_they_are_added_together_and_the_words_go_back_once(self):
        f = self._body("OpenMicJoinAll")
        assert f.count("AddActorsToConversation(") == 1 and "AddActorsToConversation(toAdd)" in f
        assert f.count("sendTranscriptWithNewcomers(") == 1 and "sendTranscriptWithNewcomers(transcribe, toAdd, true)" in f
        assert "CanBeCalledIn(who)" in f and "OpenMicEffectFor(toAdd[k])" in f

    def test_the_server_is_told_they_were_all_tried(self):
        f = self._body("sendTranscriptWithNewcomers")
        assert 'F4SE_HTTP.setBool(handle, "' + KEY_OPEN_MIC_JOINED_ALL + '", true)' in f
        assert "LightPerson(newcomers[j])" in f

    def test_one_at_a_time_is_kept_for_a_reply_with_only_one(self):
        assert "OpenMicJoin(transcribe, Game.GetForm(callsIn) as Actor)" in self.CODE
        one = self._body("sendTranscriptWithNewcomer")
        assert "sendTranscriptWithNewcomers(transcribe, one, false)" in one
