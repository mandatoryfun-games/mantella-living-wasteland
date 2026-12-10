"""(scripts v104) [enter power armour] / [exit power armour] / [sit] in a companion's
line: a move with no item. Lifted and stripped like the item tokens, filed to the writer as an
addressed order, and offered in the prompt only when it can be done - a frame only when the
game reports a free one nearby, the way out only when sealed in."""
from copy import deepcopy

import pytest

from src import outfit_orders
from src.http.communication_constants import communication_constants as cc
from src.inventory_context import (extract_wear_tokens, is_item_action, needs_their_feet, move_rule,
                                   KEY_ACTOR_FRAME_NEAR)

ENTER = cc.ACTION_NPC_MOVE_PREFIX + "enter_power_armor"
EXIT = cc.ACTION_NPC_MOVE_PREFIX + "exit_power_armor"
SIT = cc.ACTION_NPC_MOVE_PREFIX + "sit"


class TestTheTokens:

    @pytest.mark.parametrize("text, ident", [
        ("Fine, I'll suit up. [enter power armour]", ENTER),
        ("[Enter Power Armor] On it.", ENTER),
        ("Right. [get into the power armor]", ENTER),
        ("(climb into power armour)", ENTER),
        ("Getting out. [exit power armour]", EXIT),
        ("[get out of the power armor] Finally.", EXIT),
        ("[climb out of my power armour]", EXIT),
        ("My feet are killing me. [sit]", SIT),
        ("[sit down] Ah.", SIT),
        ("[take a seat]", SIT),
    ])
    def test_a_move_becomes_an_order_and_is_not_spoken(self, text, ident):
        cleaned, actions = extract_wear_tokens(text)
        assert [a["identifier"] for a in actions] == [ident]
        low = cleaned.lower()
        assert "[" not in cleaned and "(" not in cleaned and "power" not in low and "seat" not in low and "sit" not in low

    @pytest.mark.parametrize("text", [
        "I'd rather sit this one out.",
        "Let's exit through the back.",
        "That power armour is a wreck.",
        "We enter power armour only when we must.",
        "[looks at the power armor] Hm.",
    ])
    def test_words_in_prose_are_not_tokens(self, text):
        assert extract_wear_tokens(text) == (text, [])

    def test_a_move_and_an_item_in_one_line(self):
        cleaned, actions = extract_wear_tokens("[use: Stimpak] Better. [sit]")
        assert [a["identifier"] for a in actions] == [cc.ACTION_NPC_USE_PREFIX + "Stimpak", SIT]
        assert cleaned == "Better."

    def test_moves_go_the_item_way_and_which_need_standing(self):
        assert all(is_item_action(i) for i in (ENTER, EXIT, SIT))
        assert needs_their_feet(ENTER) and needs_their_feet(SIT)
        assert not needs_their_feet(EXIT)
        assert needs_their_feet(cc.ACTION_NPC_USE_PREFIX + "Beer")
        assert not needs_their_feet(cc.ACTION_NPC_GIVE_PREFIX + "Stimpak")
        assert not needs_their_feet(cc.ACTION_NPC_EQUIP_PREFIX + "Vault Suit")


class TestTheRule:

    def test_what_is_offered(self):
        plain = move_rule(frame_near=False, sealed_in=False)
        assert "[sit]" in plain and "power armour" not in plain
        near = move_rule(frame_near=True, sealed_in=False)
        assert "[enter power armour]" in near and "[exit" not in near
        sealed = move_rule(frame_near=False, sealed_in=True)
        assert "[exit power armour]" in sealed and "[enter" not in sealed
        # one companion sealed in, another with a free frame near: both ways, by name
        both = move_rule(frame_near=True, sealed_in=True, enter_names=["Heather"], exit_names=["Deacon"])
        assert "Deacon, to climb out" in both and "Heather, to climb into" in both
        assert "[exit power armour]" in both and "[enter power armour]" in both
        # a companion in combat armour must not think she is in power armour: pieces are not the suit
        assert "Armour pieces worn over clothes are not power armour" in near and "frame is listed" in both
        for rule in (plain, near, sealed, both):
            assert "never mid-fight" in rule


