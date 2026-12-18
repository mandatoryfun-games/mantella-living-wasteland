"""An NPC changing clothes mid-conversation has to reach the prompt.

The worn string arrives with every poll and is copied onto the character,
but it was never compared, so the prompt kept whatever the NPC had on when
it was last built. The player-state diff (power armour, drawn weapon) has
done this since 2026-09; the participants' own gear did not. A blank worn
string means the actor is not loaded and must not count either way.
"""
from copy import deepcopy

from src.http.communication_constants import communication_constants as cc


def _poll(context, characters, worn_by_name: dict[str, str]):
    """One actor refresh: fresh Character objects, as the game manager builds
    them each poll, carrying the given worn strings."""
    fresh = deepcopy(characters)
    for c in fresh:
        if c.name in worn_by_name:
            c.set_custom_character_value(cc.KEY_ACTOR_WORN, worn_by_name[c.name])
    context.add_or_update_characters(fresh)
    return fresh


class TestAChangeOfClothesRebuilds:

    def test_new_outfit_flags_a_rebuild(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: "body:Vault Suit|weapon:10mm Pistol"})
        default_context.game_context_changed = False
        _poll(default_context, chars, {npc.name: "body:Utility Coveralls|weapon:10mm Pistol"})
        assert default_context.game_context_changed is True

    def test_climbing_out_of_a_suit_flags_a_rebuild(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: "body:Powered Armor Frame|armor:T-45 Torso"})
        default_context.game_context_changed = False
        _poll(default_context, chars, {npc.name: "body:Vault Suit"})
        assert default_context.game_context_changed is True

    def test_first_real_value_after_a_blank_rebuilds(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: ""})
        default_context.game_context_changed = False
        _poll(default_context, chars, {npc.name: "body:Vault Suit"})
        assert default_context.game_context_changed is True

    def test_the_stored_character_carries_the_new_outfit(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: "body:Vault Suit"})
        _poll(default_context, chars, {npc.name: "body:Utility Coveralls"})
        stored = default_context.npcs_in_conversation.get_character_by_name(npc.name)
        assert stored.get_custom_character_value(cc.KEY_ACTOR_WORN) == "body:Utility Coveralls"


class TestNoiseDoesNotRebuild:

    def test_same_outfit_again_does_nothing(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: "body:Vault Suit|weapon:10mm Pistol"})
        default_context.game_context_changed = False
        _poll(default_context, chars, {npc.name: "body:Vault Suit|weapon:10mm Pistol"})
        assert default_context.game_context_changed is False

    def test_a_blank_from_an_unloaded_actor_is_not_undressing(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        _poll(default_context, chars, {npc.name: "body:Vault Suit"})
        default_context.game_context_changed = False
        _poll(default_context, chars, {npc.name: ""})
        assert default_context.game_context_changed is False
