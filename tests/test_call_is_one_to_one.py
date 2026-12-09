"""A radio call is between the player and the caller: nobody standing near is in it.

Seen in game: a background chat was refused ("cannot take part"), yet the two people standing near its pair were
still added to the conversation list - with no conversation running. An incoming call was answered seconds later
and started on top of that list: two strangers answered the player on the call. The list is emptied when a call
starts, and nobody is added to a conversation that is not running. The game's scripts are not run here: what they
say is read.
"""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


class TestACallStartsWithNobodyElse:

    def test_the_list_is_emptied_before_the_call_is_started(self):
        f = _body("StartRadioCall")
        assert "Participants.Revert()" in f
        assert f.index("Participants.Revert()") < f.index("StartConversation(callParticipants)")

    def test_nobody_is_added_to_a_conversation_that_is_not_running(self):
        f = _body("AddActorsToConversation")
        assert re.search(r"if\s+_isRadioCall\s*\|\|\s*!IsRunning\(\)", f), f
        assert f.index("!IsRunning()") < f.index("AddActors(actorsToAdd)")