class TestThePromptOffersWhatCanBeDone:

    @pytest.fixture(autouse=True)
    def _scripts_take_orders(self):
        outfit_orders.set_items_supported(True)
        yield
        outfit_orders.set_items_supported(False)

    def _npc(self, context):
        return context.get_characters_excluding_player().get_all_characters()[0]

    def test_the_game_says_who_is_seated_and_the_player_is_never_called_confused(self):
        line = move_rule(frame_near=False, sealed_in=False, sitting_names=["Heather"], standing_names=["Piper"])
        assert "Heather is sitting" in line and "Piper is standing, not sitting" in line
        assert "never tell them they are confused" in line
        assert "Asked to sit while on your feet, sit" in line
        alone = move_rule(frame_near=False, sealed_in=False, standing_names=["Heather"], you=True)
        assert "You are standing, not sitting" in alone and "Heather" not in alone
        # older scripts send no posture: the rule says nothing about it
        assert "sitting." not in move_rule(frame_near=False, sealed_in=False)

    def test_a_companion_who_stood_up_is_told_so(self, default_context):
        from src.inventory_context import KEY_ACTOR_SITTING
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x4")
        npc.set_custom_character_value(KEY_ACTOR_SITTING, 0)
        out = default_context.get_game_context()
        assert "You are standing, not sitting" in out and "never tell them they are confused" in out
        npc.set_custom_character_value(KEY_ACTOR_SITTING, 3)
        assert "You are sitting" in default_context.get_game_context()

    def test_sitting_is_offered_a_frame_is_not_without_one_near(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x4")
        out = default_context.get_game_context()
        assert "[sit]" in out
        assert "[enter power armour]" not in out and "[exit power armour]" not in out

    def test_a_free_frame_nearby_offers_the_way_in(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x4")
        npc.set_custom_character_value(KEY_ACTOR_FRAME_NEAR, 1)
        out = default_context.get_game_context()
        assert "[enter power armour]" in out and "[exit power armour]" not in out
        # the tag starts the walk to the frame: claiming to be in already was the complaint
        assert "only starts the walk to the frame" in out

    def test_sealed_in_is_offered_the_way_out(self, default_context):
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x4")
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:T-60 Power Armor Frame|power_armor:1")
        npc.set_custom_character_value(KEY_ACTOR_FRAME_NEAR, 1)
        out = default_context.get_game_context()
        assert "[exit power armour]" in out and "[enter power armour]" not in out

    def test_one_sealed_in_does_not_hide_the_others_way_in(self, default_context, example_characters_multi_npc):
        """One companion sealed in must not hide another's way in: the group rule offered only the way
        out, so the other companion had no token to write and claimed to be in already."""
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        sealed, free = default_context.get_characters_excluding_player().get_all_characters()[:2]
        for npc in (sealed, free):
            npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x2")
        sealed.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:T-60 Power Armor Frame|power_armor:1")
        free.set_custom_character_value(KEY_ACTOR_FRAME_NEAR, 1)
        out = default_context.get_game_context()
        assert "[enter power armour]" in out and "[exit power armour]" in out
        assert f"{free.prompt_name}, to climb into" in out
        assert f"{sealed.prompt_name}, to climb out" in out

    def test_older_scripts_get_no_rule(self, default_context):
        outfit_orders.set_items_supported(False)
        npc = self._npc(default_context)
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x4")
        out = default_context.get_game_context()
        assert "CARRYING" in out and "[sit]" not in out

    def test_a_frame_coming_within_reach_rebuilds_the_prompt(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)

        def poll(value):
            fresh = deepcopy(chars)
            for c in fresh:
                if c.name == npc.name:
                    c.set_custom_character_value(KEY_ACTOR_FRAME_NEAR, value)
            default_context.add_or_update_characters(fresh)

        poll(0)
        default_context.game_context_changed = False
        poll(0)
        assert default_context.game_context_changed is False
        poll(1)
        assert default_context.game_context_changed is True


    def test_every_drink_tier_change_survives_the_poll(self, default_context, example_characters_multi_npc):
        """The tier log line indexed a four-name tuple; the fifth tier (out cold, split
        from blind drunk) raised "tuple index out of range" and ended every continue request."""
        from src.inventory_context import KEY_ACTOR_DRINKS, KEY_ACTOR_PASSED_OUT
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)

        def poll(units, passed_out):
            fresh = deepcopy(chars)
            for c in fresh:
                if c.name == npc.name:
                    c.set_custom_character_value(KEY_ACTOR_DRINKS, units)
                    c.set_custom_character_value(KEY_ACTOR_PASSED_OUT, passed_out)
            default_context.add_or_update_characters(fresh)

        poll(0, False)
        for units, down in ((3, False), (6, False), (12, False), (12, True), (1, False)):
            default_context.game_context_changed = False
            poll(units, down)
            assert default_context.game_context_changed is True, (units, down)


FOLLOW = cc.ACTION_NPC_MOVE_PREFIX + "follow"
STAY = cc.ACTION_NPC_MOVE_PREFIX + "stay"


class TestComingAlong:
    """(scripts v105) [follow] / [stay]: companions through the game's Followers script, anyone
    else through MantellaFollow.esp; both ride as orders to the writer."""

    @pytest.mark.parametrize("text, ident", [
        ("Lead the way. [follow]", FOLLOW),
        ("[follow me] Alright.", FOLLOW),
        ("[Follow the player]", FOLLOW),
        ("(come along)", FOLLOW),
        ("I'll stay. [stay]", STAY),
        ("[stay here] Someone has to mind the crops.", STAY),
        ("[stop following]", STAY),
        ("[wait here]", STAY),
    ])
    def test_the_tokens(self, text, ident):
        cleaned, actions = extract_wear_tokens(text)
        assert [a["identifier"] for a in actions] == [ident]
        assert "[" not in cleaned and "(" not in cleaned

    @pytest.mark.parametrize("text", ["Follow me, I know a way.", "You should stay here.", "I'll follow your lead."])
    def test_prose_is_not_a_token(self, text):
        assert extract_wear_tokens(text) == (text, [])

    def test_neither_needs_their_feet(self):
        # a seated settler can be asked along: the package stands them up
        assert is_item_action(FOLLOW) and is_item_action(STAY)
        assert not needs_their_feet(FOLLOW) and not needs_their_feet(STAY)


class TestTheComingAlongSection:

    @pytest.fixture(autouse=True)
    def _scripts_take_orders(self):
        outfit_orders.set_items_supported(True)
        yield
        outfit_orders.set_items_supported(False)

    def test_with_the_follow_plugin_everyone_is_offered_it(self, default_context):
        default_context.update_context(None, None, None, None, None, {"mantella_follow_ok": True}, None)
        out = default_context.get_game_context()
        assert "=== COMING ALONG ===" in out and "[follow]" in out and "[stay]" in out

    def test_without_it_only_a_companion_is(self, default_context):
        default_context.update_context(None, None, None, None, None, {"mantella_follow_ok": False}, None)
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, False)
        assert "COMING ALONG" not in default_context.get_game_context()
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)
        assert "COMING ALONG" in default_context.get_game_context()

    def test_older_scripts_get_nothing(self, default_context):
        outfit_orders.set_items_supported(False)
        default_context.update_context(None, None, None, None, None, {"mantella_follow_ok": True}, None)
        assert "COMING ALONG" not in default_context.get_game_context()


