"""Companions know what they carry, and can change clothes on it.

Without this only worn gear was sent. The game scans companions'
inventories (once a minute at most) and sends a grouped, capped
list; the prompt shows it after the worn line; and the NPC can put on or
take off anything on it with a bracketed token in its own line, which the
server turns into an equip action the game matches by name. Clothing is
tagged with whether armour fits over it (biped slots 41-45), because a full
outfit knocks the plates off and the NPC should know that before choosing.
"""
import inspect
import json
import pathlib
import re
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from src.http.communication_constants import communication_constants as cc
from src.inventory_context import (WEAR_RULE, clothing_slots, describe_inventory,
                                   extract_wear_tokens, inventory_names, parse_inventory)

RAW = ("weapons:Combat Shotgun,10mm Pistol|apparel:Vault Suit,Utility Coveralls,Combat Armor Chest Piece"
       "|aid:Stimpak x4,RadAway x2|ammo:Shotgun Shell x120|notable:Bottlecap x312")

REPO = pathlib.Path(__file__).resolve().parent.parent


class TestTheWire:

    def test_groups_names_and_counts(self):
        inv = parse_inventory(RAW)
        assert inv["weapons"] == [("Combat Shotgun", 1), ("10mm Pistol", 1)]
        assert inv["aid"] == [("Stimpak", 4), ("RadAway", 2)]
        assert inv["notable"] == [("Bottlecap", 312)]

    def test_empty_and_junk(self):
        assert parse_inventory("") == {}
        assert parse_inventory(None) == {}
        assert parse_inventory("nonsense") == {}

    def test_names_only_for_change_detection(self):
        a = inventory_names("aid:Stimpak x4|ammo:Shotgun Shell x120")
        b = inventory_names("aid:Stimpak x1|ammo:Shotgun Shell x80")
        assert a == b
        assert inventory_names("aid:Stimpak x1|ammo:Shotgun Shell x80|weapons:Pipe Pistol") != a


class TestTheDescription:

    def test_second_person_for_one_npc(self):
        text = describe_inventory(RAW, slots={})
        assert text.startswith("You are carrying:")
        assert "aid and food: Stimpak x4, RadAway x2" in text
        assert "weapons: Combat Shotgun, 10mm Pistol" in text

    def test_third_person_in_a_group(self):
        assert describe_inventory(RAW, subject="Cait", slots={}).startswith("Cait is carrying:")

    def test_clothing_is_tagged_with_the_slot_rule(self):
        slots = {"utility coveralls": "replaces armour", "vault suit": "armour fits over",
                 "combat armor chest piece": "armour piece: chest"}
        text = describe_inventory(RAW, slots=slots)
        assert "Utility Coveralls (replaces armour)" in text
        assert "Vault Suit (armour fits over)" in text
        assert "Combat Armor Chest Piece (armour piece: chest)" in text
        # weapons are never tagged
        assert "Combat Shotgun (" not in text

    def test_nothing_known_is_empty(self):
        assert describe_inventory("") == ""
        assert describe_inventory(None) == ""


