"""Radiant conversations must not carry the player's quest journal.

Radiant chat is NPC-to-NPC with the player standing there. The radiant prompt
forbids discussing the player, but the same prompt was also carrying the
player's completed-quest wiki text and their milestone deeds - tens of
thousands of characters of player material arguing the opposite. The
instruction loses that argument."""
from src.http.communication_constants import communication_constants


class TestRadiantExcludesQuestJournal:

    def test_quests_present_for_normal_conversation(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NPC_QUESTS: "Story of the Century:completed"},
            None)
        assert "MISSIONS" in default_context.get_game_context()

    def test_quests_absent_for_radiant(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NPC_QUESTS: "Story of the Century:completed"},
            None)
        assert "MISSIONS" not in default_context.get_game_context(radiant=True)


class TestRadiantPromptWiring:
    """The trimming is worthless if the radiant conversation type does not
    actually ask for it."""

    def test_radiant_type_requests_trimmed_context(self, default_context, default_config):
        from src.conversation.conversation_type import radiant
        captured = {}
        original = default_context.generate_system_message

        def spy(prompt, actions, radiant=False):
            captured["radiant"] = radiant
            return original(prompt, actions, radiant=radiant)

        default_context.generate_system_message = spy
        radiant(default_config).generate_prompt(default_context)
        assert captured["radiant"] is True

    def test_player_quest_journal_absent_from_real_radiant_prompt(self, default_context, default_config):
        from src.conversation.conversation_type import radiant
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NPC_QUESTS: "Story of the Century:completed"},
            None)
        prompt = radiant(default_config).generate_prompt(default_context)
        assert "QUESTS" not in prompt