class TestDrink:
    """(scripts v105) units by the bottle, less one a game hour, three tiers in the prompt."""

    def test_the_tiers(self):
        from src.inventory_context import drunk_tier, drunk_line
        assert drunk_tier(0) == 0 and drunk_tier(1.9) == 0
        assert drunk_tier(2) == 1 and drunk_tier(4.9) == 1
        assert drunk_tier(5) == 2 and drunk_tier(7.9) == 2
        # 9+ awake is blind drunk; out cold is only what the game reports
        # 8 = two bottles of spirits
        assert drunk_tier(8) == 3 and drunk_tier(0, passed_out=True) == 4 and drunk_tier(12, passed_out=False) == 3
        assert drunk_tier("junk") == 0 and drunk_tier(None) == 0
        assert drunk_line(1) == ""
        assert drunk_line(3).startswith("You are tipsy")
        assert drunk_line(6, subject="Cait").startswith("Cait is drunk")
        # as the game shows them: sitting slumped on the ground, a few mumbled words at most
        down = drunk_line(2, passed_out=1, subject="Deacon")
        assert down.startswith("Deacon is slumped on the ground") and "a few slurred, mumbled words at most" in down
        assert "never getting up, drinking or doing anything" in down
        # blind drunk but awake keeps talking, and still knows the drinks they carry
        blind = drunk_line(11.8, subject="Deacon")
        assert blind.startswith("Deacon is blind drunk") and "out cold" not in blind and "three dots" not in blind
        assert "they carry" in blind and "answer from it" in blind
        # the voice reads "zzz....." aloud, and dots are no speech at all: a groan it can say
        from src.output_manager import is_no_line
        out = drunk_line(2, passed_out=1)
        assert "Ugh." in out and "zzz" not in out.lower() and "..." not in out
        assert not is_no_line("Ugh.") and not is_no_line("Mmph.")

    def test_the_line_rides_with_the_pack(self, default_context):
        from src.inventory_context import KEY_ACTOR_DRINKS
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Beer x3")
        npc.set_custom_character_value(KEY_ACTOR_DRINKS, 6.5)
        out = default_context.get_game_context()
        assert "You are drunk" in out and "=== WHAT YOU ARE CARRYING ===" in out

    def test_a_change_of_tier_rebuilds_the_prompt(self, default_context, example_characters_multi_npc):
        from src.inventory_context import KEY_ACTOR_DRINKS
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)

        def poll(units):
            fresh = deepcopy(chars)
            for c in fresh:
                if c.name == npc.name:
                    c.set_custom_character_value(KEY_ACTOR_DRINKS, units)
            default_context.add_or_update_characters(fresh)

        poll(1.0)
        default_context.game_context_changed = False
        poll(1.5)
        assert default_context.game_context_changed is False      # still sober: nothing to rebuild
        poll(2.5)
        assert default_context.game_context_changed is True


class TestHowTheyAreWithoutAPack:
    """The drink and posture lines were written only for an NPC whose game sent an inventory pack: anyone
    else out cold was never told so, and answered in full sentences."""

    def test_out_cold_with_no_pack(self, default_context, example_characters_pc_to_npc):
        from src.inventory_context import KEY_ACTOR_DRINKS, KEY_ACTOR_PASSED_OUT, KEY_ACTOR_SITTING
        chars = deepcopy(example_characters_pc_to_npc.get_all_characters())
        npc = next(c for c in chars if not c.is_player_character)
        npc.set_custom_character_value(KEY_ACTOR_DRINKS, 10)
        npc.set_custom_character_value(KEY_ACTOR_PASSED_OUT, 1)
        npc.set_custom_character_value(KEY_ACTOR_SITTING, 0)
        default_context.add_or_update_characters(chars)
        text = default_context.get_game_context()
        assert "barely conscious" in text, text[-1500:]
        assert "WHAT YOU ARE CARRYING" not in text
