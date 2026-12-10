"""Fixes for the cloud review of the radio-handset work.

Each test here pins a defect the review found by reading the working tree.
They are grouped by the defect rather than by module, because the point of
each one is "this specific thing must not come back".
"""
import types

import pytest


class _Contacts:
    """Minimum contact book the operator needs."""

    def __init__(self, names):
        self.__names = list(names)

    def names(self):
        return list(self.__names)

    def match(self, spoken):
        return None

    def pilot(self):
        return None


class TestAudibleCombatSurvivesASecondFilter:
    """The event stream was filtered for the radio in game_manager AND again
    in Context. The line the first pass produces - "you can hear gunfire" -
    matched neither the callee-side markers nor the combat markers, so the
    second pass silently deleted it, and the first pass had already burned
    the 60s cooldown so no replacement was generated. The feature never
    fired end to end. The duplicate pass is gone; the filter is also made
    idempotent so a future duplicate cannot resurrect the bug.
    """

    def test_the_audible_combat_line_survives_being_filtered_again(self):
        from src.radio_isolation import events_for_radio_call, AUDIBLE_COMBAT
        once = events_for_radio_call(["The player is now in combat!"], True,
                                     now=1000.0)
        assert AUDIBLE_COMBAT in once
        twice = events_for_radio_call(once, True, now=1000.5)
        assert twice == once, "second pass deleted the line it was given"

    def test_filtering_is_stable_however_many_times_it_runs(self):
        from src.radio_isolation import events_for_radio_call
        events = ["The player is now in combat!",
                  "The vertibird has taken off.",
                  "The player is overencumbered"]
        once = events_for_radio_call(events, True, now=2000.0)
        assert events_for_radio_call(once, True, now=2001.0) == once

    def test_the_game_manager_no_longer_filters_before_the_context_does(self):
        # Architectural: Context is the single place that filters, so the
        # cooldown is spent once and the result is not re-examined.
        import pathlib
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / "src/game_manager.py").read_text(encoding="utf-8")
        assert "events_for_radio_call" not in source


