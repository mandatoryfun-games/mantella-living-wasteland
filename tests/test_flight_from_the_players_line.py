"""What the pilot does with the player's own words: held for a read-back, flown, called off or left alone.

Through the real player-input path of a running conversation (GameStateManager, Conversation, ChatManager),
with a scripted model: the flight branch acts on the player's words before any reply is generated, so
nothing asserted here depends on what the model says. Outcomes are what the game would receive - the
actions queued for the aircraft and the events the pilot is told.

Scenarios marked xfail are known faults (FO4VR_TODO.md, 2026-10-26 code review and BDD pass); each turns
into a plain pass once its fault is fixed, and strict=True makes that impossible to miss.
"""
import pytest

from src.game_manager import GameStateManager
from src.output_manager import ChatManager
from src.http import models
from src.http.communication_constants import communication_constants as cc
from tests.test_conversation_flows import StubTTS, _dump, _make_player_input
from tests.test_game_manager import setup_conversation

SETTLEMENTS = ["Sanctuary Hills", "Spectacle Island", "Diamond City", "The Castle", "Greentop Nursery", "Finch Farm"]


class ScriptedReplies:
    """Stands in for the model's stream and its one-shot calls: every reply is the same short line."""

    def __init__(self, line: str = "Copy that."):
        self.line = line
        self.calls = 0

    async def streaming_call(self, *args, **kwargs):
        self.calls += 1
        yield ("content", self.line)

    def request_call(self, *args, **kwargs):
        return self.line


