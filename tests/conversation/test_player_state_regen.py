"""Getting into power armour has to reach the NPC.

Player state was read when a prompt was built but never compared, so climbing
into or out of power armour left the NPC working from whatever was true when the
prompt was last made. Caps and level change constantly and must NOT churn the
prompt - only the things someone standing there would notice."""
from src.http.communication_constants import communication_constants as cc


def _state(context, s):
    context.update_context(None, None, None, None, None, {cc.KEY_CONTEXT_PLAYER_STATE: s}, None)


class TestMeaningfulChangesRebuild:

    def test_entering_power_armor_rebuilds(self, default_context):
        _state(default_context, "level:15|weapon:10mm Pistol|caps:1250_moderate")
        default_context.game_context_changed = False
        _state(default_context, "level:15|weapon:10mm Pistol|power_armor|caps:1250_moderate")
        assert default_context.game_context_changed is True

    def test_leaving_power_armor_rebuilds(self, default_context):
        _state(default_context, "level:15|power_armor|caps:1250_moderate")
        default_context.game_context_changed = False
        _state(default_context, "level:15|caps:1250_moderate")
        assert default_context.game_context_changed is True

    def test_drawing_a_weapon_rebuilds(self, default_context):
        _state(default_context, "level:15|weapon:10mm Pistol|weapon_holstered")
        default_context.game_context_changed = False
        _state(default_context, "level:15|weapon:10mm Pistol|weapon_drawn")
        assert default_context.game_context_changed is True


class TestNoiseDoesNotRebuild:

    def test_caps_changing_does_not_rebuild(self, default_context):
        _state(default_context, "level:15|weapon:10mm Pistol|caps:1250_moderate")
        default_context.game_context_changed = False
        _state(default_context, "level:15|weapon:10mm Pistol|caps:1387_moderate")
        assert default_context.game_context_changed is False

    def test_level_changing_does_not_rebuild(self, default_context):
        _state(default_context, "level:15|weapon:10mm Pistol")
        default_context.game_context_changed = False
        _state(default_context, "level:16|weapon:10mm Pistol")
        assert default_context.game_context_changed is False
