"""With game actions switched off, only Mantella's own actions survive.

The Papyrus-side action set was written for Skyrim. On Fallout 4 every handler in
TriggerCorrectCustomEvent sits behind an MCM flag (allowActionAggro, allowFollow,
allowActionInventory) that defaults to false, and the mod ships no MCM config to
turn them on, so the NPC emits the keyword and the game does nothing. Switching
them off must not take Mantella's own actions with them: end_conversation, vision
and listen are handled inside Mantella and do work.
"""
import pytest

from src.actions.function_manager import FunctionManager


@pytest.fixture
def loaded_actions():
    original = FunctionManager._actions
    FunctionManager._actions = {
        "papyrus_action": {
            "identifier": "mantella_npc_follow", "name": "Follow", "key": "Follow",
            "description": "", "prompt": "follow me",
        },
        "internal_action": {
            "identifier": "mantella_end_conversation", "name": "EndConversation",
            "key": "EndConversation", "description": "", "prompt": "end it",
            "mantella_internal": True,
        },
        "internal_no_prompt": {
            "identifier": "mantella_internal_tool", "name": "InternalTool",
            "key": "InternalTool", "description": "", "mantella_internal": True,
        },
    }
    yield
    FunctionManager._actions = original


class TestInternalOnlyFilter:
    def test_game_actions_are_dropped(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4", internal_only=True)]
        assert "Follow" not in names

    def test_mantella_own_actions_are_kept(self, loaded_actions):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4", internal_only=True)]
        assert "EndConversation" in names

    def test_the_prompt_rule_still_applies(self, loaded_actions):
        """Internal or not, an action with no prompt has nothing to contribute."""
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4", internal_only=True)]
        assert "InternalTool" not in names

    def test_default_is_unchanged(self, loaded_actions):
        """Omitting the flag must leave existing callers exactly as they were."""
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4")]
        assert {"Follow", "EndConversation"} <= set(names)


class TestAlwaysOffer:
    """A game-side action that must survive the internal-only filter.

    Switching game actions off is right for the Skyrim action set, whose Papyrus
    handlers all sit behind MCM flags that default false. An action with a handler
    that is NOT behind such a flag should still be offered, without turning the
    broken ones back on and without pretending it is handled inside Mantella.
    """

    @pytest.fixture
    def with_always_offer(self):
        original = FunctionManager._actions
        FunctionManager._actions = {
            "papyrus_action": {
                "identifier": "mantella_npc_follow", "name": "Follow", "key": "Follow",
                "description": "", "prompt": "follow me",
            },
            "bow_action": {
                "identifier": "mantella_npc_take_a_bow", "name": "TakeABow",
                "key": "TakeABow", "description": "", "prompt": "bow",
                "always_offer": True,
            },
        }
        yield
        FunctionManager._actions = original

    def test_survives_the_internal_only_filter(self, with_always_offer):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4", internal_only=True)]
        assert "TakeABow" in names

    def test_other_game_actions_are_still_dropped(self, with_always_offer):
        names = [a.name for a in FunctionManager.get_legacy_actions("Fallout4", internal_only=True)]
        assert "Follow" not in names
