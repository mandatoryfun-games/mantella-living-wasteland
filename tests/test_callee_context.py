"""The far end of a handset call is somewhere else.

A callee's prompt read "You are at <player's location> ... trust this over
anything your memories suggest" while their contact entry named another
place. The game now reports where the callee IS, and
the prompt describes that instead of the player's surroundings.
"""
from src.callee_context import (parse_callee_state, callee_location, describe_callee,
                                normalise_for_regen)
from src.conversation.context import Context
from src.http.communication_constants import communication_constants as comm_consts
from src.radio_contacts import CALLEE_LAST_SEEN_KEY

AT_FARM = "name:MacCready|at:Dalton Farm|near:Dalton Farm|ws:The Island|km:2.3"
ON_ROAD = "name:Cait|travel:1|from:Sanctuary Hills|near:Concord|eta:14|left:75"
ARRIVED = "name:Cait|arrived:1"


class TestParsing:

    def test_fields(self):
        f = parse_callee_state(AT_FARM)
        assert f["at"] == "Dalton Farm" and f["ws"] == "The Island" and f["km"] == "2.3"

    def test_empty_and_junk(self):
        assert parse_callee_state("") == {}
        assert parse_callee_state(None) == {}
        assert parse_callee_state("garbage") == {}


class TestLocationPlaceholder:

    def test_stationary_uses_their_location(self):
        assert callee_location(AT_FARM) == "Dalton Farm"

    def test_travelling_names_the_road(self):
        assert callee_location(ON_ROAD) == "on the road near Concord"

    def test_arrived(self):
        assert "arrived" in callee_location(ARRIVED)

    def test_no_report_falls_back_to_the_last_sighting(self):
        assert callee_location("", fallback="Egret Tours Marina") == "Egret Tours Marina"

    def test_nothing_known_never_borrows_the_players_location(self):
        assert "away from the player" in callee_location("")


class TestDescription:

    def test_stationary(self):
        text = describe_callee(AT_FARM)
        assert "You are at Dalton Farm" in text
        assert "The Island" in text
        assert "2.3 km" in text
        assert "not the player's" in text

    def test_travelling_reads_the_road(self):
        text = describe_callee(ON_ROAD)
        assert "from Sanctuary Hills" in text
        assert "near Concord" in text
        assert "14 minutes" in text and "75%" in text

    def test_arrived_says_to_hang_up(self):
        assert "hang up" in describe_callee(ARRIVED)

    def test_fallback_sighting_only(self):
        assert "You are at Egret Tours Marina" in describe_callee("", fallback_location="Egret Tours Marina")

    def test_nothing(self):
        assert describe_callee("") == ""


class TestRegenFolding:

    def test_distance_ticks_do_not_count(self):
        a = "name:Cait|at:Sanctuary|near:Sanctuary|ws:Commonwealth|km:1.2"
        b = "name:Cait|at:Sanctuary|near:Sanctuary|ws:Commonwealth|km:1.4"
        assert normalise_for_regen(a) == normalise_for_regen(b)

    def test_a_whole_kilometre_counts(self):
        a = "name:Cait|at:Sanctuary|km:1.2"
        b = "name:Cait|at:Sanctuary|km:2.9"
        assert normalise_for_regen(a) != normalise_for_regen(b)

    def test_travel_stages_count(self):
        a = ON_ROAD
        b = ON_ROAD.replace("left:75", "left:50").replace("near:Concord", "near:Lexington")
        assert normalise_for_regen(a) != normalise_for_regen(b)


def _poll(ctx: Context, values: dict, location="Sanctuary"):
    ctx.update_context(location=location, in_game_time=16, custom_ingame_events=None,
                       weather="clear", npcs_nearby=None, custom_context_values=values,
                       config_settings=None)


PLAYER_SIDE = {
    comm_consts.KEY_CONTEXT_LOCATION_TYPE: "type:settlement|name:Sanctuary",
    comm_consts.KEY_CONTEXT_DANGER: "level:high|enemies:3",
    comm_consts.KEY_CONTEXT_SETTLEMENT: "name:Sanctuary|population:27|beds:31|food:36|water:31|defense:115|power:103|happiness:84",
    comm_consts.KEY_CONTEXT_NEARBY_NPCS: "Piper|Cait",
    comm_consts.KEY_CONTEXT_PLAYER_STATE: "health:80|weapon_drawn:1",
}


class TestTheCallPromptIsTheCalleesWorld:

    def test_face_to_face_still_gets_the_players_world(self, default_context: Context):
        _poll(default_context, dict(PLAYER_SIDE))
        text = default_context.get_game_context()
        assert "=== SETTLEMENT ===" in text
        assert "=== WHERE YOU ARE ===" not in text

    def test_on_a_call_the_players_sections_are_gone(self, default_context: Context):
        values = dict(PLAYER_SIDE)
        values[comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL] = True
        values[comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE] = AT_FARM
        _poll(default_context, values)
        text = default_context.get_game_context()
        for gone in ("=== SETTLEMENT ===", "=== NEARBY NPCS ===", "=== PLAYER STATE ===",
                     "Danger:", "Location:", "27 residents"):
            assert gone not in text, gone
        assert "=== WHERE YOU ARE ===" in text
        assert "You are at Dalton Farm" in text
        # Time of day is the one thing both ends share.
        assert "Time:" in text

    def test_on_a_call_with_no_report_the_sighting_stands_in(self, default_context: Context):
        values = {comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True}
        for c in default_context.get_characters_excluding_player().get_all_characters():
            c.set_custom_character_value(CALLEE_LAST_SEEN_KEY, "Egret Tours Marina")
        _poll(default_context, values)
        text = default_context.get_game_context()
        assert "You are at Egret Tours Marina" in text

    def test_the_travel_report_reaches_the_prompt(self, default_context: Context):
        values = {comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True,
                  comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: ON_ROAD}
        _poll(default_context, values)
        text = default_context.get_game_context()
        assert "on your way" in text and "near Concord" in text

    def test_a_travel_stage_change_rebuilds_the_prompt_a_distance_tick_does_not(self, default_context: Context):
        base = {comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True}
        _poll(default_context, dict(base, **{comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE:
                                             "name:Cait|at:Sanctuary|km:1.2"}))
        default_context.game_context_changed = False
        _poll(default_context, dict(base, **{comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE:
                                             "name:Cait|at:Sanctuary|km:1.3"}))
        assert not default_context.game_context_changed
        _poll(default_context, dict(base, **{comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: ON_ROAD}))
        assert default_context.game_context_changed
