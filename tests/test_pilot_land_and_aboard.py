"""A pilot circling under fire with no ammo must still take the order to land.

Replays real-world phrasings of pilot orders through the order matcher and the land shortcut, and checks
that the prompt says who is aboard the vertibird and who is on the ground.
"""
import pytest
from src import flight_command as fc
from src.flight_events import aboard_line, KEY_ACTOR_ABOARD
from src.http.communication_constants import communication_constants as cc


@pytest.fixture(autouse=True)
def _pilots_in_the_conversation():
    """The server names the pilot(s) from the conversation before reading an order; these lines address them."""
    from src import flight_command
    flight_command.set_pilot_names(["Pilot Reyes", "Pilot Kessler"])
    yield
    flight_command.set_pilot_names([])


class TestTheLinesFromTheFight:

    def test_every_land_line_is_the_land_order(self):
        for said in ("Pilot Reyes, land. You're out of ammunition.",
                     "Pilot Reyes, land the Vertibird here, land.",
                     "Land now!", "Land", "Land.", "Land, the Vertibird.", "F***ing Land!"):
            d = fc.resolve_order(said)
            assert d is not None and d.plugin == "land", said

    def test_the_misheard_name_still_names_the_pilot(self):
        # speech-to-text may mishear the pilot's name
        d = fc.resolve_order("All right, Pilot Reys, patrol this position", named=False)
        assert d is not None and d.plugin == "patrol"

    def test_talk_about_landing_is_still_no_order(self):
        for said in ("The land here is cursed", "We should land somewhere quiet later and talk about it"):
            assert fc.resolve_order(said) is None, said


class TestRealPilotPhrasings:
    """Pilot orders phrased in ways the matcher once missed or refused."""

    def test_unload_the_cargo_however_it_is_said(self):
        for said in ("Pilot Reyes, fly home and unload the cargo.",
                     "Go home and unload the cargo",
                     "Reyes, unload the cargo", "Head home and unload the loot", "Unload everything"):
            d = fc.resolve_order(said)
            assert d is not None and d.plugin == "home_unload", said

    def test_and_come_back(self):
        for said in ("Reyes, unload the cargo and come back", "Fly home and unload the cargo then come back",
                     "Unload and come back"):
            d = fc.resolve_order(said)
            assert d is not None and d.plugin == "unload_return", said
        assert fc.resolve_order("Patrol and come back") is None

    def test_hover_is_patrol(self):
        for said in ("hover here", "Reyes, hover over this spot", "Hover."):
            d = fc.resolve_order(said)
            assert d is not None and d.plugin == "patrol", said

    def test_talk_about_cargo_is_no_order(self):
        # (review) "unload it" is said about a gun as often as about the hold
        for said in ("We should unload the cargo later", "Deacon, unload your stuff", "What cargo do we have",
                     "Unload it", "unload"):
            assert fc.resolve_order(said) is None, said

    def test_manual(self):
        for said in ("Put it into Manual", "Switching to manual", "Let me fly", "Give me the controls"):
            assert fc.asks_for_manual(said), said
        for said in ("Land now", "The manuals are in the bunker", "Fly us home"):
            assert not fc.asks_for_manual(said), said


class TestOrdersWithoutTheReadback:
    """An order to the pilot goes at once. Held for a read-back, the player never thought to say "go" after
    giving it: "Control the area, Pilot" was read back, the pilot said "say the word", and it expired."""

    @pytest.mark.parametrize("said", ["Land now!", "Pilot, fly home", "Pilot, control the area"])
    def test_every_order_goes_at_once(self, said):
        order = fc.resolve_order(said)
        for airborne in (True, False):
            for aboard in (True, False):
                assert fc.goes_without_readback(order, aircraft_airborne=airborne, player_aboard=aboard), said

    def test_a_flight_to_a_place_keeps_its_readback(self):
        assert not fc.goes_without_readback(fc.Destination("Sanctuary Hills", "settlement"), True, False)
        assert not fc.goes_without_readback(None, True, False)


class TestWhoIsAboard:

    def test_the_line(self):
        line = aboard_line(True, False, ["Pilot Reyes"], ["Deacon", "Cait"])
        assert "The vertibird is in the air." in line
        assert "Aboard it: Pilot Reyes." in line
        assert "Not aboard, on the ground: the player, Deacon, Cait." in line
        assert "Nobody says the aircraft took off, landed or touched down" in line
        assert aboard_line(False, False, [], ["Deacon"]) == ""

    def test_the_prompt_carries_it(self, default_context, example_characters_multi_npc):
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        a, b = default_context.get_characters_excluding_player().get_all_characters()[:2]
        a.set_custom_character_value(KEY_ACTOR_ABOARD, True)
        b.set_custom_character_value(KEY_ACTOR_ABOARD, False)
        default_context._Context__custom_context_values = {cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: True}
        out = default_context.get_game_context()
        assert "=== WHO IS ABOARD ===" in out
        assert f"Aboard it: {a.prompt_name or a.name}." in out
        assert f"the player, {b.prompt_name or b.name}" in out


class TestEmptyGunsStayOnTheGround:
    """With no gun ammunition FPV does not lift off; the pilot must not claim to be flying."""

    def test_a_flight_or_take_off_order_is_told_it_stays_down(self):
        sanctuary = fc.Destination("Sanctuary Hills", "settlement")
        for d in (sanctuary, fc.resolve_order("Reyes, orbit us"), fc.resolve_order("Pilot Reyes, patrol this area")):
            text = fc.empty_guns_event(d, gun_ammo=0, airborne=False, ammo_type="5mm Round")
            assert text and "does not lift off" in text and "5mm Round" in text, d

    def test_loaded_airborne_or_landing_is_not_affected(self):
        sanctuary = fc.Destination("Sanctuary Hills", "settlement")
        assert fc.empty_guns_event(sanctuary, gun_ammo=26, airborne=False) is None
        assert fc.empty_guns_event(sanctuary, gun_ammo=0, airborne=True) is None
        assert fc.empty_guns_event(fc.resolve_order("Land"), gun_ammo=0, airborne=False) is None
        assert fc.empty_guns_event(sanctuary, gun_ammo=None, airborne=False) is None

    def test_the_chart_says_she_will_not_take_off(self):
        from src.pilot_chart import describe_chart
        out = describe_chart("fuel:80|gunammo:0|gunammotype:5mm Round|hull:100|state:0|home:Sanctuary Hills|dest:")
        assert "will not take off" in out and "5mm Round" in out
