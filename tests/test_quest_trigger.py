"""Tests for the GetActiveQuest trigger phrase detection and quest list enrichment."""
import pytest


class TestQuestTriggerPhrase:
    """Test that the trigger phrase is detected correctly from STT input."""

    def test_exact_match(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("what's the plan?", "what's the plan?") is True

    def test_case_insensitive(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("What's The Plan?", "what's the plan?") is True

    def test_no_punctuation(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("whats the plan", "what's the plan?") is True

    def test_no_match(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("hello there", "what's the plan?") is False

    def test_partial_match_rejects(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("what's the plan for dinner", "what's the plan?") is False

    def test_embedded_in_sentence_rejects(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("so what's the plan then", "what's the plan?") is False

    def test_custom_trigger(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("brief me", "brief me") is True

    def test_empty_input(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("", "what's the plan?") is False

    def test_empty_trigger(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("what's the plan?", "") is False

    def test_stt_extra_whitespace(self):
        from src.quest_trigger import is_quest_trigger
        assert is_quest_trigger("  what's the plan  ", "what's the plan?") is True



class TestQuestListEnrichment:
    """Test parsing Papyrus quest data and enriching with DB metadata."""

    def test_parse_single_quest(self):
        from src.quest_trigger import parse_running_quests
        raw = "736898:Concierge:100"
        result = parse_running_quests(raw)
        assert len(result) == 1
        assert result[0]['formid_decimal'] == '736898'
        assert result[0]['name'] == 'Concierge'
        assert result[0]['stage'] == '100'

    def test_parse_multiple_quests(self):
        from src.quest_trigger import parse_running_quests
        raw = "736898:Concierge:100|141822:Long Time Coming:105"
        result = parse_running_quests(raw)
        assert len(result) == 2
        assert result[1]['name'] == 'Long Time Coming'

    def test_parse_none(self):
        from src.quest_trigger import parse_running_quests
        result = parse_running_quests("NONE")
        assert result == []

    def test_parse_empty(self):
        from src.quest_trigger import parse_running_quests
        result = parse_running_quests("")
        assert result == []

    def test_parse_malformed_entry_skipped(self):
        from src.quest_trigger import parse_running_quests
        raw = "736898:Concierge:100|baddata|141822:Long Time Coming:105"
        result = parse_running_quests(raw)
        assert len(result) == 2


class TestQuestFactionGrouping:
    """Test grouping quests by faction."""

    def test_group_by_faction(self):
        from src.quest_trigger import group_quests_by_faction
        quests = [
            {'name': 'Butcher\'s Bill', 'faction': 'Railroad', 'location': ''},
            {'name': 'Concierge', 'faction': 'Railroad', 'location': ''},
            {'name': 'Semper Invicta', 'faction': 'Brotherhood of Steel', 'location': ''},
            {'name': 'Long Time Coming', 'faction': '', 'location': ''},
        ]
        groups = group_quests_by_faction(quests)
        assert len(groups['Railroad']) == 2
        assert len(groups['Brotherhood of Steel']) == 1
        assert len(groups['Other']) == 1

    def test_empty_list(self):
        from src.quest_trigger import group_quests_by_faction
        groups = group_quests_by_faction([])
        assert groups == {}


class TestBuildQuestContext:
    """Test building the LLM context string from grouped quests."""

    def test_context_has_no_stage_numbers(self):
        from src.quest_trigger import build_quest_context_for_llm
        quests = [
            {'name': 'Concierge', 'faction': 'Railroad', 'location': 'Mercer Safehouse', 'stage': '100'},
        ]
        context = build_quest_context_for_llm(quests)
        # Stage number should not appear in the quest list portion
        quest_list_section = context.split("Mission list by category:")[1].split("INSTRUCTIONS:")[0]
        assert '100' not in quest_list_section
        assert 'Concierge' in context

    def test_context_has_faction_info(self):
        from src.quest_trigger import build_quest_context_for_llm
        quests = [
            {'name': 'Semper Invicta', 'faction': 'Brotherhood of Steel', 'location': 'Cambridge Police Station', 'stage': '200'},
        ]
        context = build_quest_context_for_llm(quests)
        assert 'Brotherhood of Steel' in context

    def test_context_instructs_no_game_data(self):
        from src.quest_trigger import build_quest_context_for_llm
        quests = [
            {'name': 'Concierge', 'faction': 'Railroad', 'location': '', 'stage': '100'},
        ]
        context = build_quest_context_for_llm(quests)
        assert 'stage numbers' in context.lower() or 'game system' in context.lower()

    def test_context_with_multiple_factions(self):
        from src.quest_trigger import build_quest_context_for_llm
        quests = [
            {'name': 'Butcher\'s Bill', 'faction': 'Railroad', 'location': '', 'stage': '50'},
            {'name': 'Semper Invicta', 'faction': 'Brotherhood of Steel', 'location': '', 'stage': '10'},
            {'name': 'Taking Independence', 'faction': 'Minutemen', 'location': 'The Castle', 'stage': '30'},
            {'name': 'Long Time Coming', 'faction': '', 'location': '', 'stage': '105'},
        ]
        context = build_quest_context_for_llm(quests)
        assert 'Railroad' in context
        assert 'Brotherhood of Steel' in context
        assert 'Minutemen' in context
        assert 'Other' in context
        assert "4 running missions" in context
        # No stage numbers in quest list
        quest_list_section = context.split("Mission list by category:")[1].split("INSTRUCTIONS:")[0]
        assert '50' not in quest_list_section
        assert '10' not in quest_list_section
        assert '105' not in quest_list_section

    def test_context_includes_location(self):
        from src.quest_trigger import build_quest_context_for_llm
        quests = [
            {'name': 'Taking Independence', 'faction': 'Minutemen', 'location': 'The Castle', 'stage': '30'},
        ]
        context = build_quest_context_for_llm(quests)
        assert 'The Castle' in context


class TestSeveralTriggerPhrases:
    """One phrase is not enough - a player may type "what's the plan" while
    speech recognition returns "what is the plan"."""

    PHRASES = "what's the plan, what is the plan, what should we do next"

    def test_any_listed_phrase_matches_on_its_own(self):
        from src.quest_trigger import is_quest_trigger
        for said in ("What's the plan?", "what is the plan", "What should we do next?"):
            assert is_quest_trigger(said, self.PHRASES), said

    def test_still_exact_only(self):
        from src.quest_trigger import is_quest_trigger
        assert not is_quest_trigger("so what is the plan then", self.PHRASES)
        assert not is_quest_trigger("next", self.PHRASES)

    def test_blanks_in_the_list_are_ignored(self):
        from src.quest_trigger import is_quest_trigger, trigger_phrases
        assert trigger_phrases(" , what is the plan,, ") == ["what is the plan"]
        assert not is_quest_trigger("", " , ")


class TestThePhraseIsCheckedAfterTranscription:
    """A spoken "What's the plan?" did not fire the rundown; it fired only
    after a long pause before speaking.

    The check lived on the request's own player_input text. In VR that text
    is empty: the transcription happens inside process_player_input, and the
    transcript only comes back as typed input when the player took longer
    than events_refresh_time to speak. Said within ten seconds of the mic
    opening, the phrase never reached the check. It now runs in the
    before_events hook, on whatever text the turn actually has, and the hook
    can consume the turn so the phrase does not also go to the model."""

    def test_a_consuming_hook_ends_the_turn_without_a_message(self, default_conversation):
        from unittest.mock import patch
        conv = default_conversation
        messages = getattr(conv, "_Conversation__messages")
        before = len(messages.get_talk_only())
        with patch.object(conv, "_Conversation__stop_generation"):
            text, refresh, spoken = conv.process_player_input(
                "What's the plan?", before_events=lambda t: True)
        assert (text, refresh, spoken) == ("What's the plan?", False, None)
        assert len(messages.get_talk_only()) == before

    def test_a_declining_hook_lets_the_turn_through(self, default_conversation):
        from unittest.mock import patch
        conv = default_conversation
        messages = getattr(conv, "_Conversation__messages")
        before = len(messages.get_talk_only())
        seen = []
        with patch.object(conv, "_Conversation__stop_generation"):
            conv.process_player_input("Hello there",
                                      before_events=lambda t: seen.append(t) or False)
        assert seen == ["Hello there"]
        assert len(messages.get_talk_only()) == before + 1

    def test_the_gate_is_in_the_hook_not_on_the_raw_request(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager)
        i_hook = src.index("def on_player_text(")
        i_call = src.index("before_events=on_player_text")
        # exactly one check, and it sits inside the hook
        assert src.count("is_quest_trigger(text.strip(), self.__config.quest_trigger_phrase)") == 1
        assert src.count("is_quest_trigger(player_text.strip()") == 0
        i_gate = src.index("is_quest_trigger(text.strip(), self.__config.quest_trigger_phrase)")
        assert i_hook < i_gate < i_call
        # and the stall line is sent once the transcript has been seen
        assert src.index("_send_quest_stall_line(input_json)", i_call) > i_call
