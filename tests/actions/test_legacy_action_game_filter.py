"""Actions belonging to another game must not be offered to the model."""
import pytest

from src.actions.function_manager import FunctionManager


@pytest.fixture
def loaded_actions():
    original = FunctionManager._actions
    FunctionManager._actions = {
        "fo4_only": {
            "identifier": "mantella_fo4_thing", "name": "Fo4Thing", "key": "Fo4Thing",
            "description": "", "prompt": "do it", "allowed_games": ["fallout4", "fallout4vr"],
        },
        "skyrim_only": {
            "identifier": "mantella_npc_castspell", "name": "CastSpell", "key": "CastSpell",
            "description": "", "prompt": "cast it", "allowed_games": ["skyrim", "skyrimvr"],
        },
        "any_game": {
            "identifier": "mantella_npc_follow", "name": "Follow", "key": "Follow",
            "description": "", "prompt": "follow",
        },
        "no_prompt": {
            "identifier": "mantella_tool_only", "name": "ToolOnly", "key": "ToolOnly",
            "description": "", "allowed_games": ["fallout4"],
        },
    }
    yield
    FunctionManager._actions = original


class TestLegacyActionsAreFilteredByGame:
    """The basic list skipped only actions without a prompt, so Fallout 4
    conversations were offered Barter, Brawl, Flee, Teleport and eleven more that
    exist for Skyrim alone. The model called them — barter appears in the log —
    and the game silently ignored a name it has no handler for. Every one of them
    also cost prompt tokens on every single call.
    """

    def test_other_games_are_excluded(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4")]
        assert "CastSpell" not in names

    def test_this_game_is_included(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4")]
        assert "Fo4Thing" in names

    def test_an_action_naming_no_game_suits_all(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4")]
        assert "Follow" in names

    def test_actions_without_a_prompt_are_still_skipped(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4")]
        assert "ToolOnly" not in names

    def test_skyrim_gets_its_own(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("SkyrimVR")]
        assert "CastSpell" in names
        assert "Fo4Thing" not in names

    def test_no_game_given_keeps_everything_with_a_prompt(self, loaded_actions):
        """Callers that do not know the game must not silently lose actions."""
        names = [a.name for a in FunctionManager.get_legacy_actions()]
        assert {"Fo4Thing", "CastSpell", "Follow"} <= set(names)
