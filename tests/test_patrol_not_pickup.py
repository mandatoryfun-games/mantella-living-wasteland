"""The pilot is sent to patrol over a settlement while the companions and the player stay on the
ground. The takeoff must not go out as "The vertibird you called has taken off and is on its way
here" - a patrol over the player's own spot looked like a pickup to the watch - or a companion on the
ground narrates a flight they are not on. Behaviour, not shape: the watch, the queue, the trackers and the model rule as the game drives
them."""
from src import pending_actions
from src.flight_events import FlightTransition, PickupWatch, SUMMONS_TAKEOFF, ground_line, summons_wording


class TestAPatrolIsNotAPickup:

    def test_patrol_over_the_players_spot(self):
        w = PickupWatch()
        # on the ground at Sanctuary the player says "patrol this area ... go": the order is known
        assert w.observe(False, "", "Sanctuary", order="patrol") is False
        # airborne, FPV's destination marker is the player's own location
        assert w.observe(True, "Sanctuary", "Sanctuary", order="patrol") is False
        assert w.observe(True, "Sanctuary", "Sanctuary", order="patrol") is False
        assert w.observe(False, "", "Sanctuary", order="patrol") is False      # the landing poll

    def test_orbit_and_a_flight_to_here_are_not_pickups_either(self):
        for order in ("orbit", "fly_to", "home", "land"):
            w = PickupWatch()
            assert w.observe(True, "Sanctuary", "Sanctuary", order=order) is False, order

    def test_a_pickup_order_and_a_summons_without_an_order_still_are(self):
        w = PickupWatch()
        assert w.observe(True, "Goodneighbor", "Goodneighbor", order="pickup") is True
        assert w.observe(False, "", "Goodneighbor", order="pickup") is True
        w = PickupWatch()                                   # the smoke grenade: no Mantella order
        assert w.observe(True, "Goodneighbor", "Goodneighbor", order=None) is True

    def test_the_order_is_learned_at_takeoff_and_forgotten_on_landing(self):
        w = PickupWatch()
        assert w.observe(True, "Sanctuary", "Sanctuary", order="patrol") is False
        # a later poll with no order in the queue does not turn the same flight into a pickup
        assert w.observe(True, "Sanctuary", "Sanctuary", order=None) is False
        w.observe(False, "", "Sanctuary", order=None)
        # the next flight, unordered, is a summons again
        assert w.observe(True, "Sanctuary", "Sanctuary", order=None) is True

    def test_the_takeoff_line_for_a_patrol_is_not_the_summons_line(self):
        t = FlightTransition(takeoff="T", landed="L")
        w = PickupWatch()
        t.observe(False)
        line = t.observe(True)
        pickup = w.observe(True, "Sanctuary", "Sanctuary", order="patrol")
        assert summons_wording(line, t, pickup) == "T"
        assert summons_wording(line, t, True) == SUMMONS_TAKEOFF


class TestTheQueueRemembersTheOrder:

    def setup_method(self):
        pending_actions.take_pending_actions()
        pending_actions.clear_flight_order()

    def test_patrol_then_land(self):
        pending_actions.queue_action("mantella_fpv_cmd:patrol")
        assert pending_actions.last_flight_order() == "patrol"
        pending_actions.queue_action("mantella_fpv_fly_to_Sanctuary")
        assert pending_actions.last_flight_order() == "fly_to"
        pending_actions.queue_action("mantella_fpv_cmd:pickup")
        assert pending_actions.last_flight_order() == "pickup"
        pending_actions.queue_action("mantella_npc_vision")           # not a flight order
        assert pending_actions.last_flight_order() == "pickup"
        pending_actions.clear_flight_order()
        assert pending_actions.last_flight_order() is None
        assert [a["identifier"] for a in pending_actions.take_pending_actions()][:1] == ["mantella_fpv_cmd:patrol"]


class TestWhatTheGroundHears:

    def test_the_ground_line_says_nobody_here_is_flying(self):
        line = ground_line(3, "Sanctuary")
        for must in ("so is everyone in this conversation", "Nobody here is aboard it", "over the radio",
                     "not flying, patrolling, landing or touching down"):
            assert must in line

    def test_the_unmanned_takeoff_and_landing_say_who_was_aboard(self, default_game_manager):
        t = default_game_manager._GameStateManager__unmanned_flight_transition
        assert "only the pilot aboard" in t.TAKEOFF and "still on the ground" in t.TAKEOFF
        assert "Nobody here was aboard it" in t.LANDED


class TestThePilotModelIsThePilots:

    def _people(self):
        class P:
            def __init__(self, name, game_name="", teammate=False):
                self.name, self.game_name, self.is_teammate = name, game_name, teammate
                self.is_player_character = False
                self.is_in_combat = False
                self.custom_character_values = None

            def get_custom_character_value(self, key):
                return None

        class Chars:
            def __init__(self, people):
                self._p = people

            def get_all_characters(self):
                return list(self._p)

        reyes = P("Pilot Reyes", game_name="My Pilot")
        deacon = P("Deacon", teammate=True)
        piper = P("Piper", teammate=True)
        return reyes, deacon, piper, Chars([reyes, deacon, piper])

    def test_deacon_answering_with_the_pilot_present_is_a_group_reply(self, monkeypatch):
        from src import model_table
        monkeypatch.setattr(model_table, "_load", lambda: {"pilot": {"model": "p"}, "group": {"model": "g"},
                                                          "dialogue": {"model": "d"}})
        reyes, deacon, piper, chars = self._people()
        assert model_table.spoken_task(deacon, chars)[0] == "group"
        assert model_table.spoken_task(reyes, chars)[0] == "pilot"