class TestTheWearToken:

    def test_wear_becomes_an_equip_action_and_leaves_the_speech(self):
        text, actions = extract_wear_tokens("Fine, the coveralls it is. [wear: Utility Coveralls] Happy now?")
        assert text == "Fine, the coveralls it is. Happy now?"
        # Coveralls replace armour, so the plates come off ahead of them.
        assert actions == [{"identifier": f"{cc.ACTION_NPC_UNEQUIP_PREFIX}armour"},
                           {"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Utility Coveralls"}]

    def test_junk_armour_records_are_not_clothes(self):
        # Non-clothing armour records (a mod's plug, a vertibird seat ring) must
        # not take the clothing slots and push real clothes off the list.
        inv = parse_inventory("apparel:Plug - Mini Nuke,Vertibird Passenger Standing Right Ring,Gray Knit Cap,Red Dress")
        assert [n for n, _ in inv["apparel"]] == ["Gray Knit Cap", "Red Dress"]

    def test_remove_and_synonyms(self):
        _, actions = extract_wear_tokens("[remove: Combat Helmet] [put on: Vault Suit] [take off: Gas Mask]")
        assert [a["identifier"] for a in actions] == [
            f"{cc.ACTION_NPC_UNEQUIP_PREFIX}Combat Helmet",
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit",
            f"{cc.ACTION_NPC_UNEQUIP_PREFIX}Gas Mask"]

    def test_a_copied_list_entry_still_names_the_item(self):
        # The list reads "Vault Suit (armour fits over)" and "Stimpak x4".
        _, actions = extract_wear_tokens("[wear: Vault Suit (armour fits over)] [wear: Gas Mask x2]")
        assert [a["identifier"] for a in actions] == [
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit", f"{cc.ACTION_NPC_EQUIP_PREFIX}Gas Mask"]

    def test_the_accumulator_lifts_the_token_before_cutting(self):
        # ":" is a cut indicator, so left in the stream "[wear: Vault Suit]"
        # became the fragments "[wear:" and "Vault Suit]", spoken aloud.
        from src.llm.output.sentence_accumulator import sentence_accumulator
        lifted = []
        acc = sentence_accumulator([".", "?", ":"], on_token=lifted.append)
        for chunk in ("Sure. [wear: Vau", "lt Suit] Bet", "ter?"):
            acc.accumulate(chunk)
        acc.end_of_stream()         # a terminator at the very end waits for the stream's end
        out = []
        while acc.has_next_sentence():
            out.append(acc.get_next_sentence().strip())
        assert out == ["Sure.", "Better?"]
        assert lifted == ["[wear: Vault Suit]"]

    def test_a_trailing_token_with_no_full_stop_is_not_lost(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        lifted = []
        acc = sentence_accumulator([".", ":"], on_token=lifted.append)
        acc.accumulate("Give me a second. [remove: armour]")
        assert lifted == ["[remove: armour]"]

    def test_a_vocalisation_tag_is_not_a_token_and_passes_through(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        lifted = []
        acc = sentence_accumulator([".", ":"], on_token=lifted.append)
        acc.accumulate("Ha [lau"); acc.accumulate("gh] you wish.")
        acc.end_of_stream()
        assert acc.has_next_sentence()
        assert "you wish." in acc.get_next_sentence()
        assert lifted == []

    def test_an_open_bracket_that_never_closes_is_released(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        acc = sentence_accumulator(["."], on_token=lambda t: None)
        acc.accumulate("Look [at that thing over there, it is enormous and it is coming this way.")
        acc.end_of_stream()         # held up to HOLD_MAX characters, released as text when the stream ends
        assert acc.has_next_sentence()
        assert "it is enormous and it is coming this way." in acc.get_next_sentence()

    def test_the_parser_attaches_lifted_tokens_to_the_next_line(self):
        from src.character_manager import Character
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        speaker = MagicMock(spec=Character); speaker.name = "Cait"; speaker.is_in_power_armor = False
        settings = sentence_generation_settings(speaker)
        settings.wear_tokens = ["[wear: Vault Suit]"]
        content = SentenceContent(speaker, "Better?", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser().modify_sentence_content(content, None, settings)
        assert out.text == "Better?"
        assert out.actions == [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit"}]
        assert settings.wear_tokens == []

    def test_armour_on_a_bare_body_gets_a_base_layer_first(self):
        # A chest piece over a full outfit knocks the outfit off; without a
        # base layer the plates would go on a bare body.
        from src.inventory_context import underlayer_for, with_underlayer
        slots = {"red dress": "no chest or left leg or right leg armour over it",
                 "corset": "armour fits over", "vault suit": "armour fits over"}
        pack = "apparel:Red Dress,Corset,Combat Armor Chest Piece,Vault Suit"
        assert underlayer_for("body:Red Dress", pack, slots) == "Corset"
        assert underlayer_for("body:", pack, slots) == "Corset"
        assert underlayer_for("body:Corset", pack, slots) is None      # already fine
        actions = [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Chest Piece"}]
        assert [a["identifier"] for a in with_underlayer(actions, "body:Red Dress", pack, slots)] == [
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Corset", f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Chest Piece"]
        # a garment named earlier in the same reply already is the layer
        actions = [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit"},
                   {"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Chest Piece"}]
        assert len(with_underlayer(actions, "body:Red Dress", pack, slots)) == 2

    def test_no_outfit_changes_aboard_the_vertibird(self):
        # An EquipItem on a seated actor pops them out of the furniture,
        # e.g. out of an aircraft seat.
        from src.character_manager import Character
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        speaker = MagicMock(spec=Character); speaker.name = "Cait"; speaker.is_in_power_armor = False
        content = SentenceContent(speaker, "Fine. [remove: armour] Happy?", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser(blocked_reason="aboard the vertibird").modify_sentence_content(
            content, None, sentence_generation_settings(speaker))
        assert out.text == "Fine. Happy?"
        assert out.actions == []

    def test_a_comma_list_in_one_token_is_several_items(self):
        # "[wear: Combat Armor Chest Piece, Combat Armor Helmet, ...]" was one
        # name that matched nothing. Names never carry a
        # comma - the game side replaces them - so a comma separates items.
        _, actions = extract_wear_tokens("[wear: Combat Armor Chest Piece, Combat Armor Helmet, Combat Armor Left Leg]")
        assert [a["identifier"] for a in actions] == [
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Chest Piece",
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Helmet",
            f"{cc.ACTION_NPC_EQUIP_PREFIX}Combat Armor Left Leg"]

    def test_plain_speech_is_untouched(self):
        assert extract_wear_tokens("I'd wear the dress if you asked nicely.") == \
            ("I'd wear the dress if you asked nicely.", [])
        assert extract_wear_tokens("[laugh] not that.") == ("[laugh] not that.", [])

    def test_the_parser_is_in_the_chain_after_the_keyword_actions(self):
        from src import output_manager
        src = inspect.getsource(output_manager.ChatManager)
        assert src.index("actions_parser(actions)") < src.index("wear_parser(")

    def test_the_parser_strips_and_attaches(self):
        from src.character_manager import Character
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        speaker = MagicMock(spec=Character); speaker.name = "Cait"
        content = SentenceContent(speaker, "Right. [wear: Vault Suit] Better?", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser().modify_sentence_content(content, None, sentence_generation_settings(speaker))
        assert out.text == "Right. Better?"
        assert out.actions == [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit"}]


class TestThePromptSection:

    def _npc(self, context):
        return context.get_characters_excluding_player().get_all_characters()[0]

    def test_a_companion_with_a_pack_gets_the_section_and_the_rule(self, default_context):
        self._npc(default_context).set_custom_character_value(cc.KEY_ACTOR_INVENTORY, RAW)
        out = default_context.get_game_context()
        assert "=== WHAT YOU ARE CARRYING ===" in out
        assert "Stimpak x4" in out
        assert "[wear: exact item name]" in out
        assert WEAR_RULE in out

    def test_no_data_no_section(self, default_context):
        assert "CARRYING" not in default_context.get_game_context()

    def test_group_uses_names(self, default_context, example_characters_multi_npc):
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        npcs = default_context.get_characters_excluding_player().get_all_characters()
        assert len(npcs) > 1
        for npc in npcs:
            npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "aid:Stimpak x2")
        out = default_context.get_game_context()
        assert "You are carrying" not in out
        for npc in npcs:
            assert f"{npc.prompt_name} is carrying:" in out


class TestAChangedPackRebuildsThePrompt:

    def _poll(self, context, chars, name, raw):
        fresh = deepcopy(chars)
        for c in fresh:
            if c.name == name:
                c.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, raw)
        context.add_or_update_characters(fresh)

    def test_a_new_item_rebuilds(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        self._poll(default_context, chars, npc.name, "aid:Stimpak x4")
        default_context.game_context_changed = False
        self._poll(default_context, chars, npc.name, "aid:Stimpak x4|apparel:Vault Suit")
        assert default_context.game_context_changed is True

    def test_a_count_ticking_does_not(self, default_context, example_characters_multi_npc):
        chars = example_characters_multi_npc.get_all_characters()
        npc = next(c for c in chars if not c.is_player_character)
        self._poll(default_context, chars, npc.name, "aid:Stimpak x4|ammo:10mm Round x80")
        default_context.game_context_changed = False
        self._poll(default_context, chars, npc.name, "aid:Stimpak x3|ammo:10mm Round x62")
        assert default_context.game_context_changed is False


class TestTheGameSide:

    @staticmethod
    def _psc(name: str) -> str:
        return (REPO / "papyrus" / name).read_text(encoding="utf-8", errors="replace")

    def test_the_constants_agree(self):
        consts = self._psc("MantellaConstants.psc")
        assert f'KEY_ACTOR_INVENTORY = "{cc.KEY_ACTOR_INVENTORY}"' in consts
        assert f'ACTION_NPC_EQUIP_PREFIX = "{cc.ACTION_NPC_EQUIP_PREFIX}"' in consts
        assert f'ACTION_NPC_UNEQUIP_PREFIX = "{cc.ACTION_NPC_UNEQUIP_PREFIX}"' in consts

    def test_the_prefixes_are_stripped_by_their_real_length(self):
        conv = self._psc("MantellaConversation.psc")
        assert f"StringErase(actionIdentifier, 0, {len(cc.ACTION_NPC_EQUIP_PREFIX)}), true)" in conv
        assert f"StringErase(actionIdentifier, 0, {len(cc.ACTION_NPC_UNEQUIP_PREFIX)}), false)" in conv

    def test_companions_are_scanned_following_or_not_and_never_the_player(self):
        # v63: a companion who is not the current follower could not change
        # clothes - the pack went to the current follower only.
        conv = self._psc("MantellaConversation.psc")
        k = conv.index("if actorToBuildCustomValuesFor != playerRef && IsCompanionCharacter(actorToBuildCustomValuesFor)")
        assert "mConsts.KEY_ACTOR_INVENTORY" in conv[k:k + 250], "inventory must go to companion characters, inside custom values"
        fn = conv[conv.index("bool Function IsCompanionCharacter(Actor who)"):]
        fn = fn[:fn.index("EndFunction")]
        assert "IsPlayerTeammate()" in fn and "0x000A1B85" in fn

    def test_the_scan_is_cached_and_capped_per_group(self):
        conv = self._psc("MantellaConversation.psc")
        # Event-driven: the actor's own item events mark
        # the cache stale; the timer is only a backstop for a missed event.
        assert "INVENTORY_RESCAN_SECONDS = 900.0" in conv
        assert 'RegisterForRemoteEvent(who, "OnItemAdded")' in conv
        assert 'RegisterForRemoteEvent(who, "OnItemRemoved")' in conv
        assert "Event ObjectReference.OnItemAdded(ObjectReference akSender" in conv
        assert "Event ObjectReference.OnItemRemoved(ObjectReference akSender" in conv
        assert "_invAt[i] >= 0.0 &&" in conv            # a stale mark forces the rescan
        # Per group, not in total: a pack-mule whose first thirty forms are
        # ammo and aid must still report its clothes.
        assert "INVENTORY_MAX_PER_GROUP = 10" in conv
        assert "INVENTORY_MAX_APPAREL = 15" in conv
        assert "if nApparel < INVENTORY_MAX_APPAREL" in conv
        # Equipping changes what is ON, not what is carried: no rescan.
        equip = conv[conv.index("Function EquipByName"):]
        equip = equip[:equip.index("EndFunction")]
        assert "ForgetInventory(" not in equip

    def test_the_cache_does_not_survive_a_reload_as_fresh(self):
        # Real time restarts at 0 each launch while the scan time lives in
        # the save: a negative age must read as stale.
        conv = self._psc("MantellaConversation.psc")
        assert "(now - _invAt[i]) >= 0.0 && (now - _invAt[i]) < INVENTORY_RESCAN_SECONDS" in conv

    def test_names_are_wire_safe(self):
        conv = self._psc("MantellaConversation.psc")
        body = conv[conv.index("String Function AppendEntry"):conv.index("String Function AppendGroup")]
        assert "SanitiseForWire(itemName)" in body and '","' in body


class TestTheSlotTable:

    def test_the_shipped_table_tags_known_clothes(self):
        table = clothing_slots(REPO / "data" / "Fallout4" / "clothing_slots.json")
        assert table["utility coveralls"] == "replaces armour"
        assert table["road leathers"] == "armour fits over"
        assert table["vault 111 jumpsuit"] == "armour fits over"
        assert any(v.startswith("no ") for v in table.values()), "partial outfits exist in the load order"
        assert "combat shotgun" not in table

    def test_runtime_names_resolve(self):
        # The game reports instance names the table cannot hold ("Combat
        # Armor Chest Piece" is assembled at runtime from a base called
        # "Epic"); pieces go by suffix, prefixed clothing by containment.
        from src.inventory_context import slot_tag
        table = {"vault suit": "armour fits over", "utility coveralls": "replaces armour", "epic": "armour piece"}
        assert slot_tag("Combat Armor Chest Piece", table) == "armour piece"
        assert slot_tag("Sturdy Leather Left Leg", table) == "armour piece"
        assert slot_tag("Assassin's Vault Suit", table) == "armour fits over"
        assert slot_tag("Vault Suit", table) == "armour fits over"
        assert slot_tag("Combat Shotgun", table) == ""
        assert slot_tag("Epic Sandwich", table) == ""   # fragments never match by containment

    def test_a_missing_table_is_empty_not_fatal(self, tmp_path):
        assert clothing_slots(tmp_path / "nope.json") == {}

    @pytest.mark.private_files
    def test_the_generator_tags_from_slot_masks(self):
        from tools.build_clothing_slots import tag_for
        assert tag_for({33, 36, 37}) == "armour fits over"
        assert tag_for({33, 41, 42, 43, 44, 45}) == "replaces armour"
        assert tag_for({33, 44, 45}) == "no left leg or right leg armour over it"
        assert tag_for({41}) == "armour piece: chest"
        assert tag_for({46}) is None


class TestTokensLeaveNoPunctuationBehind:

    def test_a_list_of_tokens_does_not_leave_commas_to_be_spoken(self):
        # Lifting a comma-separated run of tokens must not leave ", , , ," to be spoken.
        from src.llm.output.sentence_accumulator import sentence_accumulator
        lifted = []
        acc = sentence_accumulator([".", ":"], on_token=lifted.append)
        acc.accumulate("Bloody hell, alright, [wear: Combat Armor Helmet], [wear: Combat Armor Right Leg], "
                       "[wear: Combat Armor Left Leg], now I'm geared up and ready for a fight.")
        acc.end_of_stream()
        assert acc.has_next_sentence()
        assert acc.get_next_sentence().strip() == "Bloody hell, alright, now I'm geared up and ready for a fight."
        assert lifted == ["[wear: Combat Armor Helmet]", "[wear: Combat Armor Right Leg]", "[wear: Combat Armor Left Leg]"]

    def test_a_token_in_the_middle_of_a_sentence_keeps_the_sentence(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        acc = sentence_accumulator(["."], on_token=lambda t: None)
        acc.accumulate("Right [wear: Vault Suit] better.")
        acc.end_of_stream()
        assert acc.has_next_sentence()
        assert acc.get_next_sentence().strip() == "Right better."


class TestWhoTheAircraftGateRefuses:
    """While a called vertibird flies to the player, a companion standing on
    the ground beside the player must not be refused an outfit change
    ("Outfit change ignored: aboard the vertibird"). Only the seated are refused: everyone when the player
    is aboard, the pilot whenever the bird is in the air."""

    def _manager(self, aboard: bool, airborne: bool):
        from src.output_manager import ChatManager
        m = ChatManager.__new__(ChatManager)
        m.set_player_aboard(aboard)
        m.set_vertibird_airborne(airborne)
        return m

    def _speaker(self, name):
        from src.character_manager import Character
        s = MagicMock(spec=Character); s.name = name
        return s

    def test_a_companion_on_the_ground_is_not_refused_while_the_bird_flies_to_the_player(self):
        m = self._manager(aboard=False, airborne=True)
        assert m.outfit_changes_blocked(self._speaker("Cait")) is None

    def test_the_pilot_is_refused_while_the_bird_is_in_the_air(self):
        m = self._manager(aboard=False, airborne=True)
        assert m.outfit_changes_blocked(self._speaker("Pilot Reyes")) == "the pilot is flying"

    def test_everyone_is_refused_while_the_player_is_aboard(self):
        m = self._manager(aboard=True, airborne=True)
        assert m.outfit_changes_blocked(self._speaker("Cait")) == "aboard the vertibird"
        assert m.outfit_changes_blocked() == "aboard the vertibird"

    def test_the_parser_asks_the_gate_about_the_speaker(self):
        from src.character_manager import Character
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        asked = []
        def gate(speaker):
            asked.append(speaker.name)
            return "the pilot is flying" if speaker.name.startswith("Pilot ") else None
        cait = MagicMock(spec=Character); cait.name = "Cait"; cait.is_in_power_armor = False
        cait.get_custom_character_value = MagicMock(return_value=None)
        content = SentenceContent(cait, "Fine. [wear: Combat Armor Helmet] Happy?", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser(blocked_for=gate).modify_sentence_content(content, None, sentence_generation_settings(cait))
        assert asked == ["Cait"]
        assert [a["identifier"] for a in out.actions] == ["mantella_npc_equip:Combat Armor Helmet"]
        pilot = MagicMock(spec=Character); pilot.name = "Pilot Reyes"; pilot.is_in_power_armor = False
        pilot.get_custom_character_value = MagicMock(return_value=None)
        content = SentenceContent(pilot, "Fine. [wear: Combat Armor Helmet] Happy?", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser(blocked_for=gate).modify_sentence_content(content, None, sentence_generation_settings(pilot))
        assert out.actions == []


class TestTheHistoryKeepsTheTokens:
    """When the history held only the spoken text (tokens lifted, commas left
    behind), the model later copied that shape: a run of commas, no token,
    nothing put on. The tokens the line carried go
    back into the history so the model keeps writing them."""

    def _message(self, text, actions, multi=False):
        from src.character_manager import Character
        from src.llm.messages import AssistantMessage
        from src.llm.sentence import Sentence
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        cait = MagicMock(spec=Character); cait.name = "Cait"
        content = SentenceContent(cait, text, SentenceTypeEnum.SPEECH, actions=actions)
        sentence = MagicMock(spec=Sentence); sentence.content = content
        msg = AssistantMessage()
        msg.is_multi_npc_message = multi
        msg.add_sentence(sentence)
        return msg

    def test_equip_and_unequip_actions_render_as_tokens(self):
        msg = self._message("Time to gear up again, bloody hell, feels like we're in for a fight.",
                            [{"identifier": "mantella_npc_equip:Combat Armor Helmet"},
                             {"identifier": "mantella_npc_unequip:Red Dress"}])
        assert msg.get_formatted_content() == (
            "Time to gear up again, bloody hell, feels like we're in for a fight. "
            "[wear: Combat Armor Helmet] [remove: Red Dress]")

    def test_other_actions_are_not_rendered(self):
        msg = self._message("Right behind you.", [{"identifier": "mantella_npc_follow"}, "mantella_npc_stay"])
        assert msg.get_formatted_content() == "Right behind you."


class TestTheSummariserNeverSeesTheTokens:
    """The history now carries [wear: X] again; the memory prompt reads
    brackets as in-game events, so a memory could end up half about armour
    going on and off, which is not worth summarising."""

    def test_tokens_and_their_commas_are_gone(self):
        from src.remember.summaries import without_outfit_tokens
        text = ("Cait: Time to gear up again, bloody hell, [wear: Combat Armor Helmet], "
                "[wear: Combat Armor Left Leg], feels like we're in for a fight. [remove: Red Dress]\n"
                "Sebastian: [The vertibird you called has landed here.] Yes, we are")
        out = without_outfit_tokens(text)
        assert "[wear" not in out and "[remove" not in out
        assert "bloody hell, feels like we're in for a fight." in out
        assert "[The vertibird you called has landed here.]" in out


class TestTheGameSideEndsAfterAKill:
    """An NPC killed mid-conversation: the silence
    poll's no-op reply was read before the end reply, nothing polled on,
    the quest stayed running and the next talk said "already in a
    conversation" until ended by hand (scripts v60)."""

    def test_a_reply_after_end_conversation_keeps_polling_for_the_end_reply(self):
        src = (REPO / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8", errors="replace")
        i = src.index("function OnHttpReplyReceived")
        block = src[i:i + 3400]          # the function grew by the load-check hand-on and the reply number
        assert "if _hasBeenStopped && replyType != mConsts.KEY_REPLYTYPE_ENDCONVERSATION" in block
        assert block.index("SetPolling()") < block.index("ContinueConversation(typedDictionaryHandle)")


class TestTheGameSideTellsFPVTheExit:
    """(scripts v61) FPV can miss the player's exit in VR; companions then
    stay aboard and the landed aircraft refuses boarding. Mantella hands its own get-up event to FPV's exit routine."""

    def test_the_get_up_from_a_landed_aircraft_reaches_player_has_exited(self):
        src = (REPO / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8", errors="replace")
        i = src.index("Function NotePlayerSeat(")
        block = src[i:src.index("EndFunction", i)]
        assert "TellFPVPlayerExited(birdActor)" in block
        assert block.index("stood up mid-air") < block.index("TellFPVPlayerExited(birdActor)")
        fn = src[src.index("Function TellFPVPlayerExited("):]
        fn = fn[:fn.index("EndFunction")]
        assert "GetFlyingState() != 0" in fn
        assert 'CallFunction("Player_Has_Exited"' in fn
