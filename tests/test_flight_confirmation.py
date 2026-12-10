"""A destination is read back and confirmed before the aircraft moves.

STT garbles place names, so "take us to X" no longer launches anything.
The request is held, the pilot is handed an event to read the place back
("setting the location for X - we'll take off when you're ready, say
when"), and only a short "ready" / "go" / "take off" / "yes" sets the
course. "No" / "cancel" drops it; unanswered, it expires after 90 s.

Candidates are the owned settlements plus every named map marker in the
masters. A marker flies as plugin:localid:name so Papyrus can resolve the
reference and check it is discovered.
"""
import inspect
import pathlib
import re

from src.flight_command import (resolve_destination, is_ready, is_cancel, PendingFlight,
                                Destination, MARKER_ACTION_PREFIX, ACTION_PREFIX,
                                request_event, confirmed_event, cancelled_event,
                                CONFIRM_TIMEOUT_SECONDS)

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
SETTLEMENTS = ["Sanctuary Hills", "Sunshine Tidings Co-op", "Nakano Residence"]


class TestResolvingAPlace:

    def test_a_settlement(self):
        d = resolve_destination("take us to sunshine tidings", SETTLEMENTS)
        assert d and d.kind == "settlement" and d.name == "Sunshine Tidings Co-op"
        assert d.action == ACTION_PREFIX + "Sunshine Tidings Co-op"

    def test_a_map_marker(self):
        d = resolve_destination("Kessler, take us to Diamond City", SETTLEMENTS)
        assert d and d.kind == "marker" and d.name == "Diamond City"
        assert d.plugin == "Fallout4.esm" and d.local_id > 0
        assert d.action.startswith(MARKER_ACTION_PREFIX + "Fallout4.esm:")
        assert d.action.endswith(":Diamond City")

    def test_a_dlc_marker(self):
        d = resolve_destination("fly us to the fizztop grille", SETTLEMENTS)
        assert d and d.plugin == "DLCNukaWorld.esm"

    def test_a_settlement_wins_over_a_marker_of_the_same_name(self):
        d = resolve_destination("take us to sanctuary hills", SETTLEMENTS)
        assert d.kind == "settlement"

    def test_stt_wobble_on_a_marker(self):
        d = resolve_destination("head for good neighbour", SETTLEMENTS)
        assert d and d.name == "Goodneighbor"

    def test_no_trigger_no_place(self):
        assert resolve_destination("Diamond City is a dump", SETTLEMENTS) is None

    def test_an_unknown_place_is_none(self):
        assert resolve_destination("take us to the moon base", SETTLEMENTS) is None


class TestReadyAndCancel:

    def test_short_confirmations(self):
        for t in ("ready", "Ready.", "yes", "go", "take off", "let's go", "we're ready, take us up",
                  "Kessler, go ahead", "affirmative", "roger that", "ok go"):
            assert is_ready(t), t

    def test_cancellations(self):
        for t in ("no", "negative", "cancel that", "scratch that", "hold on", "never mind"):
            assert is_cancel(t), t

    def test_a_long_sentence_is_neither(self):
        long = "yes I think the settlers at sunshine are going to need more water pumps this week"
        assert not is_ready(long) and not is_cancel(long)

    def test_a_no_inside_a_sentence_is_not_a_cancel(self):
        assert not is_cancel("no way we're leaving without the ammo, but take off when ready")


class TestPending:

    def test_expiry(self):
        p = PendingFlight(Destination("Diamond City", "marker", "Fallout4.esm", 1), asked_at=1000.0)
        assert not p.expired(now=1000.0 + CONFIRM_TIMEOUT_SECONDS - 1)
        assert p.expired(now=1000.0 + CONFIRM_TIMEOUT_SECONDS + 1)

    def test_the_events_say_what_the_pilot_needs(self):
        d = Destination("Diamond City", "marker", "Fallout4.esm", 1)
        assert "setting the location for Diamond City" in request_event(d)
        assert "Do not take off yet" in request_event(d)
        assert "Course set for Diamond City" in confirmed_event(d)
        assert "cancelled" in cancelled_event(d)


