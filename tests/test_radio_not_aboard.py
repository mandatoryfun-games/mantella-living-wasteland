"""A radio contact never inherits the player's vertibird journey.

A companion on the radio, standing in a settlement, was summarised as
having been aboard the vertibird with the player. The player was airborne when the call opened, and the
player-global "you are aboard the vertibird flying to X" framing was
injected into her radio prompt as the scene. She adopted it as her own.

The aboard/flight framing describes the PLAYER and anyone physically on the
bird. A radio contact is, by definition, somewhere else - so on a radio
call the airborne gate must not fire, whatever the player's own state.
"""
import inspect

from src.game_manager import GameStateManager


class TestTheAirborneGateExemptsRadioCalls:

    def test_the_gate_checks_radio_call_state(self):
        src = inspect.getsource(GameStateManager)
        block = src[src.index("is_flying or aboard"):]
        block = block[:block.index("# A companion's approval")]
        assert "radio_call_active" in block, \
            "the airborne gate does not exempt radio calls - a radio " \
            "contact can still inherit the player's flight (Piper, 2026-09-03)"

    def test_the_exemption_is_on_the_gate_condition_not_after(self):
        # It must prevent the journey framing being built, not clean it up
        # afterwards.
        src = inspect.getsource(GameStateManager)
        gate = src[src.index("is_flying or aboard"):]
        gate_line = gate[:gate.index(":")]
        assert "radio_call_active" in gate_line or "not self.__radio_call_active" in gate_line
