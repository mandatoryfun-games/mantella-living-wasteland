"""The whisper ends when the player stands up, also for a line the player says over an NPC's.

A crouched player was answered in a whisper; they stood up, the companions carried on, and the player spoke over
the last line of it. That line was taken inside the game's request for the next NPC line, which carried no crouch
state, so the reply went out on the "sneaking" of a request half a minute old - and the server then held the
whisper another 8 s on top of the game's own hold. The request for the next line now carries the crouch as the
line ends, and the game's answer is the whole decision.
"""
import pytest

from src.http.communication_constants import communication_constants as cc
from tests.test_conversation_flows import StubTTS
from tests.test_mic_turns import mic  # noqa: F401  (fixture)

CROUCHED = "The player is sneaking"
STANDING = ""


@pytest.fixture
def voiced(monkeypatch):
    """Every line voiced, with whether it was hushed."""
    lines: list[tuple[str, bool]] = []
    real = StubTTS.tts_synthesize

    def record(self, voiceline, final_voiceline_file, synth_options):
        lines.append((voiceline, bool(synth_options.hush)))
        return real(self, voiceline, final_voiceline_file, synth_options)

    monkeypatch.setattr(StubTTS, "tts_synthesize", record)
    return lines


def _player_line(state: str):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_PLAYERINPUT, cc.KEY_REQUESTTYPE_PLAYERINPUT: "",
            cc.KEY_CONTEXT: {}, cc.KEY_PLAYER_STATE_LINE: state}


def _next_line(cont: dict, state: str) -> dict:
    return {**cont, cc.KEY_PLAYER_STATE_LINE: state}


def _hushed(voiced, words: str) -> bool:
    found = [h for text, h in voiced if words in text]
    assert found, (words, voiced)
    return found[-1]


def _a_whispered_reply(mic, voiced):
    gm, stt, model, cont = mic
    model.line = "Quiet. Over there."
    stt.say("Keep your voice down.")
    gm.player_input(_player_line(CROUCHED))
    reply = gm.continue_conversation(_next_line(cont, CROUCHED))
    assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_NPCTALK, reply
    assert _hushed(voiced, "Over there"), voiced
    return gm, stt, model, cont


def _talk_over_the_line(gm, stt, model, cont, state: str):
    model.line = "It's a masterpiece of chaos, really."
    stt.say("Seems that everything's in order here.")
    for _ in range(50):                                   # the game's request as the line ends takes the words
        gm.continue_conversation(_next_line(cont, state))
        if any("in order here" in h for h in model.heard):
            break
    assert any("in order here" in h for h in model.heard), model.heard
    for _ in range(50):
        if gm.continue_conversation(_next_line(cont, state))[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
            break


def test_standing_up_and_talking_over_the_line_is_answered_aloud(mic, voiced):
    gm, stt, model, cont = _a_whispered_reply(mic, voiced)
    _talk_over_the_line(gm, stt, model, cont, STANDING)
    assert not _hushed(voiced, "masterpiece of chaos"), voiced


def test_still_crouched_and_talking_over_the_line_is_still_a_whisper(mic, voiced):
    gm, stt, model, cont = _a_whispered_reply(mic, voiced)
    _talk_over_the_line(gm, stt, model, cont, CROUCHED)
    assert _hushed(voiced, "masterpiece of chaos"), voiced