class TestGameManagerWiring:

    # "a request is held, not flown" is driven through the real player-input path in
    # tests/test_flight_from_the_players_line.py (TestARequestIsHeldThenFlownOnTheWord); the source-text
    # check that stood here broke whenever a line was added to the branch.

    def test_ready_queues_the_action_and_cancel_drops_it(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        # the word may come with something else in the line (gives_the_word), and the held flight is flown in
        # one place for both ways of giving it (fly_the_held)
        assert "gives_the_word(text)" in src
        assert "is_cancel(text)" in src
        assert "elif self.__pending_flight and gives_the_word(text):" in src
        i = src.index("def fly_the_held()")
        assert "queue_action(self.__pending_flight.destination.action)" in src[i:i + 2400]
        assert "confirmed_event(" in src[i:i + 2400]

    def test_context_can_take_an_event_from_outside(self):
        from src.conversation.context import Context
        assert callable(getattr(Context, "add_ingame_event", None))


class TestTheGameSide:

    def _fn(self, name):
        m = re.search(rf"Function {name}\(.*?\nEndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_the_marker_action_is_handled(self):
        assert 'StringContains(actionIdentifier, "mantella_fpv_fly_marker_")' in CONV
        assert "FlyVertibirdToMarker(" in CONV

    def test_a_marker_must_be_discovered(self):
        fn = self._fn("FlyVertibirdToMarker")
        assert "IsMapMarkerVisible()" in fn
        assert "GetFormFromFile(" in fn
        assert "AddIngameEvent(" in fn            # "not on the map yet"

    def test_both_paths_share_the_flight_and_report_no_landing_site(self):
        fn = self._fn("FlyVertibirdToRef")
        assert '"FPV_DoCommand"' in fn
        assert "0x830" in fn                       # FPVRecallTo - did FPV accept it?
        assert "AddIngameEvent(" in fn
        assert "FlyVertibirdToRef(" in self._fn("FlyVertibirdTo")
        assert "FlyVertibirdToRef(" in self._fn("FlyVertibirdToMarker")


class TestTheChartIsBuiltOnDemand:

    def _fn(self, name):
        m = re.search(rf"Function {name}\(.*?\nEndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_no_timer(self):
        fn = self._fn("GetPilotChart")
        assert "GetCurrentRealTime" not in fn
        assert "_pilotChart == \"\"" in fn or '_pilotChart == ""' in fn

    def test_cleared_after_a_landing_and_at_conversation_end(self):
        assert "_pilotChart = \"\"" in CONV
        end = re.search(r"Function EndConversation\(\).*?\nEndFunction", CONV, re.S).group(0)
        assert "_pilotChart = \"\"" in end
        fn = self._fn("GetPilotChart")
        assert "_lastChartFlyState" in fn


class TestSeveralAircraft:
    """FPV supports more than one vertibird and pilot. On the ground, talking
    to a pilot, the script acts on HIS aircraft; seated, on the one the
    player is in."""

    def _fn(self, name):
        m = re.search(rf"Function {name}\(.*?\nEndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_the_pilots_aircraft_comes_first_on_the_ground(self):
        # (v68) GetPersonalVertibird keeps the answer a second; the lookup
        # itself is FindPersonalVertibird
        assert "FindPersonalVertibird()" in self._fn("GetPersonalVertibird")
        fn = self._fn("FindPersonalVertibird")
        head = fn[:fn.index("0x84F")]
        # (v199) the aircraft carrying the player first, asked of the aircraft; else the pilot's own
        assert "BirdOfPilotInConversation()" in head and "IsBeingRiddenBy(playerRef)" in head
        tail = fn[fn.index("0x82D"):]
        assert tail.index("IsBeingRiddenBy(playerRef)") < tail.index("return pilotBird")

    def test_the_pilot_lookup_is_by_crew_link_not_by_name(self):
        fn = self._fn("BirdOfPilotInConversation")
        # through BirdPilotedBy (v78): the mod links crew with the game's own
        # LinkVehicle keyword, not with the 0x9E1 one looked up until v77
        assert "BirdPilotedBy(tmpActor)" in fn and "0x9E1" not in fn and "Kessler" not in fn



class TestWhatSpeechRecognitionHandsBack:
    """A garbled transcription ("Flies to Grey Garden" for "fly us to Graygarden")
    was not a request, so "ready" had nothing to act on and the pilot announced a
    take-off with no course. Plain talk counts too."""

    PLACES = ["Sanctuary Hills", "Graygarden", "Oberland Station", "The Castle"]

    def test_garbled_and_plain_phrasings_are_requests(self):
        for text in ("Flies to Grey Garden", "flies us to Graygarden", "we're flying to Graygarden",
                     "We're going to Oberland, dude.", "heading for Oberland Station", "heading to Graygarden",
                     "Kessler were headed to the castle.", "we're headed for Graygarden"):
            d = resolve_destination(text, self.PLACES)
            assert d is not None, text
            assert d.name in ("Graygarden", "Oberland Station", "The Castle"), text

    def test_going_to_without_a_place_is_nothing(self):
        assert resolve_destination("I'm going to shoot it", self.PLACES) is None
        assert resolve_destination("we're going to need more ammo", self.PLACES) is None



class TestReadyAfterANamedPlace:
    """"<pilot>, we're headed to <place>" carries no trigger phrase; a
    following "let's go", "yes", "ready" or "take off" must not get "where
    to?" while that place sits in the place memory."""

    def test_a_recent_place_backs_a_bare_ready(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager)
        i = src.index("elif pilot_here and self.__vb_settlements and is_ready(text):")   # pilot gate
        block = src[i:i + 3000]     # room for the companion-suggestion branch ahead of the remembered place
        assert "remembered = self.__place_memory.last" in block
        assert "PendingFlight(remembered, time.time())" in block
        assert "request_event(remembered" in block
        # Held for read-back, never flown on the bare word.
        assert "queue_action" not in block.split("elif not self._aircraft_in_flight")[0]

    def test_the_place_memory_keeps_the_castle_from_that_line(self):
        from src.flight_command import PlaceMemory
        m = PlaceMemory(now=lambda: 1000.0)
        d = m.note("Kessler were headed to the castle.", ["Sanctuary Hills", "The Castle", "Graygarden"])
        assert d is not None and d.name == "The Castle"
        assert m.last is not None and m.last.name == "The Castle"


class TestWhatIsNotARequest:
    """Lines from a session where the aircraft was sent to the place the player was standing in."""

    def test_going_to_stay_here_is_not_a_flight(self):
        assert resolve_destination("Hey, Pilot Oakes, me and Heather are going to stay here at Sanctuary Hills "
                                   "for a little while.", SETTLEMENTS) is None

    def test_going_to_wait_or_sleep_is_not_a_flight(self):
        assert resolve_destination("we're going to wait at sunshine tidings", SETTLEMENTS) is None
        assert resolve_destination("heading to bed", SETTLEMENTS) is None

    def test_the_place_the_player_is_in_is_never_the_destination(self):
        assert resolve_destination("take us to Sanctuary Hills", SETTLEMENTS, here="Sanctuary Hills") is None
        d = resolve_destination("take us to Sanctuary Hills", SETTLEMENTS, here="Nakano Residence")
        assert d is not None and d.name == "Sanctuary Hills"

    def test_fly_the_vertibird_to_is_a_flight(self):
        d = resolve_destination("Pilot Oakes, you fly the Vertibird to Nakano Residence", SETTLEMENTS)
        assert d is not None and d.name == "Nakano Residence"
        d = resolve_destination("fly the bird to sunshine tidings", SETTLEMENTS)
        assert d is not None and d.name == "Sunshine Tidings Co-op"
