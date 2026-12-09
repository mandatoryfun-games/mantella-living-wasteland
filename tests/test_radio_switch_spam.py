"""The radio is not being switched on and off. The player is walking about.

In one settlement, dozens of "radio nearby has been switched on/off" events
arrived in a few hours. The raw value flipped between
"station:diamondcity|song:N|dist:900-1500" and "" every few polls - the
player wandering across the 20 m sweep radius, never touching a set - and
the companions kept remarking on someone switching the radio on and off.

Rules now:
  * an NPC knows a radio only within a few metres of the player (replacing
    the earlier 20 m earshot);
  * "switched off" needs the set to have been within that range and
    to vanish outright; drifting out of range is not news;
  * "switched on" needs the set to appear within range from nothing
    (or the station to change beside you); walking up to one is not news;
  * either event at most once per five minutes.
"""
import inspect

import pytest

from src.radio_context import (RadioSwitchWatch, AUDIBLE_RADIO_DISTANCE, METRE,
                               RADIO_EVENT_COOLDOWN_SECONDS, describe_radio)
from src.conversation.context import Context
from src.http.communication_constants import communication_constants as comm_consts

NEAR = f"station:diamondcity|song:11|dist:{int(1.0 * METRE)}"
FAR = f"station:diamondcity|song:11|dist:{int(14 * METRE)}"
NEAR_FREEDOM = f"station:freedom|dist:{int(1.5 * METRE)}"


class TestKnowledgeStopsAtFiveMetres:

    def test_the_limit(self):
        # Two metres proved too short: a radio in the settlement was never
        # remarked on at all.
        assert 4.9 * METRE < AUDIBLE_RADIO_DISTANCE <= 5.0 * METRE

    def test_six_metres_is_nothing_five_is_known(self):
        assert describe_radio(f"station:diamondcity|song:15|dist:{int(6 * METRE)}") == ""
        assert describe_radio(f"station:diamondcity|song:15|dist:{int(4.9 * METRE)}")

    def test_the_sweep_still_reaches_far_beyond_it(self):
        # The gap between earshot and the 20 m Papyrus sweep is what makes
        # "walked away" distinguishable from "switched off", so it must stay
        # wide. 20 m is the sweep; earshot must be well inside it.
        assert AUDIBLE_RADIO_DISTANCE < 10 * METRE


class TestWalkingAboutIsNotNews:

    def test_out_of_the_sweep_and_back_says_nothing(self):
        w = RadioSwitchWatch()
        assert w.observe(None, FAR, now=0) is None
        assert w.observe(FAR, "", now=10) is None
        assert w.observe("", FAR, now=20) is None
        assert w.observe(FAR, "", now=30) is None

    def test_walking_up_to_a_playing_set_is_not_a_switch_on(self):
        w = RadioSwitchWatch()
        assert w.observe(FAR, NEAR, now=0) is None

    def test_walking_away_from_a_set_is_not_a_switch_off(self):
        w = RadioSwitchWatch()
        assert w.observe(NEAR, FAR, now=0) is None
        assert w.observe(FAR, "", now=10) is None


class TestASetBesideYou:

    def test_off_when_it_vanishes_from_beside_you(self):
        w = RadioSwitchWatch()
        ev = w.observe(NEAR, "", now=0)
        assert ev and "switched off" in ev

    def test_on_when_it_appears_beside_you_from_nothing(self):
        w = RadioSwitchWatch()
        ev = w.observe("", NEAR, now=0)
        assert ev and "switched on" in ev and "Diamond City Radio" in ev

    def test_a_station_change_beside_you_names_the_new_station(self):
        w = RadioSwitchWatch()
        ev = w.observe(NEAR, NEAR_FREEDOM, now=0)
        assert ev and "switched on" in ev and "Radio Freedom" in ev

    def test_the_first_reading_is_a_baseline_not_a_switch_on(self):
        # A set already playing when the conversation starts was not
        # switched on by anyone, and must not spend the cooldown either.
        w = RadioSwitchWatch()
        assert w.observe(None, NEAR, now=0) is None
        assert w.observe(NEAR, "", now=5)

    def test_no_distance_means_an_old_script_and_counts_as_beside_you(self):
        w = RadioSwitchWatch()
        assert "switched on" in w.observe("", "station:diamondcity", now=0)
        assert "switched off" in w.observe("station:diamondcity", "", now=1000)


class TestOncePerFiveMinutes:

    def test_the_cooldown(self):
        assert RADIO_EVENT_COOLDOWN_SECONDS == 300

    def test_a_second_event_inside_the_cooldown_is_dropped(self):
        w = RadioSwitchWatch()
        assert w.observe("", NEAR, now=0)
        assert w.observe(NEAR, "", now=30) is None
        assert w.observe("", NEAR, now=60) is None
        assert w.observe(NEAR, "", now=301)

    def test_a_dropped_flap_does_not_extend_the_cooldown(self):
        w = RadioSwitchWatch()
        assert w.observe("", NEAR, now=0)
        w.observe(NEAR, "", now=200)
        assert w.observe("", NEAR, now=301)


class TestContextUsesTheWatch:

    def _poll(self, ctx, radio, airborne=False):
        ctx.update_context(location="Nuka-World Red Rocket", in_game_time=12, custom_ingame_events=None,
                           weather=None, npcs_nearby=None,
                           custom_context_values={comm_consts.KEY_CONTEXT_NEARBY_RADIO: radio},
                           config_settings=None, airborne=airborne)
        ev = [e for e in ctx.get_context_ingame_events() if "radio" in e.lower()]
        ctx.clear_context_ingame_events()
        return ev

    def test_the_logged_flapping_produces_no_events(self, default_context: Context):
        seq = [FAR, "", "", FAR, FAR, "", FAR, "", "", FAR]
        events = []
        for raw in seq:
            events += self._poll(default_context, raw)
        assert events == []

    def test_a_real_switch_off_beside_the_player_still_arrives(self, default_context: Context):
        self._poll(default_context, NEAR)
        assert any("switched off" in e for e in self._poll(default_context, ""))

    def test_the_inline_station_comparison_is_gone(self):
        src = inspect.getsource(Context.update_context)
        assert "RadioSwitchWatch" in inspect.getsource(Context) or "radio_switch" in src
        assert "def _station(raw)" not in src
