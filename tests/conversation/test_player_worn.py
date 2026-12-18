"""NPCs should see what the player is wearing.

buildActorSetting runs for every actor including the player, so the outfit has
been arriving all along - the section just rendered for NPCs only. Turning up in
power armour, a vault suit or nothing at all is the most visible thing about
someone, and NPCs were blind to it."""
from src.http.communication_constants import communication_constants as cc


class TestPlayerOutfitReachesNpcs:

    def test_player_outfit_is_described(self, default_context):
        player = default_context.cached_player_character or \
            default_context.npcs_in_conversation.get_all_characters()[0]
        default_context.seed_cached_player_character(player)
        player.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:Vault 111 Jumpsuit|weapon:10mm Pistol")
        out = default_context.get_game_context()
        assert "Vault 111 Jumpsuit" in out

    def test_it_is_phrased_about_the_player_not_the_npc(self, default_context):
        player = default_context.npcs_in_conversation.get_all_characters()[0]
        default_context.seed_cached_player_character(player)
        player.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:Vault 111 Jumpsuit")
        out = default_context.get_game_context()
        # must not claim the NPC is wearing it
        assert "You are wearing Vault 111 Jumpsuit" not in out

    def test_no_player_outfit_adds_nothing(self, default_context):
        assert "PLAYER IS WEARING" not in default_context.get_game_context()
