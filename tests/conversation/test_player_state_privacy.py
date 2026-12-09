"""NPCs must not be told things they could not possibly know.

Caps, character level and exact health/radiation percentages are UI numbers, not
observable facts. Handing them over produces an NPC who knows your bank balance
and can read your health bar - the same class of error as the invented injuries
and the snow: confident statements about things nobody in the world can see."""
from src.http.communication_constants import communication_constants as cc


def _state(context, raw, health=None, rad=None):
    vals = {cc.KEY_CONTEXT_PLAYER_STATE: raw}
    if health is not None:
        vals["mantella_player_health_percent"] = health
    if rad is not None:
        vals["mantella_player_rad_percent"] = rad
    context.update_context(None, None, None, None, None, vals, None)
    return context.get_game_context()


class TestUnknowableNumbersAreNotSent:

    def test_caps_are_not_reported(self, default_context):
        out = _state(default_context, "level:15|weapon:10mm Pistol|caps:1250_moderate")
        assert "1250" not in out and "Caps" not in out

    def test_level_is_not_reported(self, default_context):
        out = _state(default_context, "level:15|weapon:10mm Pistol")
        assert "Level" not in out

    def test_exact_health_percentage_is_not_reported(self, default_context):
        out = _state(default_context, "weapon:10mm Pistol", health=0.79, rad=0.04)
        assert "79" not in out and "Health:" not in out


class TestObservableThingsSurvive:

    def test_equipped_weapon_still_reported(self, default_context):
        out = _state(default_context, "weapon:10mm Pistol|weapon_drawn")
        assert "10mm Pistol" in out

    def test_power_armor_still_reported(self, default_context):
        out = _state(default_context, "weapon:10mm Pistol|power_armor")
        assert "Power Armor" in out

    def test_sneaking_still_reported(self, default_context):
        out = _state(default_context, "weapon:10mm Pistol|sneaking")
        assert "Sneaking" in out