class TestSilenceNeverBypassesTheSwitchboard:
    """conversation.py skipped the dial hook on a silence timeout, which left
    the Radio Operator persona live and handed the turn to the LLM - the
    switchboard would then improvise, which is the one thing it must never
    do. The hook already handles empty input by re-greeting."""

    def test_the_dial_hook_is_not_gated_on_silence(self):
        import pathlib
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / "src/conversation/conversation.py").read_text(encoding="utf-8")
        assert "if self.radio_dial_hook and not is_silence_timeout:" not in source
        assert "if self.radio_dial_hook:" in source

    def test_the_operator_re_greets_on_empty_input(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        operator.greet()
        result = operator.hail("", _Contacts(["Cait"]))
        assert result is not None and result.line
        assert not result.hang_up, "silence must not drop the call"

    def test_silence_does_not_spend_the_retry(self):
        # A quiet moment must not clear a channel the player has not
        # actually failed to use. Silence has its own, separate cap
        # (MAX_SILENCES) so the line still closes when
        # nobody ever speaks; below that cap the mishear budget is untouched.
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        contacts = _Contacts(["Cait"])
        for _ in range(RadioOperator.MAX_SILENCES - 1):
            assert not operator.hail("   ", contacts).hang_up
        # A real mishear still spends attempts as before.
        for _ in range(RadioOperator.MAX_ATTEMPTS - 1):
            assert operator.hail("qqqq", contacts).hang_up is False
        assert operator.hail("qqqq", contacts).hang_up is True

    def test_a_dead_line_still_closes(self):
        # Nobody speaking at all must not hold the microphone open forever.
        from src.radio_operator import RadioOperator
        operator = RadioOperator()
        contacts = _Contacts(["Cait"])
        results = [operator.hail("", contacts)
                   for _ in range(RadioOperator.MAX_SILENCES)]
        assert [r.hang_up for r in results[:-1]] == [False] * (RadioOperator.MAX_SILENCES - 1)
        assert results[-1].hang_up is True
        assert results[-1].line == RadioOperator.NO_ANSWER
        assert operator.is_hung_up


class TestOnlyTheOperatorIsDeniedMemories:
    """The guard matched game_name == "Mantella Radio", which a dialled
    contact deliberately keeps so Papyrus can still address the relay. That
    meant every real person reached by radio was skipped by consolidation
    and orphan recovery - the opposite of the intent, which is that call
    memories join the same stream as face-to-face ones."""

    def _character(self, name, game_name):
        return types.SimpleNamespace(name=name, game_name=game_name,
                                     is_player_character=False)

    def test_the_undialled_operator_is_skipped(self):
        from src.remember.summaries import _is_switchboard
        assert _is_switchboard(self._character("Radio Operator", "Mantella Radio"))

    def test_a_contact_reached_by_radio_keeps_their_memories(self):
        from src.remember.summaries import _is_switchboard
        assert not _is_switchboard(self._character("Cait", "Mantella Radio"))

    def test_someone_stood_in_front_of_you_is_unaffected(self):
        from src.remember.summaries import _is_switchboard
        assert not _is_switchboard(self._character("Piper", "Piper"))

    def test_the_save_path_also_refuses_the_operator(self):
        # Previously only the consolidation path was guarded, so an
        # un-dialled operator still had a summary written for it.
        import inspect
        from src.remember.summaries import Summaries
        source = inspect.getsource(Summaries.save_conversation_state)
        assert "_is_switchboard" in source


class TestTimingDecoratorStaysWithItsFunction:
    """An inserted method took the decorator that belonged to the one below
    it, silently dropping initiate_end_sequence from the timing log."""

    def test_the_end_sequence_is_still_timed(self):
        from src.conversation.conversation import Conversation
        assert hasattr(Conversation.initiate_end_sequence, "__wrapped__"), \
            "initiate_end_sequence lost its @utils.time_it"

    def test_the_goodbye_generator_is_timed_too(self):
        from src.conversation.conversation import Conversation
        generator = getattr(Conversation, "_Conversation__generate_goodbye")
        assert hasattr(generator, "__wrapped__")


class TestASecondCallStartsClean:
    """Found while reviewing the call lifecycle.

    The switchboard state (operator, greeted flag, dialled target) was only
    cleared by a context update that reported no radio call. Hanging up ends
    the conversation, so between two consecutive calls no such update ever
    arrives: the second call reused the first call's operator, which was
    already marked connected.

    What the player got: no dial tone, no "Operator. Who are you calling?",
    and the LLM generating as "Radio Operator" - the improvising switchboard
    the whole design exists to prevent.
    """

    def test_the_reset_clears_every_piece_of_call_state(self):
        from src.game_manager import GameStateManager
        from src.radio_operator import RadioOperator
        blank = GameStateManager.__new__(GameStateManager)
        stale = RadioOperator()
        stale._RadioOperator__connected = True
        blank._GameStateManager__radio_operator = stale
        blank._GameStateManager__radio_greeted = True
        blank._GameStateManager__radio_dial_target = {"name": "Cait"}
        blank._GameStateManager__radio_call_active = True

        GameStateManager._reset_radio_call_state(blank)

        assert blank._GameStateManager__radio_operator is None
        assert blank._GameStateManager__radio_greeted is False
        assert blank._GameStateManager__radio_dial_target is None
        assert blank._GameStateManager__radio_call_active is False

    def test_a_new_conversation_resets_instead_of_only_clearing_the_target(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager.start_conversation)
        assert "_reset_radio_call_state" in source,             "conversation start must clear the whole switchboard, not just the target"

    def test_the_end_of_a_call_uses_the_same_reset(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager)
        assert source.count("_reset_radio_call_state") >= 3,             "one place should own clearing call state"


class TestReadingEventsIsNotDestructive:
    """Found while reviewing the event path.

    get_context_ingame_events() is called twice in one turn: once by
    resume_from_action_result purely to ask "is anything pending?", and again
    by update_game_events to actually build the message. The radio filter it
    runs is STATEFUL - it spends a 60-second cooldown to emit its "you can
    hear gunfire" line - so the asking call consumed the line and the
    building call got nothing. Same defect class as the duplicate filter the
    cloud review found, reached by a different route.

    It also handed out the context's own list, which the caller then appended
    "Interrupting..." to.
    """

    def _context(self, events, radio_call=True):
        from src.conversation.context import Context
        ctx = Context.__new__(Context)
        ctx._Context__ingame_events = list(events)
        ctx._Context__ingame_events_cache = None
        ctx._Context__is_radio_call = lambda: radio_call
        return ctx

    def test_asking_twice_gives_the_same_answer(self):
        from src.conversation.context import Context
        from src.radio_isolation import AUDIBLE_COMBAT
        ctx = self._context(["The player is now in combat!"])
        first = Context.get_context_ingame_events(ctx)
        second = Context.get_context_ingame_events(ctx)
        assert AUDIBLE_COMBAT in first
        assert second == first, "the second read lost what the first consumed"

    def test_the_caller_cannot_mutate_the_context(self):
        from src.conversation.context import Context
        ctx = self._context(["The player is now in combat!"], radio_call=False)
        got = Context.get_context_ingame_events(ctx)
        got.append("Interrupting...")
        assert "Interrupting..." not in ctx._Context__ingame_events

    def test_new_events_are_picked_up_after_a_cached_read(self):
        from src.conversation.context import Context
        ctx = self._context(["The player is overencumbered"], radio_call=False)
        assert Context.get_context_ingame_events(ctx) == ["The player is overencumbered"]
        ctx._Context__ingame_events.append("Piper has joined the conversation.")
        assert len(Context.get_context_ingame_events(ctx)) == 2

    def test_clearing_really_clears(self):
        from src.conversation.context import Context
        ctx = self._context(["The player is overencumbered"], radio_call=False)
        Context.get_context_ingame_events(ctx)
        Context.clear_context_ingame_events(ctx)
        assert Context.get_context_ingame_events(ctx) == []
