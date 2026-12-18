"""Aboard the vertibird, in VR, is known from the SEAT EVENTS.

The v28 check
`GetSitState() != 0 and GetFurnitureReference() is a vertibird` traced
"aboard? sitting but no furniture ref" all flight long - in Fallout 4 VR the
player's furniture reference is None while seated in FPV's aircraft - so the
aboard flag was false for the whole flight, the airborne event gate never
closed, and the pilot's ground-gun combat ("My Pilot has entered combat
with Raider Psycho") reached the model: "Incoming! Hostiles!" at 300 m.

Yet the sit/stand events DO carry the furniture: the same log has "The
player stood up from a(n) Personal Vertibird." So the Listener notes, on
OnSit / OnGetUp, whether the player is seated in a vertibird, and the aboard
check falls back to that note when the furniture reference is missing.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
LISTENER = (ROOT / "papyrus" / "MantellaListenerScript.psc").read_text(encoding="utf-8")
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def _event(src, name):
    m = re.search(rf"Event {name}\(.*?EndEvent", src, re.S | re.I)
    assert m, f"{name} handler missing"
    return m.group(0)


def _function(src, name):
    m = re.search(rf"Function {name}\(.*?EndFunction", src, re.S)
    assert m, f"{name} missing"
    return m.group(0)


class TestTheListenerNotesTheSeat:

    def test_sit_and_get_up_both_tell_the_conversation(self):
        for ev in ("OnSit", "OnGetUp"):
            handler = _event(LISTENER, ev)
            assert "conversation.NotePlayerSeat(akFurniture" in handler

    def test_the_note_is_taken_before_the_optional_event_tracking(self):
        # the tracking toggles gate the chat EVENT, never the aboard signal
        for ev in ("OnSit", "OnGetUp"):
            handler = _event(LISTENER, ev)
            assert handler.index("NotePlayerSeat(") < handler.index("playerTracking")


class TestBoardingIsSeenThroughTheAircraftsActivation:
    """FPV boards the player with SnapIntoInteraction - no OnSit ever fires
    (a whole flight of 'seat event says bird=false' polls, and not one
    'seat event: seated=true'). FPV's own boarding runs from the aircraft's
    OnActivate, so the conversation watches the bird for the player's
    activation and takes that as the seat."""

    def test_the_bird_is_watched_from_every_context_poll(self):
        fn = _function(CONV, "BuildCustomContextValues")
        assert "EnsureBirdWatch()" in fn
        watch = _function(CONV, "EnsureBirdWatch")
        assert 'RegisterForRemoteEvent(bird, "OnActivate")' in watch
        assert "GetPersonalVertibird()" in watch

    def test_the_players_activation_of_the_bird_notes_the_seat(self):
        m = re.search(r"Event ObjectReference\.OnActivate\(.*?EndEvent", CONV, re.S)
        assert m, "OnActivate remote handler missing"
        assert "akActionRef == playerRef" in m.group(0)
        # (v148) noted once the aircraft really carries the player, not on any press
        assert 'CallFunctionNoWait("NoteSeatAfterPress"' in m.group(0)
        later = _function(CONV, "NoteSeatAfterPress")
        assert "IsBeingRiddenBy(playerRef)" in later and "NotePlayerSeat(bird, true)" in later

    def test_a_changed_bird_is_rewatched_not_double_registered(self):
        watch = _function(CONV, "EnsureBirdWatch")
        assert "bird != _watchedBird" in watch
        assert "UnregisterForRemoteEvent(_watchedBird" in watch


class TestTheConversationRemembersIt:

    def test_the_note_recognises_a_vertibird_three_ways(self):
        fn = _function(CONV, "NotePlayerSeat")
        assert "0x9A1" in fn                      # isFPVertibird keyword
        assert "0x000D77E3" in fn                 # VertibirdRace
        assert "Vertibird" in fn                  # display name, belt and braces

    def test_standing_up_hands_over_only_after_the_jump_check(self):
        fn = _function(CONV, "NotePlayerSeat")
        body = fn[fn.index("if !seated"):]
        body = body[:body.index("bool isBird")]
        # A stand-up while the aircraft is airborne is FPV's worldspace jump,
        # not a disembark - so the hand-off to FPV's exit sits after that check.
        assert body.index("GetFlyingState()") < body.index("TellFPVPlayerExited(birdActor)")

    def test_the_aboard_check_asks_the_aircraft_for_the_player(self):
        # (v199) no note of the seat is kept: one kept in the script was wiped at every conversation start
        fn = _function(CONV, "IsActorAboardVertibird")
        gap = fn[fn.index("if !furn"):]
        gap = gap[:gap.index("endif")]
        assert "PlayerRidesAircraft()" in gap
        assert "who == playerRef" in gap

    def test_standing_is_standing(self):
        # a sit state of 0 still wins
        fn = _function(CONV, "IsActorAboardVertibird")
        assert fn.index("GetSitState() == 0") < fn.index("PlayerRidesAircraft()")
