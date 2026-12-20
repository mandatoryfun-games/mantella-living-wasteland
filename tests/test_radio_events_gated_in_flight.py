"""A radio heard on the pad is not news in the air.

Seated in the aircraft on the pad, the game reported the settlement radio
sixteen metres away. The
"radio nearby has been switched on" line is not one of the game's events
- Context generates it itself when the radio value changes, after
game_manager's airborne filter has already run - so it bypassed the gate
and went out 90 s later with the silence-timeout prompt, mid-flight,
beside the "flying from A to B" line, and a companion discussed the song.
The location-change and screen-change lines take the same side door.

Rule: while the airborne gate is on, Context generates none of its own
radio, screen or location events, and forgets the radio/screen it heard
on the ground - silently, so the next ground poll does not announce a
phantom "switched off, the room is quiet" and a real radio at the
destination is a genuine "switched on".
"""
import inspect

from src.conversation.context import Context
from src.http.communication_constants import communication_constants as comm_consts

# Within the knowledge limit: a set on the pad the
# crew is standing beside, and one at the landing site they step out next to.
RADIO = "station:diamondcity|song:11|dist:100"


def _poll(ctx: Context, radio: str | None, airborne: bool, location="Sanctuary", screen=None):
    values = {}
    if radio is not None:
        values[comm_consts.KEY_CONTEXT_NEARBY_RADIO] = radio
    if screen is not None:
        values[comm_consts.KEY_CONTEXT_NEARBY_SCREEN] = screen
    ctx.update_context(location=location, in_game_time=12, custom_ingame_events=None,
                       weather=None, npcs_nearby=None, custom_context_values=values,
                       config_settings=None, airborne=airborne)


def _events(ctx: Context) -> list[str]:
    ev = ctx.get_context_ingame_events()
    ctx.clear_context_ingame_events()
    return ev


class TestNothingHeardOnTheGroundIsNewsInTheAir:

    def test_a_radio_appearing_while_airborne_is_not_announced(self, default_context: Context):
        _poll(default_context, "", airborne=False)
        _events(default_context)
        _poll(default_context, RADIO, airborne=True)
        assert not [e for e in _events(default_context) if "radio" in e.lower()]

    def test_a_radio_heard_on_the_pad_is_forgotten_silently_at_takeoff(self, default_context: Context):
        _poll(default_context, RADIO, airborne=False)
        _events(default_context)
        _poll(default_context, RADIO, airborne=True)
        _poll(default_context, "", airborne=True)
        assert not [e for e in _events(default_context) if "radio" in e.lower()]
        assert not default_context.get_custom_context_value(comm_consts.KEY_CONTEXT_NEARBY_RADIO)

    def test_a_radio_at_the_destination_is_a_baseline_not_a_switch_on(self, default_context: Context):
        # A set already playing where the aircraft sets down was not switched
        # on by anyone. The first ground reading is a fresh baseline (the
        # prompt's RADIO section still tells the NPC what is playing); a
        # real switch-off there afterwards is still news.
        _poll(default_context, RADIO, airborne=False)          # pad radio
        _poll(default_context, RADIO, airborne=True)           # takeoff
        _poll(default_context, "", airborne=True)              # en route
        _events(default_context)
        _poll(default_context, RADIO, airborne=False, location="Dalton Farm")
        assert not [e for e in _events(default_context) if "radio" in e.lower()]
        _poll(default_context, "", airborne=False, location="Dalton Farm")
        radio = [e for e in _events(default_context) if "radio" in e.lower()]
        assert len(radio) == 1 and "switched off" in radio[0]

    def test_location_and_screen_changes_are_held_too(self, default_context: Context):
        _poll(default_context, "", airborne=False, location="Sanctuary", screen="")
        _events(default_context)
        _poll(default_context, "", airborne=True, location="Commonwealth", screen="kind:screen")
        held = [e for e in _events(default_context)
                if "location is now" in e.lower() or "screen" in e.lower()]
        assert held == []


class TestTheGateIsTheDecidedOne:

    def test_game_manager_passes_its_gate_not_the_raw_flag(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("talk.update_context(")
        call = src[i:src.index(")", i) + 1]
        assert "airborne=gate_airborne" in call

    def test_the_default_keeps_old_callers_working(self):
        sig = inspect.signature(Context.update_context)
        assert sig.parameters["airborne"].default is False

    def test_the_conversation_wrapper_forwards_it(self):
        # game_manager calls Conversation.update_context, not Context's;
        # the first cut added the argument to Context only and every
        # context update in the server would have raised TypeError.
        from src.conversation.conversation import Conversation
        sig = inspect.signature(Conversation.update_context)
        assert sig.parameters["airborne"].default is False
        src = inspect.getsource(Conversation.update_context)
        assert "airborne=airborne" in src
