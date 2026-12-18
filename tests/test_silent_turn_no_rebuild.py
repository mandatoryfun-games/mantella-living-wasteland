"""After a silent turn the next speaker's line is asked for with the events alone (scripts v183).

Measured in game: Piper asked the doctor a question, the player stayed quiet, and the doctor's answer came 8.5 s
after Piper's line. The server had it ready 3 s before the game asked: after the silent turn the game rebuilt every
actor and the whole context (4 s, no line playing to hide it behind), although it had sent the same full build
about a second before. With nothing playing, a full request sent moments ago and nobody joined or left, the request
now carries the events alone; the server keeps what it last had in full. The game's scripts are not run here: what
they say is read.
"""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


def _quiet_turn_condition() -> tuple[str, str]:
    f = _body("RequestContinueConversation")
    m = re.search(r"bool\s+eventsOnly\s*=\s*firstTurn\s*\|\|\s*midReply\s*\|\|\s*(\w+)", f)
    assert m, "the events alone after a quiet turn is not one of the cases"
    var = m.group(1)
    a = re.search(r"bool\s+" + var + r"\s*=\s*(.+)", f)
    assert a, var
    return f, a.group(1)


class TestAQuietTurnIsNotRebuilt:

    def test_it_is_one_of_the_events_alone_cases(self):
        _quiet_turn_condition()

    def test_only_when_no_line_is_playing(self):
        _, cond = _quiet_turn_condition()
        assert "_lineEndsAt" in cond or "linePlaying" in cond.replace(" ", "") or "Playing" in cond

    def test_only_when_the_last_full_request_is_fresh(self):
        _, cond = _quiet_turn_condition()
        assert re.search(r"sinceFull\s*<", cond), cond
        assert re.search(r"sinceFull\s*>=\s*0", cond), cond

    def test_never_after_someone_joined_or_left(self):
        _, cond = _quiet_turn_condition()
        assert "_castGenAtFull == _castGen" in cond, cond

    def test_a_reply_line_still_hides_a_full_build(self):
        # with a line playing the full build stays: it is hidden behind the audio and the next reply is made from it
        f, cond = _quiet_turn_condition()
        assert "AddCurrentActorsAndContext(handle)" in f
