"""The VR interact rollover ("[LAND]") is hidden while the player is aboard.

Otherwise the green [LAND] label sat in view for the whole
flight. It is the engine's interact rollover for the aircraft being ridden,
not an FPV message, so no plugin can blank it - but the VR HUD control mod
owns the rollover and exposes it as the MCM bool
"bShowInteractRollover:Scaleform" (mod name "VRHUDControl"). The seat note
already knows when the player boards and leaves a vertibird, so it turns the
rollover off on boarding and back on when standing up. Best effort: if the
HUD mod is absent the MCM call is a no-op.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def _fn(name):
    m = re.search(rf"Function {name}\(.*?EndFunction", CONV, re.S)
    assert m, f"{name} missing"
    return m.group(0)


class TestTheRolloverFollowsTheSeat:

    def test_boarding_a_vertibird_hides_the_rollover(self):
        fn = _fn("NotePlayerSeat")
        assert "SetInteractRollover(false)" in fn
        helper = _fn("SetInteractRollover")
        assert 'MCM.SetModSettingBool("VRHUDControl", "bShowInteractRollover:Scaleform"' in helper

    def test_standing_up_always_restores_it(self):
        # on !seated, right where the seat flag is cleared - only the
        # mid-air jump (still aboard) returns before it
        fn = _fn("NotePlayerSeat")
        body = fn[fn.index("if !seated"):]
        body = body[:body.index("bool isBird")]
        assert "SetInteractRollover(true)" in body

    def test_it_is_a_separate_helper_that_can_fail_quietly(self):
        # one place to disable it if the HUD mod ever changes its setting id
        assert "Function SetInteractRollover(" in CONV
