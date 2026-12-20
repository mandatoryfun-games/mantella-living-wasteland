"""A worldspace jump mid-flight must not unseat the player or drop a follower.

FPV does not fly the aircraft across a worldspace border, it teleports -
player to a jump platform, bird to the new worldspace, player snapped back
into the seat. Without these rules: "The player stood up from a(n) Personal
Vertibird" mid-flight, the aboard flag false for the rest of the flight
(the re-seat fires no sit event), and a follower "has left the
conversation" - during the window the follower is still in the other
worldspace, far from both player and aircraft, so the distance cull takes
them for a bystander. The model then carries their voice into the only
speaker left.

Rules:
- an OnGetUp from the vertibird while the aircraft's engine flying state
  says airborne is the jump, not a disembark - the seat flag stays;
- while the player is aboard, a teammate is never distance-culled.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def _fn(name):
    m = re.search(rf"Function {name}\(.*?\nEndFunction", CONV, re.S)
    assert m, f"{name} missing"
    return m.group(0)


class TestTheJumpDoesNotUnseatThePlayer:

    def test_stand_up_is_ignored_while_the_bird_is_airborne(self):
        fn = _fn("NotePlayerSeat")
        # the not-seated branch asks the aircraft before handing the exit to FPV
        head = fn[:fn.index("bool isBird = false")]
        assert head.index("GetFlyingState()") < head.index("TellFPVPlayerExited(birdActor)")

    def test_it_uses_the_engine_query_not_fpv(self):
        fn = _fn("NotePlayerSeat")
        assert "CallFunction" not in fn
        assert "as Actor" in fn

    def test_a_real_disembark_still_clears(self):
        fn = _fn("NotePlayerSeat")
        head = fn[:fn.index("bool isBird = false")]
        # both outcomes exist in the branch: keep (return early) and clear
        assert head.count("return") >= 2


class TestFollowersRideAlong:

    def test_a_teammate_is_kept_while_the_player_is_aboard(self):
        fn = _fn("RemoveDistantParticipants")
        assert "IsPlayerTeammate()" in fn
        assert "_playerSeatedInBird" in fn or "IsPlayerAboardVertibird()" in fn

    def test_the_exemption_no_longer_waits_for_the_seat_flag(self):
        # It was gated on _playerSeatedInBird, the raw seat flag, which
        # flickers false mid-flight, so a follower could be culled at about
        # 100 m during a flight. A follower is with the
        # player by definition, seated or not.
        fn = _fn("RemoveDistantParticipants")
        i = fn.index("IsPlayerTeammate()")
        line = fn[fn.rfind("\n", 0, i):fn.find("\n", i)]
        assert "_playerSeatedInBird" not in line
        assert line.strip().startswith("elseif tmpActor.IsPlayerTeammate()")

    def test_bystanders_on_the_ground_are_still_culled(self):
        fn = _fn("RemoveDistantParticipants")
        assert "candidates[found] = tmpActor" in fn
        assert "RemoveActors(toRemove)" in fn
