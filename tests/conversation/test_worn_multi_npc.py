"""In a group the prompt is shared, so second person is ambiguous.

One system message serves every NPC in a multi-NPC conversation. Rendering
"<first NPC>: You are wearing a bathrobe" means the second NPC reads a line
addressed to the first as though it described them. Third person for everyone once there is more than one."""
from src.http.communication_constants import communication_constants as cc


class TestGroupUsesThirdPerson:

    def test_group_never_uses_second_person(self, default_context, example_characters_multi_npc):
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        npcs = default_context.get_characters_excluding_player().get_all_characters()
        assert len(npcs) > 1, "need a group for this test to mean anything"
        for i, npc in enumerate(npcs):
            npc.set_custom_character_value(cc.KEY_ACTOR_WORN, f"body:Outfit{i}")
        out = default_context.get_game_context()
        assert "You are wearing" not in out, "second person is ambiguous in a group"
        for npc in npcs:
            assert npc.prompt_name in out

    def test_single_npc_is_still_addressed_directly(self, default_context):
        npcs = default_context.get_characters_excluding_player().get_all_characters()
        if len(npcs) != 1:
            import pytest
            pytest.skip("fixture is not single-NPC")
        npcs[0].set_custom_character_value(cc.KEY_ACTOR_WORN, "body:Vault Suit")
        assert "You are wearing Vault Suit" in default_context.get_game_context()
