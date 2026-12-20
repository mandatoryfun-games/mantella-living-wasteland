"""Fixes from a code review: each bug, as it would have happened."""
import pytest
from src import flight_command as fc
from src import outfit_orders
from src.flight_events import KEY_ACTOR_ABOARD, ground_line
from src.http.communication_constants import communication_constants as cc
from src.location_settle import LocationSettle, SETTLE_SECONDS
from src.power_armour_command import Companion, spoken_move, spoken_stay_follow, ENTER, EXIT, STAY


@pytest.fixture(autouse=True)
def _pilots_in_the_conversation():
    """The server names the pilot(s) from the conversation before reading an order; these lines address them."""
    from src import flight_command
    flight_command.set_pilot_names(["Pilot Reyes", "Pilot Kessler"])
    yield
    flight_command.set_pilot_names([])

PIPER = Companion("Piper", "00002F1F", sealed_in=False, frame_near=True)
SEALED = Companion("Piper", "00002F1F", sealed_in=True, frame_near=False)
DEACON = Companion("Deacon", "00050976", False, False)
REYES = Companion("Pilot Reyes", "FF000123", False, False, is_pilot=True)


class TestPowerArmourWordsAreWords:
    def test_pa_needs_to_be_a_word(self):
        for said in ("Let's go in the park", "Put your pack on", "Put on the pants", "Get in the pantry"):
            assert spoken_move(said, [PIPER]) == [], said
        for said in ("Get out of the path", "Leave the party", "Leave the past behind", "Get out of the pass"):
            assert spoken_move(said, [SEALED]) == [], said
        assert spoken_move("Piper, get in the PA", [PIPER]) == [(PIPER, ENTER)]
        assert spoken_move("Get out of your PA", [SEALED]) == [(SEALED, EXIT)]


class TestAnOrderToSomeoneElse:
    def test_the_pilots_order_does_not_move_the_companion(self):
        assert spoken_stay_follow("Reyes, follow me", [PIPER, REYES]) == []
        assert spoken_stay_follow("Pilot Reyes, wait here", [PIPER, REYES]) == []

    def test_someone_not_here(self):
        assert spoken_stay_follow("Dogmeat, stay here", [PIPER]) == []

    def test_stay_behind_me_is_keep_close(self):
        assert spoken_stay_follow("Stay behind me", [PIPER]) == []

    def test_still_an_order_to_whoever_is_named(self):
        assert spoken_stay_follow("Alright Piper, wait here", [PIPER, DEACON, REYES]) == [(PIPER, STAY)]


class TestNoInAnotherSentence:
    def test_no_order(self):
        for said in ("Land? No, don't land!", "Land here? Not a chance.", "Go home. Not yet.", "Patrol? No."):
            assert fc.resolve_order(said) is None, said
        assert fc.resolve_order("Pilot Reyes, land. You're out of ammunition.").plugin == "land"
        assert fc.resolve_order("Stop fighting!").plugin == "stop_combat"

    def test_take_control_of_the_area_is_not_manual(self):
        assert not fc.asks_for_manual("Take control of the area")
        assert fc.asks_for_manual("Put it into manual")


class TestOnTheGroundIsNotAboard:
    def test_the_ground_line_does_not_put_the_player_aboard(self, default_context, example_characters_multi_npc):
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        a, b = default_context.get_characters_excluding_player().get_all_characters()[:2]
        a.set_custom_character_value(KEY_ACTOR_ABOARD, True)
        b.set_custom_character_value(KEY_ACTOR_ABOARD, False)
        default_context._Context__custom_context_values = {
            cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: True,
            cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE: ground_line(2, "Sanctuary Hills")}
        out = default_context.get_game_context()
        assert f"Aboard it: {a.prompt_name or a.name}." in out
        assert "Aboard it: the player" not in out


class TestTheSameOrderOnce:
    def setup_method(self):
        outfit_orders.reset_for_tests()
        outfit_orders.set_supported(True)

    def teardown_method(self):
        outfit_orders.reset_for_tests()

    def test_the_models_tag_after_a_spoken_order_is_not_sent_again(self):
        ident = cc.ACTION_NPC_MOVE_PREFIX + "stay"
        assert outfit_orders.file_orders("00002F1F", [ident], "Piper", spoken=True)
        sent = outfit_orders.take_orders()                       # the game took it
        outfit_orders.file_orders("00002F1F", [ident], "Piper")  # the model's [stay] in the reply
        assert sent == [(0x2F1F, ident)] and outfit_orders.take_orders() == []

    def test_a_different_order_still_goes(self):
        outfit_orders.file_orders("00002F1F", [cc.ACTION_NPC_MOVE_PREFIX + "stay"], "Piper", spoken=True)
        outfit_orders.take_orders()
        outfit_orders.file_orders("00002F1F", [cc.ACTION_NPC_MOVE_PREFIX + "follow"], "Piper")
        assert len(outfit_orders.take_orders()) == 1


class TestQualifiedPlaces:
    def test_far_harbor_open_ground_is_open_ground(self):
        s = LocationSettle()
        s.observe("Acadia (on the island of Far Harbor, Maine)", 0)
        assert s.observe("The Island (on the island of Far Harbor, Maine)", 1) is None
        assert s.observe("The Island (on the island of Far Harbor, Maine)", 1 + SETTLE_SECONDS) is None   # 45 s, not 20
        ev = s.observe("The Island (on the island of Far Harbor, Maine)", 50)
        assert ev == "The location is now The Island (on the island of Far Harbor, Maine).", ev

    def test_far_harbor_town_is_a_place(self):
        s = LocationSettle()
        s.observe("The Island", 0)
        assert s.observe("Far Harbor", 1) is None
        assert s.observe("Far Harbor", 1 + SETTLE_SECONDS) == "The location is now Far Harbor."
