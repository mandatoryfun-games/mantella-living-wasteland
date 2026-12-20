"""Tests that radiant prompts support game context (quests, world facts)."""


class TestRadiantGameContext:

    def test_game_context_allowed_in_radiant_prompts(self):
        from src.config.definitions.prompt_definitions import PromptDefinitions
        assert "game_context" in PromptDefinitions.ALLOWED_PROMPT_VARIABLES_RADIANT

    def test_fallout4_radiant_default_includes_game_context(self):
        from src.config.definitions.prompt_definitions import PromptDefinitions
        config_value = PromptDefinitions.get_fallout4_radiant_prompt_config_value()
        assert "{game_context}" in config_value.default_value
