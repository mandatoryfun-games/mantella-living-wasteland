"""Each NPC is told what they themselves have on.

Sent per actor, so in a group everyone knows their own outfit rather than
sharing one description."""
from src.http.communication_constants import communication_constants as cc


class TestWornReachesTheContext:

    def _npc(self, context):
        return context.get_characters_excluding_player().get_all_characters()[0]

    def test_worn_section_appears_for_the_npc(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:Vault Suit|weapon:10mm Pistol")
        out = default_context.get_game_context()
        assert "Vault Suit" in out and "10mm Pistol" in out

    def test_power_armor_is_reported_plainly(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, "power_armor:1")
        out = default_context.get_game_context().lower()
        assert "power armor" in out

    def test_nothing_worn_says_so(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:")
        assert "nothing at all" in default_context.get_game_context().lower()

    def test_absent_data_adds_no_section(self, default_context):
        assert "WORN" not in default_context.get_game_context()
