"""An action can declare that its keyword is a command, not the start of a line.

The Vision keyword is a request for a screenshot, not dialogue. Left unmarked the
model writes 'Vision:' and then keeps going, and everything after the colon is
sentence-split and spoken as if the NPC had said it.
"""
import pytest

from src.actions.function_manager import FunctionManager


@pytest.fixture
def loaded_actions():
    original = FunctionManager._actions
    FunctionManager._actions = {
        "suppressing": {
            "identifier": "mantella_npc_vision", "name": "Vision", "key": "Vision",
            "description": "", "prompt": "look", "suppress_response": True,
        },
        "talking": {
            "identifier": "mantella_npc_listen", "name": "Listen", "key": "Listen",
            "description": "", "prompt": "listen",
        },
    }
    yield
    FunctionManager._actions = original


def _by_name(name: str):
    return next(a for a in FunctionManager.get_legacy_actions("Fallout4") if a.name == name)


class TestSuppressResponseFlag:
    def test_flag_is_read_from_the_action_file(self, loaded_actions):
        assert _by_name("Vision").suppress_response is True

    def test_default_is_off(self, loaded_actions):
        """An action that says nothing about it keeps speaking, as Listen must."""
        assert _by_name("Listen").suppress_response is False


class TestShippedVisionAction:
    """The action file itself has to carry the flag, or nothing above matters."""

    def test_vision_suppresses_its_response(self):
        import json
        from pathlib import Path
        data = json.loads(Path("data/actions/vision.json").read_text(encoding="utf-8"))
        assert data["suppress_response"] is True

    def test_listen_does_not(self):
        import json
        from pathlib import Path
        data = json.loads(Path("data/actions/listen.json").read_text(encoding="utf-8"))
        assert data.get("suppress_response", False) is False
