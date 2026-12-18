"""Four smaller defects found in a code review.

Grouped because they are all the same kind of thing: code that works on the
happy path and falls over on an input or a thread it did not expect.
"""
import threading

import pytest


class TestTheOperatorStaysHungUp:
    """`hail` returned None once connected, so ordinary conversation could
    not re-dial. There was no equivalent state for a call the operator had
    DROPPED: after "No contact by that name. Clearing the channel." the
    object was still live, and one more utterance arriving before the end
    sequence ran would connect it after all - on a channel already cleared.
    """

    def _contacts(self):
        class Book:
            def names(self):
                return ["Cait"]

            def match(self, spoken):
                return None

            def pilot(self):
                return None

        return Book()

    def test_it_hangs_up_after_the_last_attempt(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        contacts = self._contacts()
        for _ in range(RadioOperator.MAX_ATTEMPTS - 1):
            assert operator.hail("qqqq", contacts).hang_up is False
        assert operator.hail("qqqq", contacts).hang_up is True

    def test_nothing_connects_after_it_hung_up(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        contacts = self._contacts()
        operator.hail("qqqq", contacts)
        operator.hail("qqqq", contacts)          # channel cleared here
        result = operator.hail("Cait", contacts)
        assert result is None or result.persona is None, \
            "a cleared channel connected a call"
        assert not operator.is_connected

    def test_the_attempt_count_does_not_run_away(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        contacts = self._contacts()
        for _ in range(20):
            operator.hail("qqqq", contacts)
        assert operator.is_hung_up

    def test_a_connected_call_is_not_marked_hung_up(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()

        class Book:
            def names(self):
                return ["Cait"]

            def match(self, spoken):
                return {"name": "Cait", "voice_model": "v", "bio": "",
                        "gender": 0, "ref_id": "", "last_seen": ""}

            def pilot(self):
                return None

        assert operator.hail("Cait", Book()).persona is not None
        assert operator.is_connected
        assert not operator.is_hung_up


class TestCooldownsAreThreadSafe:
    """`_last_seen` is a bare module global written from HTTP handler
    threads. `_prune` sorts it, and sorting a dict another thread is writing
    raises RuntimeError: dictionary changed size during iteration."""

    def test_hammering_it_from_many_threads_does_not_raise(self):
        from src.event_cooldown import should_report, reset_event_cooldowns
        reset_event_cooldowns()
        errors = []

        def worker(n):
            try:
                for i in range(400):
                    should_report(f"event {n}-{i}", now=1000.0 + i)
            except Exception as e:                       # pragma: no cover
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"race in the cooldown table: {errors[:3]}"

    def test_the_table_is_still_capped(self):
        from src.event_cooldown import should_report, reset_event_cooldowns, MAX_TRACKED
        import src.event_cooldown as ec
        reset_event_cooldowns()
        for i in range(MAX_TRACKED * 2):
            should_report(f"unique event {i}", now=1000.0 + i)
        assert len(ec._last_seen) <= MAX_TRACKED

    def test_combat_reporting_is_thread_safe(self):
        from src.combat_context import combat_event, reset
        reset()
        errors = []

        def worker(n):
            try:
                for i in range(300):
                    combat_event(f"Raider {n}-{i}", now=1000.0 + i, key=f"k{n}")
            except Exception as e:                       # pragma: no cover
                errors.append(e)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"race in the combat table: {errors[:3]}"


class TestFlightHelpersSurviveNothing:
    """These are handed whatever the game sent. Two of the three had no
    guard and raised TypeError on None, taking the whole context build with
    them."""

    def _helpers(self):
        from src.flight_events import (collapse_combat, drop_malformed_events,
                                       rewrite_seat_events)
        return (collapse_combat, drop_malformed_events,
                lambda e: rewrite_seat_events(e, True),
                lambda e: rewrite_seat_events(e, False))

    def test_none_is_accepted_everywhere(self):
        for fn in self._helpers():
            assert list(fn(None)) == []

    def test_an_empty_list_is_accepted_everywhere(self):
        for fn in self._helpers():
            assert list(fn([])) == []

    def test_a_none_element_does_not_crash(self):
        events = ["The player is now in combat!", None,
                  "Piper has joined the conversation."]
        for fn in self._helpers():
            assert None not in list(fn(list(events)))


class TestCreaturesGetAnArticle:
    """"a Gulper" reads right; "The player is fighting Feral Ghoul." does
    not. The rule was "capitalised and multi-word means a named individual",
    which is true of a two-word named trader and false of every two-word species in
    the game."""

    @pytest.mark.parametrize("name, expected", [
        ("Feral Ghoul", "a Feral Ghoul"),
        ("Super Mutant Warlord", "a Super Mutant Warlord"),
        ("Mirelurk Queen", "a Mirelurk Queen"),
        ("Glowing Gulper", "a Glowing Gulper"),
        ("Gunner Conscript", "a Gunner Conscript"),
        ("Assaultron Dominator", "an Assaultron Dominator"),
    ])
    def test_a_species_gets_its_article(self, name, expected):
        from src.combat_context import _with_article
        assert _with_article(name) == expected

    @pytest.mark.parametrize("name", [
        "Trashcan Carla", "Doc Winters", "Pilot Kessler", "Preston Garvey",
    ])
    def test_a_person_does_not(self, name):
        from src.combat_context import _with_article
        assert _with_article(name) == name

    def test_a_bare_species_still_works(self):
        from src.combat_context import _with_article
        assert _with_article("Gulper") == "a Gulper"
        assert _with_article("Assaultron") == "an Assaultron"

    @pytest.mark.parametrize("name", [
        # Review follow-up: "one word means a species" gave every named
        # character in the game an article - "The player is fighting a"
        # followed by a person's name. Only the creature vocabulary decides now.
        "Kellogg", "Swan", "Gage", "Nisha", "Mason", "Marowski", "Pickman",
        "Sinjin", "Ivey", "Tektus", "Dogmeat", "Codsworth", "Curie", "Cait",
        "MacCready", "Strong", "Ada", "Hancock", "DiMA", "X6-88", "Deacon",
        "Glory", "Hunter",
    ])
    def test_a_named_character_never_gets_an_article(self, name):
        from src.combat_context import _with_article
        assert _with_article(name) == name

    @pytest.mark.parametrize("name", [
        "Grand Zealot Richter", "Zealot Ware", "Child of Atom",
        "Operator Lizzie", "Mother Isolde", "Brother Kane",
        "Sister Gwyneth", "Old Longfellow", "Nick Valentine",
    ])
    def test_a_named_character_with_a_title_does_not_either(self, name):
        from src.combat_context import _with_article
        assert _with_article(name) == name

    @pytest.mark.parametrize("name, expected", [
        ("Rust Devil", "a Rust Devil"),
        ("Cave Cricket", "a Cave Cricket"),
        ("Institute Coser", "an Institute Coser"),
        ("Radroach", "a Radroach"),
        ("Deathclaw", "a Deathclaw"),
        ("Mirelurk Hunter", "a Mirelurk Hunter"),
    ])
    def test_creatures_that_were_missed(self, name, expected):
        from src.combat_context import _with_article
        assert _with_article(name) == expected

    def test_it_does_not_crash_on_nothing(self):
        from src.combat_context import _with_article
        for name in ("", " "):
            _with_article(name)


class TestAClearedChannelStaysSilent:
    """Follow-up to the hung-up state above.

    `hail` returning None means "not a switchboard turn" to the caller, and
    the caller's answer to that is to let the LLM generate. So marking the
    operator hung up handed the turn to the model with the Radio Operator
    persona still active - the improvising switchboard, arrived at from the
    other direction. A cleared channel has to suppress generation, not
    decline to comment on it.
    """

    def _manager(self, operator):
        from src.game_manager import GameStateManager
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__radio_call_active = True
        gm._GameStateManager__radio_operator = operator
        gm._GameStateManager__radio_contacts = None
        gm._GameStateManager__radio_dial_target = None
        gm._GameStateManager__talk = None
        return gm

    def test_a_hung_up_operator_suppresses_generation(self):
        from src.game_manager import GameStateManager
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        operator._RadioOperator__hung_up = True
        directive = GameStateManager._radio_dial(self._manager(operator), "Cait")
        assert directive, "a cleared channel must not fall through to the LLM"
        assert directive.get("silent") or directive.get("line")

    def test_a_connected_call_still_hands_over_to_the_llm(self):
        from src.game_manager import GameStateManager
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        operator._RadioOperator__connected = True
        directive = GameStateManager._radio_dial(self._manager(operator), "how are you")
        assert directive is None, "a connected call must let the contact speak"

    def test_the_conversation_honours_a_silent_directive(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation)
        assert '"silent"' in source or "'silent'" in source,             "nothing consumes the silent directive"
