"""Your own vertibird bumping a companion is not an assault.

A companion came to believe the player and the pilot had attacked them, and
not without reason - the events said:

    Personal Vertibird damaged <companion>.   (six times over four seconds)

The vertibird clipped them while manoeuvring. But it is the PLAYER's
vertibird, flown by the player's pilot, and the event reads as a plain
assault with nothing to say it was an accident - so the model drew the
obvious conclusion and held a grudge.

Two problems: the wording implies intent, and six identical reports imply
persistence. Both are fixed here. The event is not dropped - a companion
getting hurt is real news and they should react - it just stops reading as
an attack.
"""
import pytest

from src.flight_events import soften_own_vehicle_damage
from src.event_cooldown import reset_event_cooldowns


@pytest.fixture(autouse=True)
def fresh():
    reset_event_cooldowns()


class TestItStopsReadingAsAnAttack:

    def test_the_vertibird_damaging_a_companion_is_reworded(self):
        out = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready."], now=1000.0)
        assert len(out) == 1
        assert "damaged MacCready" not in out[0]
        assert "MacCready" in out[0]

    def test_it_says_the_vehicle_was_the_cause(self):
        out = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready."], now=1000.0)
        assert "vertibird" in out[0].lower()

    def test_it_says_plainly_that_it_was_an_accident(self):
        out = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready."], now=1000.0)
        assert "accident" in out[0].lower() or "not an attack" in out[0].lower()

    def test_trailing_newlines_from_the_game_are_handled(self):
        out = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready." + chr(10)], now=1000.0)
        assert out and "accident" in out[0].lower()


class TestItStopsRepeating:

    def test_six_bumps_become_one_report(self):
        events = ["Personal Vertibird damaged MacCready."] * 6
        out = soften_own_vehicle_damage(events, now=1000.0)
        assert len(out) == 1, out

    def test_a_later_bump_is_reported_again(self):
        soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready."], now=1000.0)
        later = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready."], now=1000.0 + 600)
        assert len(later) == 1

    def test_a_different_person_is_reported_separately(self):
        out = soften_own_vehicle_damage(
            ["Personal Vertibird damaged MacCready.",
             "Personal Vertibird damaged Piper."], now=1000.0)
        assert len(out) == 2


class TestItLeavesRealCombatAlone:

    @pytest.mark.parametrize("event", [
        "Grim Trapper hit the player with Hunting Rifle.",
        "Venomous Angler hit My Pilot with Unarmed Angler.",
        "The player killed Ruthless Trapper.",
        "MacCready has entered combat with Venomous Angler",
        "Raider damaged MacCready.",
    ])
    def test_an_actual_attack_passes_through(self, event):
        assert soften_own_vehicle_damage([event], now=1000.0) == [event]

    def test_order_is_preserved(self):
        events = ["The player killed Ruthless Trapper.",
                  "Personal Vertibird damaged MacCready.",
                  "MacCready is no longer in combat."]
        out = soften_own_vehicle_damage(events, now=1000.0)
        assert len(out) == 3
        assert out[0] == events[0] and out[2] == events[2]

    def test_nothing_and_junk_are_safe(self):
        assert soften_own_vehicle_damage(None, now=1000.0) == []
        assert soften_own_vehicle_damage([], now=1000.0) == []
        assert soften_own_vehicle_damage([None, ""], now=1000.0) == []


class TestItIsWiredIn:

    def test_the_pipeline_uses_it(self):
        import pathlib
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / "src/game_manager.py").read_text(encoding="utf-8")
        assert "soften_own_vehicle_damage" in source
