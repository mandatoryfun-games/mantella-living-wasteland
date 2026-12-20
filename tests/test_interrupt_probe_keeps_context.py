"""The TTS-interrupt probe is not an observation and must not touch state.

continue_conversation, while an NPC line is being spoken, checks for player
input by calling player_input with {"mantella_context": {}, ...}. That probe
carries no context - and __update_context read every field it did not carry
as "changed to None/False": the stored custom values were wiped, power armour
and airborne were pushed False, the aboard debounce counted a landing, and
the next REAL poll then saw settlement None->X (prompt regen) and station
""->"diamondcity" ("The radio nearby has been switched on"). During a radio
call the previous batch of ground events leaked to the callee unfiltered.

Rule: an empty context with no actors is a probe. Return before reading
anything. A populated context is a poll and is processed as before.
"""
import inspect
from unittest.mock import MagicMock

import pytest

from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc

# The exact shape continue_conversation sends (src/game_manager.py).
PROBE = {"mantella_context": {}, "mantella_player_input": "",
         "mantella_request_type": "mantella_player_input"}


@pytest.fixture
def rig():
    """A GameStateManager with mocked heavy dependencies and a mock
    conversation installed, so __update_context's effects are observable."""
    mock_game = MagicMock()
    mock_chat_manager = MagicMock()
    mock_config = MagicMock()
    mock_config.game.base_game = "Skyrim"     # skip the FO4 quest lookup
    mock_config.automatic_greeting = True
    mock_config.narration_handling = "use_narrator"
    mock_language_info = {'alpha2': 'en', 'language': 'English', 'hello': 'Hello'}
    gm = GameStateManager(mock_game, mock_chat_manager, mock_config,
                          mock_language_info, MagicMock(),
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    talk = MagicMock()
    gm._GameStateManager__talk = talk
    return gm, mock_chat_manager, talk


def _update(gm, request):
    gm._GameStateManager__update_context(request)


class TestTheProbeIsNotAnObservation:

    def test_the_probe_does_not_update_the_conversation_context(self, rig):
        gm, chat, talk = rig
        _update(gm, PROBE)
        talk.update_context.assert_not_called()

    def test_the_probe_does_not_push_power_armour_off(self, rig):
        gm, chat, talk = rig
        _update(gm, PROBE)
        chat.set_player_in_power_armor.assert_not_called()

    def test_the_probe_does_not_push_airborne_off(self, rig):
        gm, chat, talk = rig
        _update(gm, PROBE)
        chat.set_vertibird_airborne.assert_not_called()

    def test_a_request_with_no_context_key_at_all_is_the_same(self, rig):
        gm, chat, talk = rig
        _update(gm, {"mantella_request_type": "mantella_player_input"})
        talk.update_context.assert_not_called()
        chat.set_vertibird_airborne.assert_not_called()


class TestARealPollStillUpdates:

    def test_a_populated_context_reaches_the_conversation(self, rig):
        gm, chat, talk = rig
        _update(gm, {
            cc.KEY_CONTEXT: {
                cc.KEY_CONTEXT_LOCATION: "Sanctuary Hills",
                cc.KEY_CONTEXT_TIME: 12,
                cc.KEY_CONTEXT_INGAMEEVENTS: [],
                cc.KEY_CONTEXT_CUSTOMVALUES: {
                    cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: False,
                },
            },
        })
        talk.update_context.assert_called_once()
        chat.set_vertibird_airborne.assert_called_once()

    def test_a_context_that_only_carries_events_still_counts(self, rig):
        # Not every poll carries custom values; events alone are an observation.
        gm, chat, talk = rig
        _update(gm, {cc.KEY_CONTEXT: {cc.KEY_CONTEXT_INGAMEEVENTS: ["The player is now in combat!"]}})
        talk.update_context.assert_called_once()


class TestTheCouplingIsDocumented:

    def test_continue_conversation_still_sends_the_empty_context_probe(self):
        # The guard keys off this exact shape. If the probe ever grows a
        # context, the guard must be revisited - fail loudly here.
        src = inspect.getsource(GameStateManager.continue_conversation)
        assert '"mantella_context": {}' in src
