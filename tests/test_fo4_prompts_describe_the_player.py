"""The Fallout 4 prompts must say who the player is, not just name him.

The multi-NPC prompt listed the player among the participants, promised
"Here are their backgrounds:", gave only the NPC bios, then said "you can
only respond as <the NPCs>". An NPC then spent its lines asking whether the
player should be removed from the scene or given a background.
The configured player_character_description was never in the prompt: the
Skyrim prompts carry {player_description}, the Fallout 4 ones did not.
"""
import re

from src.config.definitions.prompt_definitions import PromptDefinitions


def _default(getter) -> str:
    return getter().default_value


class TestTheFallout4PromptsCarryThePlayerDescription:

    def test_multi_npc_prompt_describes_the_player_before_the_bios(self):
        prompt = _default(PromptDefinitions.get_fallout4_multi_npc_prompt_config_value)
        assert "{player_description}" in prompt
        assert prompt.index("{player_description}") < prompt.index("{bios}")
        # and the promise no longer covers the player, whose bio never follows
        assert "Here are their backgrounds" not in prompt

    def test_single_npc_prompt_describes_the_player(self):
        prompt = _default(PromptDefinitions.get_fallout4_prompt_config_value)
        assert "{player_description}" in prompt

    def test_the_description_is_introduced_not_just_pasted_after_the_name(self):
        # "<player name> A tall handsome man with grey hair." is what the Skyrim
        # layout produces; the description is a sentence of its own here.
        for getter in (PromptDefinitions.get_fallout4_multi_npc_prompt_config_value,
                       PromptDefinitions.get_fallout4_prompt_config_value):
            prompt = _default(getter)
            assert re.search(r"About \{player_name\}[^:]*: \{player_description\}", prompt), prompt[:200]

    def test_only_allowed_variables_are_used(self):
        allowed = set(PromptDefinitions.ALLOWED_PROMPT_VARIABLES)
        for getter in (PromptDefinitions.get_fallout4_multi_npc_prompt_config_value,
                       PromptDefinitions.get_fallout4_prompt_config_value):
            used = set(re.findall(r"\{([a-z_]+)\}", _default(getter)))
            assert used <= allowed, used - allowed


class TestThePromptSaysWhetherThePlayerIsAManOrAWoman:
    """Only the player's name went in, and the events call the player "they": Codsworth greeted a Nora as "sir",
    before the war and after it. The game sends the player's sex with every conversation."""

    PROMPT = _default(PromptDefinitions.get_fallout4_prompt_config_value)

    def _prompt_for(self, default_context, example_skyrim_player_character, sex: int) -> str:
        example_skyrim_player_character.gender = sex
        default_context.add_or_update_characters([example_skyrim_player_character])
        return default_context.generate_system_message(self.PROMPT, [])

    def test_a_woman_player_is_a_woman(self, default_context, example_skyrim_player_character):
        prompt = self._prompt_for(default_context, example_skyrim_player_character, 1)
        assert "About Dragonborn: Dragonborn is a woman." in prompt

    def test_a_man_player_is_a_man(self, default_context, example_skyrim_player_character):
        prompt = self._prompt_for(default_context, example_skyrim_player_character, 0)
        assert "About Dragonborn: Dragonborn is a man." in prompt

    def test_a_description_follows_it(self, default_context, default_config, example_skyrim_player_character):
        default_config.player_character_description = "Tall, with red hair."
        prompt = self._prompt_for(default_context, example_skyrim_player_character, 1)
        assert "About Dragonborn: Dragonborn is a woman. Tall, with red hair." in prompt