@pytest.fixture
def scripted_game_manager(skyrim, default_config, english_language_info, llm_client, monkeypatch):
    """A GameStateManager whose model is scripted: no network, every reply 'Copy that.'"""
    default_config.advanced_actions_enabled = False
    scripted = ScriptedReplies()
    monkeypatch.setattr(llm_client, "streaming_call", scripted.streaming_call)
    monkeypatch.setattr(llm_client, "request_call", scripted.request_call)
    chat = ChatManager(default_config, StubTTS(default_config), llm_client)
    gm = GameStateManager(skyrim, chat, default_config, english_language_info, llm_client,
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    yield gm
    talk = getattr(gm, "_GameStateManager__talk", None)
    if talk is not None:
        try:
            talk._Conversation__stop_generation()
        except Exception:
            pass


class Cockpit:
    """A conversation with the pilot in it, the settlement chart loaded, and a record of what the pilot is
    told and what the aircraft is ordered."""

    def __init__(self, gm: GameStateManager, start_req: dict, cont_req: dict, monkeypatch):
        self.gm, self.cont = gm, cont_req
        setup_conversation(gm, start_req, cont_req)
        self.talk = gm._GameStateManager__talk
        pilot = next(c for c in self.talk.context.npcs_in_conversation.get_all_characters()
                     if not c.is_player_character)
        pilot.game_name = "My Pilot"          # FPV names every pilot so in game
        self.pilot = pilot
        self.events: list[str] = []
        real = self.talk.context.add_ingame_event
        self.talk.context.add_ingame_event = lambda text: (self.events.append(text), real(text))
        self.orders: list[str] = []
        import src.game_manager as gm_module
        real_queue = gm_module.queue_action
        monkeypatch.setattr(gm_module, "queue_action", lambda a: (self.orders.append(a), real_queue(a)))
        gm._GameStateManager__vb_settlements = list(SETTLEMENTS)

    def say(self, text: str) -> None:
        """The player's line, then the game polls until the floor is the player's again."""
        self.events.clear()
        self.gm.player_input(_make_player_input(text))
        # Not advance_to_player_turn: its schema check expects action dicts, the wire carries
        # identifier strings (sentence_to_json), and every flight order rides as one.
        for _ in range(200):
            response = self.gm.continue_conversation(self.cont)
            if response[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                return
        raise AssertionError("the floor never came back to the player")

    def set_value(self, key: str, value) -> None:
        ctx = self.talk.context
        values = ctx._Context__custom_context_values
        if values is None:
            ctx._Context__custom_context_values = values = {}
        values[key] = value

    @property
    def held(self):
        return self.gm._GameStateManager__pending_flight

    def flights(self) -> list[str]:
        return [o for o in self.orders if o.startswith("mantella_fpv")]


@pytest.fixture
def cockpit(scripted_game_manager, example_start_conversation_request, example_continue_conversation_request,
            monkeypatch) -> Cockpit:
    return Cockpit(scripted_game_manager, _dump(example_start_conversation_request),
                   _dump(example_continue_conversation_request), monkeypatch)


class TestARequestIsHeldThenFlownOnTheWord:

    def test_ready_on_the_ground_takes_off(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        assert cockpit.held is not None and cockpit.held.destination.name == "Sanctuary Hills"
        assert cockpit.flights() == []                       # read back first, never flown on the request
        cockpit.say("Ready")
        assert len(cockpit.flights()) == 1 and "Sanctuary Hills" in cockpit.flights()[0]
        assert any("takes off now" in e for e in cockpit.events), cockpit.events
        assert cockpit.held is None

    def test_ready_in_the_air_turns_towards_it(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Take us to Spectacle Island")
        cockpit.say("Go")
        assert len(cockpit.flights()) == 1 and "Spectacle Island" in cockpit.flights()[0]
        assert any("already in the air, slows to a hover, then turns towards it" in e for e in cockpit.events), cockpit.events

    def test_yes_and_the_place_again_confirms(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Yes, Sanctuary Hills.")
        assert len(cockpit.flights()) == 1, (cockpit.flights(), cockpit.events)
        assert cockpit.held is None

    def test_yes_and_another_place_is_a_new_request(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Yes, Spectacle Island.")
        assert cockpit.flights() == [] and cockpit.held.destination.name == "Spectacle Island"


class TestNotEveryShortLineIsTheWord:

    @pytest.mark.parametrize("question", ["Are you ready?", "When do we land?", "What now?", "Can we go now?"])
    def test_a_question_does_not_launch_the_held_flight(self, cockpit, question):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say(question)
        assert cockpit.flights() == [], (question, cockpit.flights())
        assert cockpit.held is not None

    def test_cancel_calls_it_off_and_a_later_yeah_asks_where_to(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Cancel that")
        assert cockpit.held is None and cockpit.flights() == []
        assert any("cancelled the flight to Sanctuary Hills" in e for e in cockpit.events), cockpit.events
        cockpit.say("Yeah")
        assert cockpit.flights() == []
        assert any("no destination has been set" in e for e in cockpit.events), cockpit.events

    @pytest.mark.parametrize("line", ["No, not Sanctuary!", "Not Sanctuary!", "No, not Sanctuary Hills."])
    def test_no_not_the_place_cancels(self, cockpit, line):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say(line)
        assert cockpit.held is None, (line, cockpit.held)
        assert any("cancelled the flight to Sanctuary Hills" in e for e in cockpit.events), cockpit.events
        assert not any("Flight request" in e for e in cockpit.events), cockpit.events     # not read back again
        assert cockpit.flights() == []

    def test_not_yet_keeps_the_request(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Not yet.")
        assert cockpit.held is not None and cockpit.held.destination.name == "Sanctuary Hills"
        assert cockpit.flights() == []

    def test_not_one_place_but_another_is_the_new_request(self, cockpit):
        cockpit.say("Take us to Diamond City")
        cockpit.say("Not Diamond City, Spectacle Island.")
        assert cockpit.held is not None and cockpit.held.destination.name == "Spectacle Island", cockpit.held
        assert cockpit.flights() == []

    def test_dont_fly_there_starts_nothing(self, cockpit):
        cockpit.say("Don't fly to Diamond City")
        assert cockpit.held is None, cockpit.held

    def test_an_answer_too_late_flies_nothing(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.held.asked_at -= 3600              # the read-back went unanswered for an hour
        cockpit.say("Yes")
        assert cockpit.flights() == [], cockpit.flights()

    def test_small_talk_naming_a_cave_is_not_a_flight(self, cockpit):
        cockpit.say("Is there a cave nearby?")
        cockpit.say("Yeah")
        cockpit.say("Yeah")
        assert cockpit.flights() == [], cockpit.flights()
        assert cockpit.held is None, cockpit.held


class TestTheTakeOffPoint:

    def test_fly_back_to_where_we_took_off_is_heard(self, cockpit):
        cockpit.gm._GameStateManager__last_ground_location = "Sanctuary Hills"
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Fly to Sanctuary Hills")
        assert cockpit.held is not None and cockpit.held.destination.name == "Sanctuary Hills", cockpit.held
        assert any("Flight request from the player: Sanctuary Hills" in e for e in cockpit.events), cockpit.events
        cockpit.say("Go")
        assert len(cockpit.flights()) == 1 and "Sanctuary Hills" in cockpit.flights()[0]

    def test_on_the_ground_where_we_stand_is_still_no_destination(self, cockpit):
        cockpit.gm._GameStateManager__last_ground_location = "Sanctuary Hills"
        cockpit.say("Fly to Sanctuary Hills")
        assert cockpit.held is None, cockpit.held


class TestLandingOrders:

    def test_land_goes_at_once_when_the_player_is_not_aboard(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Pilot, land.")
        assert cockpit.flights() == ["mantella_fpv_cmd:land"], cockpit.flights()
        assert cockpit.held is None

    def test_land_goes_at_once_with_the_player_aboard_too(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.set_value(cc.KEY_CONTEXT_IS_FLYING, True)
        cockpit.say("Pilot, land.")
        assert cockpit.flights() == ["mantella_fpv_cmd:land"], cockpit.flights()
        assert cockpit.held is None

    def test_patrol_on_the_ground_goes_at_once(self, cockpit):
        """At Kingsport Lighthouse: "Control the area, Pilot" was read back twice and expired."""
        cockpit.say("Control the area, Pilot")
        assert len(cockpit.flights()) == 1 and cockpit.held is None, (cockpit.flights(), cockpit.held)


class TestTheFinchFarmMorning:
    """Finch Farm to Greentop Nursery as it was said: five lines, three read-backs, and the pilot saying
    "destination set" while nothing was held. Now: the request on the first line, the word on the next."""

    def test_heading_out_to_is_a_request(self, cockpit):
        cockpit.gm._GameStateManager__last_ground_location = "Finch Farm"
        cockpit.say("We're heading out to Greentop Nursery")
        assert cockpit.held is not None and cockpit.held.destination.name == "Greentop Nursery"
        cockpit.say("Let's go")
        assert len(cockpit.flights()) == 1 and "Greentop Nursery" in cockpit.flights()[0]

    def test_the_answer_to_where_to_is_the_request(self, cockpit):
        cockpit.gm._GameStateManager__last_ground_location = "Finch Farm"
        cockpit.say("Let's go")                                    # nothing held: the pilot asks where to
        assert any("no destination has been set" in e for e in cockpit.events), cockpit.events
        cockpit.say("I said Green Top Nursery")
        assert cockpit.held is not None and cockpit.held.destination.name == "Greentop Nursery", cockpit.held
        cockpit.say("Let's go")
        assert len(cockpit.flights()) == 1 and "Greentop Nursery" in cockpit.flights()[0]

    def test_the_place_you_stand_in_named_a_moment_ago_is_no_request_on_ready(self, cockpit):
        # "Finch Farm" mentioned at Finch Farm, then "Let's go": the remembered place was read back as the
        # destination from the third path, the one without the where-the-aircraft-stands check
        cockpit.gm._GameStateManager__last_ground_location = "Finch Farm"
        cockpit.say("Quiet morning at Finch Farm")
        cockpit.say("Let's go")
        assert cockpit.held is None, cockpit.held
        assert any("no destination has been set" in e for e in cockpit.events), cockpit.events

    def test_a_place_named_three_minutes_back_is_still_there(self, cockpit, monkeypatch):
        import src.flight_command as fc
        clock = {"t": 1000.0}
        cockpit.gm._GameStateManager__place_memory = fc.PlaceMemory(now=lambda: clock["t"])
        cockpit.say("What about Greentop Nursery?")
        clock["t"] += 210                                          # the pilot and Curie talked a while
        cockpit.say("Let's go")
        assert cockpit.held is not None and cockpit.held.destination.name == "Greentop Nursery", cockpit.events


class TestWhatAnNpcLineDecides:
    """(v155) "You pick where we go": the companions' next line naming a chart place is flown at once. The pilot's
    own "X it is" holds X for the player's go: he accepted a companion's suggestion while the server held nothing,
    then told the player no destination was set."""

    @staticmethod
    def _line(name, text, pilot=False):
        from types import SimpleNamespace
        return SimpleNamespace(speaker=SimpleNamespace(name=name, game_name="My Pilot" if pilot else name,
                                                       is_player_character=False), text=text)

    def test_the_companions_pick_flies_at_once(self, cockpit):
        import time
        from src.pending_actions import take_pending_actions
        cockpit.gm._GameStateManager__companion_picks_until = time.time() + 60
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "Oh! Let us see Spectacle Island, I have heard the view is lovely."))
        assert len(cockpit.flights()) == 1 and "Spectacle Island" in cockpit.flights()[0]
        assert any("Course set for Spectacle Island" in e for e in cockpit.events), cockpit.events
        assert cockpit.gm._GameStateManager__companion_picks_until == 0.0        # one pick, then the choice is spent
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "Or Diamond City, later."))
        assert len(cockpit.flights()) == 1
        take_pending_actions()                       # the hook was called outside a game poll: drain its queue

    def test_the_companion_the_player_named_is_the_one_who_chooses(self, cockpit):
        # "Curie, pick a place" - Piper answered first and the aircraft went where Piper wanted
        import time
        import src.flight_command as fc
        from src.pending_actions import take_pending_actions
        assert fc.addressed_companion("Curie, pick a place", ["Piper", "Curie"]) == "Curie"
        assert fc.addressed_companion("You pick where we go, Piper", ["Piper", "Curie"]) == "Piper"
        assert fc.addressed_companion("Surprise me", ["Piper", "Curie"]) == ""
        event = fc.companion_pick_event(SETTLEMENTS, "Curie")
        assert event.startswith("Curie: the player has asked YOU") and "the choice is Curie's" in event
        cockpit.gm._GameStateManager__companion_picks_until = time.time() + 60
        cockpit.gm._GameStateManager__companion_picker = "Curie"
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Piper", "Abernathy Farm! I've been meaning to check on them."))
        assert cockpit.flights() == []                                   # not Piper's call
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "Spectacle Island, if I may - the lighthouse."))
        assert len(cockpit.flights()) == 1 and "Spectacle Island" in cockpit.flights()[0]
        take_pending_actions()

    @staticmethod
    def _companions():
        from types import SimpleNamespace
        return [SimpleNamespace(name=n, game_name=n, is_player_character=False) for n in ("Piper", "Curie")]

    def test_a_place_a_companion_already_named_is_their_pick(self, cockpit):
        # Curie: "are we ready to depart for Sanctuary?" - the player: "You tell the pilot" - Piper spoke next,
        # named Abernathy Farm, and the aircraft went there
        from src.pending_actions import take_pending_actions
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "Pilot Oakes, are we ready to depart for Sanctuary Hills?"))
        assert cockpit.flights() == [] and cockpit.held is None          # a suggestion flies nothing on its own
        cockpit.gm._companions_choose(cockpit.talk, "You tell the pilot", self._companions())
        assert len(cockpit.flights()) == 1 and "Sanctuary Hills" in cockpit.flights()[0], cockpit.orders
        assert any("Course set for Sanctuary Hills" in e for e in cockpit.events), cockpit.events
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Piper", "I think we should head to Finch Farm."))
        assert len(cockpit.flights()) == 1                                # the choice was made, Piper's is talk
        take_pending_actions()

    def test_a_suggestion_by_someone_else_waits_for_the_one_named(self, cockpit):
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Piper", "Finch Farm, maybe?"))
        cockpit.gm._companions_choose(cockpit.talk, "Curie, pick a place", self._companions())
        assert cockpit.flights() == []
        assert cockpit.gm._GameStateManager__companion_picker == "Curie"

    def test_an_old_suggestion_is_no_choice(self, cockpit):
        import time
        import src.game_manager as gm_module
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "Sanctuary Hills would be perfect."))
        found, who, at = cockpit.gm._GameStateManager__companion_suggested
        cockpit.gm._GameStateManager__companion_suggested = (found, who, at - gm_module.COMPANION_SUGGESTION_SECONDS - 1)
        cockpit.gm._companions_choose(cockpit.talk, "You pick", self._companions())
        assert cockpit.flights() == []
        assert cockpit.gm._GameStateManager__companion_picks_until > time.time()

    def test_the_choice_handed_over_by_name(self):
        # "It's up to Curie" and "Take us to wherever Piper wants to go" were not heard as handing it over
        import src.flight_command as fc
        names = ["Piper", "Curie"]
        for line in ("It's up to Curie", "Take us to wherever Piper wants to go", "Let Curie choose",
                     "Curie decides", "Piper's call"):
            assert fc.asks_companion_to_pick(line, names), line
        for line in ("Curie picks up the samples", "Piper wants a drink", "You pick up the gear", "Up to Curie's clinic"):
            assert not fc.asks_companion_to_pick(line, names), line
        assert fc.addressed_companion("It's up to Curie", names) == "Curie"

    def test_ready_after_a_companion_named_the_place_reads_it_back(self, cockpit):
        # Cait: "Let's head to the Combat Zone!" - the player: "Let's go" - the pilot was told no destination was
        # set and the aircraft stayed on the pad
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Cait", "Let's head to Spectacle Island! I'm in the mood."))
        cockpit.say("Let's go")
        assert cockpit.held is not None and cockpit.held.destination.name == "Spectacle Island", cockpit.events
        assert not any("no destination has been set" in e for e in cockpit.events), cockpit.events
        cockpit.say("Go")
        assert len(cockpit.flights()) == 1 and "Spectacle Island" in cockpit.flights()[0], cockpit.flights()

    def test_the_choice_handed_over_through_the_pilots_name(self):
        # "All right, tell Pilot Oakes where you want to go" and "give him the destination" were not heard as
        # handing the choice over
        import src.flight_command as fc
        fc.set_pilot_names(["Pilot Oakes"])
        try:
            names = ["Cait", "Piper"]
            for line in ("All right, tell Pilot Oakes where you want to go", "Cait, give him the destination",
                         "tell Oakes where we are going"):
                assert fc.asks_companion_to_pick(line, names), line
            for line in ("Oakes, how is the weather", "Tell Oakes a joke"):
                assert not fc.asks_companion_to_pick(line, names), line
        finally:
            fc.set_pilot_names([])

    def test_without_the_players_say_so_a_companion_naming_a_place_flies_nothing(self, cockpit):
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Curie", "I do miss Diamond City."))
        assert cockpit.flights() == [] and cockpit.held is None

    def test_the_players_words_hand_the_choice_over(self, cockpit):
        import src.flight_command as fc
        for line in ("You pick where we go, Curie", "Surprise me", "Your call, where to?", "Up to you two"):
            assert fc.asks_companion_to_pick(line), line
        for line in ("Pick up the pace", "I choose Sanctuary Hills", "Take us to the Castle"):
            assert not fc.asks_companion_to_pick(line), line
        event = fc.companion_pick_event(SETTLEMENTS)
        assert "name ONE place from the pilot's chart" in event and "reason of your own" in event

    def test_the_choice_draws_on_what_they_remember_of_the_places(self, cockpit):
        cockpit.talk.recall_also(SETTLEMENTS)
        assert cockpit.talk._Conversation__recall_extra_terms == SETTLEMENTS[:6]

    def test_the_pilots_own_word_holds_the_place(self, cockpit):
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Pilot Oakes", "Right you are, it is what it is. Strap in.", pilot=True))
        assert cockpit.held is None                                      # no place named: nothing held
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Pilot Oakes", "Diamond City it is, then. Strap in.", pilot=True))
        assert cockpit.held is not None and cockpit.held.destination.name == "Diamond City"
        cockpit.say("Let's go")
        assert len(cockpit.flights()) == 1 and "Diamond City" in cockpit.flights()[0]

    def test_the_pilot_merely_mentioning_a_place_holds_nothing(self, cockpit):
        cockpit.gm._flight_from_npc_line(cockpit.talk, self._line("Pilot Oakes", "We flew to Diamond City last week, remember?", pilot=True))
        assert cockpit.held is None

    def test_a_place_named_anywhere_in_a_long_line_is_found(self):
        import src.flight_command as fc
        assert fc.place_in("Honestly, I would love to see the shoreline at Spectacle Island again before winter.", SETTLEMENTS).name == "Spectacle Island"
        assert fc.place_in("The Castle, of course - the Minutemen owe us a drink.", SETTLEMENTS).name == "The Castle"
        assert fc.place_in("Anywhere with a roof will do.", SETTLEMENTS) is None


class TestTheTakeOffIsNotTheView:
    """(v155) Curie opened every flight with "The view from up here is quite lovely, isn't it?" - the carry-on beat
    half a second after the pilot's take-off line. No beat for a minute after a take-off, and the take-off event
    tells the passengers a flight is ordinary talk."""

    def test_the_take_off_event_speaks_to_the_passengers(self):
        import src.flight_command as fc
        text = fc.confirmed_event(fc.Destination("Sanctuary Hills", "settlement"))
        assert "takes off now" in text and "no remark on the view" in text
        assert "no remark on the view" not in fc.confirmed_event(fc.Destination("patrolling", "order", "patrol"))

    def test_no_carry_on_beat_for_a_minute_after_take_off(self, cockpit):
        import time
        cockpit.say("Take us to Sanctuary Hills")
        before = time.time()
        cockpit.say("Ready")
        assert len(cockpit.flights()) == 1
        assert cockpit.talk._Conversation__no_group_beat_until >= before + 50


class TestALeadInIsNoNegation:

    @pytest.mark.parametrize("line", ["No problem, take us to Diamond City.", "Don't worry, fly us to Diamond City.",
                                      # a dash breaks the clause too, and the polite way round is still a request
                                      "Not a problem - take us to Diamond City.",
                                      "Why don't you take us to Diamond City",
                                      "Can't you fly us to Diamond City?"])
    def test_the_request_is_held(self, cockpit, line):
        cockpit.say(line)
        assert cockpit.held is not None and cockpit.held.destination.name == "Diamond City", (line, cockpit.held)

    @pytest.mark.parametrize("line", ["I'm going to need you to fly us to Diamond City",
                                      "We're going to have to go to Diamond City",
                                      "Okay, we're going to get us to Diamond City"])
    def test_a_verb_after_going_to_moves_on_to_the_request(self, cockpit, line):
        cockpit.say(line)
        assert cockpit.held is not None and cockpit.held.destination.name == "Diamond City", (line, cockpit.held)

    @pytest.mark.parametrize("line", ["We can't go to Diamond City", "You won't fly us to Diamond City"])
    def test_a_refusal_is_still_none(self, cockpit, line):
        cockpit.say(line)
        assert cockpit.held is None, (line, cockpit.held)


class TestTheHangmansAlleyMorning:
    """Aboard at Finch Farm: "destination is Hangman's Alley" was no request, and the pilot and Curie said
    "destination set", "everything's set" with nothing held."""

    def test_destination_is_a_request(self, cockpit):
        cockpit.gm._GameStateManager__vb_settlements = list(SETTLEMENTS) + ["Hangman's Alley"]
        cockpit.say("destination is Hangman's Alley.")
        assert cockpit.held is not None and cockpit.held.destination.name == "Hangman's Alley", cockpit.held

    def test_the_destination_is_not_a_place_is_no_request(self, cockpit):
        cockpit.say("The destination is not Sanctuary.")
        assert cockpit.held is None

    def _ground(self, cockpit):
        cont = cockpit.cont
        ctx = cont.setdefault(cc.KEY_CONTEXT, {})
        values = ctx.setdefault(cc.KEY_CONTEXT_CUSTOMVALUES, {})
        values[cc.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE] = 0
        cockpit.gm.continue_conversation(cont)
        return str(cockpit.talk.context.get_custom_context_value(cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE) or "")

    def test_the_pilot_is_told_no_course_is_set(self, cockpit):
        line = self._ground(cockpit)
        assert "No course is set" in line, line

    def test_the_pilot_is_told_what_waits_for_the_word(self, cockpit):
        cockpit.say("Take us to Diamond City")
        line = self._ground(cockpit)
        assert "Diamond City has been read back" in line and "No course is set" not in line, line


class TestTheAnswerToWhereTo:
    """The place named after the pilot is told to ask "where to?" becomes the request - but never the place
    the aircraft stands at, and never from a "where to?" asked in an earlier conversation."""

    def test_where_the_aircraft_stands_is_no_answer(self, cockpit):
        cockpit.gm._GameStateManager__last_ground_location = "Sanctuary Hills"
        cockpit.say("Let's go")                                    # nothing held: the pilot asks where to
        cockpit.say("I said Sanctuary Hills")
        assert cockpit.held is None, cockpit.held

    def test_a_new_conversation_does_not_inherit_the_question(self, cockpit, example_start_conversation_request,
                                                             example_continue_conversation_request, monkeypatch):
        from tests.test_conversation_flows import _dump
        cockpit.say("Let's go")                                    # the pilot is told to ask where to
        cockpit.gm.end_conversation({})
        again = Cockpit(cockpit.gm, _dump(example_start_conversation_request),
                        _dump(example_continue_conversation_request), monkeypatch)
        again.say("I said Greentop Nursery")
        assert again.held is None, again.held


class TestAnOrderRightAfterCallingThePilot:
    """"Oakes" - "Yeah, Sebastian?" - "circle us": with Piper in the conversation the order needed the pilot's name
    in the same line, so nothing reached the game while the pilot said he was circling."""

    @staticmethod
    def _with_piper(cockpit, piper):
        piper.game_name = "Piper"
        cockpit.talk.context.npcs_in_conversation.add_or_update_character(piper)

    def test_the_line_after_his_name_is_his(self, cockpit, another_example_skyrim_npc_character):
        self._with_piper(cockpit, another_example_skyrim_npc_character)
        cockpit.say("circle us")
        assert cockpit.flights() == [], cockpit.flights()               # could be meant for Piper
        cockpit.say(cockpit.pilot.name)
        cockpit.say("circle us")
        assert cockpit.flights() == ["mantella_fpv_cmd:orbit"], cockpit.flights()

    def test_his_name_two_lines_back_is_not_enough(self, cockpit, another_example_skyrim_npc_character):
        self._with_piper(cockpit, another_example_skyrim_npc_character)
        cockpit.say(cockpit.pilot.name)
        cockpit.say("How's the weather up there?")
        cockpit.say("follow me")
        assert cockpit.flights() == [], cockpit.flights()

    def test_his_name_a_long_pause_ago_is_not_enough(self, cockpit, another_example_skyrim_npc_character):
        import src.game_manager as gm_module
        self._with_piper(cockpit, another_example_skyrim_npc_character)
        cockpit.say(cockpit.pilot.name)
        cockpit.gm._GameStateManager__pilot_named_at -= gm_module.PILOT_ADDRESSED_SECONDS + 1
        cockpit.say("follow me")
        assert cockpit.flights() == [], cockpit.flights()


class TestThePilotKnowsWhetherThePlayerIsComing:
    """Sent on alone from the ground ("fly it over there and wait"), the pilot was told he would take off "when the
    player is ready" and then that "the vertibird takes off now", and talked as if the player were on board:
    "we'll lift off", "we're airborne, how's everything looking from your end?"."""

    @staticmethod
    def _told(cockpit) -> str:
        return " ".join(cockpit.events)

    def test_sent_alone_the_read_back_says_the_player_stays_behind(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        assert "not aboard" in self._told(cockpit), cockpit.events

    def test_sent_alone_the_take_off_leaves_the_player_behind(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Ready")
        told = self._told(cockpit)
        assert "takes off now" in told and "not aboard" in told, cockpit.events

    def test_aboard_in_the_air_the_player_flies_too(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_IS_FLYING, True)
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Ready")
        assert len(cockpit.flights()) == 1
        assert "not aboard" not in self._told(cockpit), cockpit.events

    def test_seated_aboard_on_the_pad_the_player_flies_too(self, cockpit):
        # the flight line is set as soon as the player sits in the aircraft, before it lifts
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE, "You are aboard the vertibird on the pad.")
        cockpit.say("Take us to Sanctuary Hills")
        assert "not aboard" not in self._told(cockpit), cockpit.events
        cockpit.say("Ready")
        assert "not aboard" not in self._told(cockpit), cockpit.events
