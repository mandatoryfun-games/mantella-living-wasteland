"""Companions change clothes unasked at the moments a person would.

The rules: inside a settlement they may go casual or take
the armour off; leaving it they put the combat gear back on; the weather
turning while there gets rain gear or something lighter. And never while
in power armour - the frame locks the outfit. The server turns each
transition into one in-game event per companion, naming what in their
pack would fit; the model decides in character and uses [wear: X] /
[remove: armour], or ignores it.

After a flight the landing poll can still count as airborne (the aboard
debounce lags); the flag change was consumed inside the suppressed window
and the companion was never told they had arrived. The watch now keeps its own last unsuppressed state.
"""
import inspect
import pathlib

import pytest
from unittest.mock import MagicMock

from src.http.communication_constants import communication_constants as cc
from src.inventory_context import ARMOUR_KEYWORD, POWER_ARMOUR_NOTE, WEAR_RULE, extract_wear_tokens
from src.outfit_triggers import (COMBAT, CASUAL, RAIN, Companion, OutfitTriggerWatch, candidates,
                                 shared_watch, weather_kind)

PACK = ("weapons:Combat Shotgun|apparel:Vault Suit,Bathrobe,Combat Armor Chest Piece,Fisherman's Hat,"
        "Sequin Dress|aid:Stimpak x3")
RAIN_TEXT = "It is raining."
CLEAR_TEXT = "The weather is clear and pleasant."


def _cait(inv=PACK, pa=False, worn=None):
    return Companion("Cait", inv, pa, worn)


def _watch():
    # hold=0: a place counts on the first poll.
    # The hold itself is tested in tests/test_outfit_plan.py.
    return OutfitTriggerWatch(hold=0.0)


@pytest.fixture(autouse=True)
def _fresh_outfit_state():
    from src import outfit_orders
    outfit_orders.reset_for_tests()
    yield
    outfit_orders.reset_for_tests()


def _poll(watch, *, settle, where="Sanctuary Hills", weather=CLEAR_TEXT, combat=False, airborne=False,
          now=1000.0, companions=None, deterministic=False):
    return watch.observe(in_settlement=settle, weather=weather, in_combat=combat, airborne=airborne,
                         now=now, location=where, companions=[_cait()] if companions is None else companions,
                         deterministic=deterministic)


class TestWhatFits:

    def test_weather_kinds(self):
        assert weather_kind(RAIN_TEXT) == "rain"
        assert weather_kind("A radstorm is blowing through - the air is thick") == "radstorm"
        assert weather_kind(CLEAR_TEXT) == "clear"
        assert weather_kind("The sky is overcast.") == "other"

    def test_candidates_by_kind(self):
        assert candidates(PACK, CASUAL) == ["Bathrobe", "Sequin Dress"]
        assert candidates(PACK, RAIN) == ["Fisherman's Hat"]
        assert candidates(PACK, COMBAT) == ["Combat Armor Chest Piece"]


class TestArrivingAndLeaving:

    def test_arriving_offers_casual_or_armour_off(self):
        w = _watch()
        assert _poll(w, settle=False, where="The Island") == []
        events = _poll(w, settle=True)
        assert len(events) == 1
        e = events[0]
        assert e.startswith("Cait:") and "Sanctuary Hills" in e
        # A bathrobe is nightwear: named only to someone under a roof.
        assert "[remove: armour]" in e and "(you have Sequin Dress)" in e
        # The default is to act: "or stay as you are" was declined every time.
        assert "take your armour off now" in e
        assert "stay as you are" not in e
        assert "reason out loud" in e

    def test_the_first_poll_of_all_inside_a_settlement_counts_as_arriving(self):
        # The watch is shared across conversations; the first thing it ever
        # sees is where the player already is.
        assert len(_poll(_watch(), settle=True)) == 1

    def test_a_second_poll_in_the_same_place_is_not_a_second_arrival(self):
        w = _watch()
        _poll(w, settle=True)
        assert _poll(w, settle=True, now=1005.0) == []

    def test_leaving_asks_for_the_gear_back(self):
        w = _watch()
        _poll(w, settle=True)
        events = _poll(w, settle=False, where="The Island", now=1100.0)
        assert len(events) == 1
        assert "leaving Sanctuary Hills" in events[0] and "open road" in events[0]
        assert "Combat Armor Chest Piece" in events[0]
        assert "Put your travelling gear back on now" in events[0]

    def test_once_per_cooldown_per_companion_and_place(self):
        w = _watch()
        assert _poll(w, settle=True, now=1000.0)
        assert _poll(w, settle=False, where="The Island", now=1010.0)
        assert _poll(w, settle=True, now=1020.0) == []          # the same place, within the cooldown
        assert _poll(w, settle=False, where="The Island", now=1030.0) == []
        assert _poll(w, settle=True, now=1000.0 + w.cooldown + 1)
        # A different settlement inside the window is still an arrival.
        assert _poll(w, settle=True, where="Echo Lake Lumber Mill", now=1000.0 + w.cooldown + 5)


class TestAFlightBetweenSettlements:

    def test_landing_while_the_debounce_still_says_airborne_is_not_lost(self):
        # Visitors Center -> aboard -> airborne polls (settle false, then
        # true at Echo Lake while still 'airborne') -> first quiet poll.
        w = _watch()
        _poll(w, settle=True, where="Visitors Center", now=0.0)
        assert _poll(w, settle=True, where="Visitors Center", airborne=True, now=10.0) == []
        assert _poll(w, settle=False, where="The Island", airborne=True, now=20.0) == []
        assert _poll(w, settle=True, where="Echo Lake Lumber Mill", airborne=True, now=120.0) == []
        events = _poll(w, settle=True, where="Echo Lake Lumber Mill", now=125.0)
        assert len(events) == 1 and "arrived at Echo Lake Lumber Mill" in events[0]

    def test_a_different_settlement_is_an_arrival_even_without_a_gap(self):
        w = _watch()
        _poll(w, settle=True, where="Visitors Center", now=0.0)
        events = _poll(w, settle=True, where="Echo Lake Lumber Mill", now=5.0)
        assert len(events) == 1 and "Echo Lake Lumber Mill" in events[0]

    def test_combat_defers_rather_than_swallows(self):
        w = _watch()
        _poll(w, settle=False, where="The Island", now=0.0)
        assert _poll(w, settle=True, combat=True, now=10.0) == []
        assert len(_poll(w, settle=True, now=20.0)) == 1


class TestWeatherInTheSettlement:

    def _settled(self):
        w = _watch()
        _poll(w, settle=True, now=0.0)
        return w

    def test_rain_starting_offers_rain_gear(self):
        events = _poll(self._settled(), settle=True, weather=RAIN_TEXT, now=700.0)
        assert len(events) == 1 and "raining" in events[0] and "Fisherman's Hat" in events[0]

    def test_a_radstorm_counts_as_weather_to_dress_for(self):
        events = _poll(self._settled(), settle=True, weather="A radstorm is blowing through", now=700.0)
        assert len(events) == 1 and "radstorm" in events[0]

    def test_clearing_offers_something_lighter(self):
        w = self._settled()
        _poll(w, settle=True, weather=RAIN_TEXT, now=700.0)
        events = _poll(w, settle=True, weather=CLEAR_TEXT, now=1400.0)
        assert len(events) == 1 and "cleared" in events[0] and "Sequin Dress" in events[0]

    def test_a_helmet_already_on_means_no_rain_offer(self):
        # Rain gear for the head is offered only if the head slot is free.
        helmeted = _cait(worn="body:Vault Suit|armor:Combat Armor Chest Piece|head:Combat Helmet")
        w = _watch()
        _poll(w, settle=True, now=0.0, companions=[helmeted])
        assert _poll(w, settle=True, weather=RAIN_TEXT, now=700.0, companions=[helmeted]) == []
        # The rain stops, and the next shower finds a bare head.
        _poll(w, settle=True, weather=CLEAR_TEXT, now=1000.0, companions=[helmeted])
        bare = _cait(worn="body:Vault Suit|armor:Combat Armor Chest Piece")
        assert _poll(w, settle=True, weather=RAIN_TEXT, now=1400.0, companions=[bare])

    def test_weather_on_the_road_is_not_a_trigger(self):
        w = _watch()
        _poll(w, settle=False, where="The Island", now=0.0)
        assert _poll(w, settle=False, where="The Island", weather=RAIN_TEXT, now=10.0) == []

    def test_overcast_is_not_a_change_worth_dressing_for(self):
        assert _poll(self._settled(), settle=True, weather="The sky is overcast.", now=700.0) == []


class TestNever:

    def test_not_in_combat_or_aboard(self):
        assert _poll(_watch(), settle=True, combat=True) == []
        assert _poll(_watch(), settle=True, airborne=True) == []

    def test_not_in_power_armour(self):
        assert _poll(_watch(), settle=True, companions=[_cait(pa=True)]) == []

    def test_not_without_a_pack(self):
        assert _poll(_watch(), settle=True, companions=[_cait(inv="")]) == []

    def test_no_flag_at_all_means_nothing_learned(self):
        w = _watch()
        assert _poll(w, settle=None) == []
        assert len(_poll(w, settle=True)) == 1

    def test_the_token_is_dropped_for_a_speaker_in_power_armour(self):
        from src.character_manager import Character
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        # By the worn gear: a frame in the body slot. The game's flag is not
        # consulted (it can read true for an actor wearing nothing).
        from tests.test_power_armor_detection import _character
        speaker = _character(worn="body:Powered Armor Frame AtomCat|armor:Hellfire Torso", flag=False)
        content = SentenceContent(speaker, "Can't. [wear: Bathrobe] I'm sealed in.", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser().modify_sentence_content(content, None, sentence_generation_settings(speaker))
        assert out.text == "Can't. I'm sealed in."
        assert out.actions == []

    def test_the_prompt_says_the_frame_locks_the_outfit(self, default_context):
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, PACK)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, "body:Powered Armor Frame|armor:T-45 Torso")
        out = default_context.get_game_context()
        assert POWER_ARMOUR_NOTE in out
        assert WEAR_RULE not in out

    def test_the_game_side_checks_the_frame_not_the_flag(self):
        psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
               ).read_text(encoding="utf-8", errors="replace")
        body = psc[psc.index("Function EquipByName"):]
        body = body[:body.index("EndFunction")]
        code = "\n".join(l for l in body.splitlines() if not l.strip().startswith(";"))
        # The guard goes through InPowerArmourFrame (body slot, or the frame
        # used as furniture); the flag is asked for the player alone.
        assert "if InPowerArmourFrame(who)" in code
        assert "IsInPowerArmor" not in code


class TestTalkAndTokens:
    """Fixes from a code review."""

    def test_clothes_talk_needs_something_worn(self):
        from src.worn_context import CLOTHES_TALK
        for line in ("let's take off", "I'm worn out", "put the turret on the roof", "power armor station"):
            assert not CLOTHES_TALK.search(line), line
        for line in ("take your coat off", "put on something nice", "what are you wearing", "put it on"):
            assert CLOTHES_TALK.search(line), line

    def test_round_bracket_tokens_are_acted_on(self):
        text, actions = extract_wear_tokens("Fine. (wear: Road Leathers)")
        assert text == "Fine." and actions == [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Road Leathers"}]
        assert extract_wear_tokens("Well  (laughs) fine ") == ("Well  (laughs) fine ", [])


class TestAllArmourOff:

    def test_remove_armour_is_one_action_with_the_keyword(self):
        for said in ("[remove: armour]", "[remove: armor]", "[take off: all my armour]", "[remove: the plates]"):
            _, actions = extract_wear_tokens(said)
            assert actions == [{"identifier": f"{cc.ACTION_NPC_UNEQUIP_PREFIX}{ARMOUR_KEYWORD}"}], said

    def test_wear_armour_puts_every_carried_plate_on(self):
        # The road offer listed five pieces and the model put on exactly
        # those; the chest piece stayed in the pack.
        _, actions = extract_wear_tokens("[wear: armour]")
        assert actions == [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}{ARMOUR_KEYWORD}"}]
        psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
               ).read_text(encoding="utf-8", errors="replace")
        body = psc[psc.index("Function EquipByName"):]
        body = body[:body.index("EndFunction")]
        assert 'if putOn && itemName == "armour"' in body
        assert 'PieceSuffix(pieceName) != "" || IsHelmetName(pieceName)' in body

    def test_the_road_offer_uses_the_shorthand(self):
        w = _watch()
        _poll(w, settle=True)
        events = _poll(w, settle=False, where="The Island", now=1100.0)
        assert "[wear: armour]" in events[0]

    def test_leaving_also_queues_the_re_arm_for_the_caller(self):
        # The model may answer the offer with no token: the road re-arm is
        # deterministic, the event still goes so the companion says a word about it.
        # Planned (src/outfit_plan.rearm): a proper layer
        # from the pack first, then the plates - "all armour" alone knocked
        # a trench coat off and left the plates on a bare body.
        pack = "apparel:Road Leathers,Bathrobe,Combat Armor Chest Piece"
        cait = Companion("Cait", pack, False, "body:Bathrobe")
        w = _watch()
        _poll(w, settle=True, companions=[cait])
        events = _poll(w, settle=False, where="The Island", now=1100.0, companions=[cait], deterministic=True)
        assert w.pending_actions == [("Cait", f"{cc.ACTION_NPC_EQUIP_PREFIX}Road Leathers"),
                                     ("Cait", f"{cc.ACTION_NPC_EQUIP_PREFIX}{ARMOUR_KEYWORD}")]
        # told what she has on, so she writes no token for it as well
        assert "your Road Leathers and all your armour" in events[0] and "write no [wear" in events[0]
        # nothing queued, nothing said, when what she wears is fine and there is no armour
        w2 = _watch(); plain = Companion("Cait", "apparel:Road Leathers", False, "body:Road Leathers")
        _poll(w2, settle=True, companions=[plain])
        assert _poll(w2, settle=False, where="The Island", now=1100.0, companions=[plain], deterministic=True) == []
        assert w2.pending_actions == []

    def test_the_context_queues_it_only_one_on_one(self):
        from src.conversation.context import Context
        src = inspect.getsource(Context.update_context)
        # Deterministic changes need a way to reach ONE actor: addressed
        # orders (scripts v77) or a one-on-one.
        assert "can_act = outfit_orders.supported() or (" in src
        # one NPC in the whole conversation, not one companion
        assert "if not npc.is_player_character) == 1)" in src
        assert "deterministic=can_act" in src
        i = src.index("if watch.pending_actions:")
        block = src[i:i + 1100]
        assert "outfit_orders.file_orders(" in block
        assert "_queue(action)" in block
        assert "watch.pending_actions.clear()" in block

    def test_a_weapon_equip_never_touches_clothing_slots(self):
        # "[wear: Combat Shotgun]" fell through to the clothing branch and
        # took the body outfit off.
        psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
               ).read_text(encoding="utf-8", errors="replace")
        body = psc[psc.index("Function ClearSlotsFor(Actor who, Form item, String itemName)"):]
        body = body[:body.index("EndFunction")]
        code = "\n".join(l for l in body.splitlines() if not l.strip().startswith(";"))
        assert code.index("if !(item as Armor)") < code.index("if IsHelmetName(itemName)")

    def test_a_named_piece_stays_named(self):
        _, actions = extract_wear_tokens("[remove: Combat Armor Chest Piece]")
        assert actions == [{"identifier": f"{cc.ACTION_NPC_UNEQUIP_PREFIX}Combat Armor Chest Piece"}]

    def test_the_game_unequips_the_five_armour_slots(self):
        psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
               ).read_text(encoding="utf-8", errors="replace")
        body = psc[psc.index("Function EquipByName"):]
        body = body[:body.index("EndFunction")]
        body = "\n".join(l for l in body.splitlines() if not l.strip().startswith(";"))
        assert 'itemName == "armour"' in body
        # By form: UnequipItemSlot(11..15) traced success and changed nothing
        # in game; UnequipItem on the worn Armor works.
        assert "UnequipItemSlot" not in body
        assert "Armor plate = GetWornArmorAt(who, slot)" in body
        assert "who.UnequipItem(plate, false, true)" in body

    def test_an_equip_clears_the_slots_it_needs_first(self):
        # "put on Red Dress" traced success and the body stayed "Corset":
        # an NPC's EquipItem fails silently while the slots are taken.
        psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
               ).read_text(encoding="utf-8", errors="replace")
        assert "Function ClearSlotsFor(Actor who, Form item, String itemName)" in psc
        equip = psc[psc.index("Function EquipByName"):]
        equip = equip[:equip.index("EndFunction")]
        assert equip.index("ClearSlotsFor(who, item, itemName)") < equip.index("who.EquipItem(item, false, true)")

    def test_a_dress_over_plates_takes_the_plates_off_first(self):
        # Utility Coveralls replace armour in the shipped table; Vault Suit does not.
        _, actions = extract_wear_tokens("[wear: Utility Coveralls]")
        assert [a["identifier"] for a in actions] == [
            f"{cc.ACTION_NPC_UNEQUIP_PREFIX}{ARMOUR_KEYWORD}", f"{cc.ACTION_NPC_EQUIP_PREFIX}Utility Coveralls"]
        _, actions = extract_wear_tokens("[wear: Vault Suit]")
        assert [a["identifier"] for a in actions] == [f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit"]


class TestWiring:

    def test_the_context_runs_the_shared_watch_each_update(self):
        from src.conversation.context import Context
        src = inspect.getsource(Context.update_context)
        assert "shared_watch().observe(" in src
        assert "KEY_CONTEXT_IS_PLAYER_SETTLEMENT" in src
        assert "_in_frame(npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN))" in src

    def test_a_settlement_arrival_reaches_the_events(self, default_context):
        import src.outfit_triggers as ot
        ot._shared = ot.OutfitTriggerWatch(hold=0.0)   # a fresh shared watch for this test
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, PACK)
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)   # travelling with the player
        default_context.update_context("The Island", 12, [], CLEAR_TEXT, None,
                                       {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: False}, None)
        default_context.update_context("Sanctuary Hills", 12, [], CLEAR_TEXT, None,
                                       {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: True}, None)
        blob = str(getattr(default_context, "_Context__ingame_events", []))
        assert "[remove: armour]" in blob
        ot._shared = None


def test_only_travelling_companions_get_the_arrival_offers():
    # Scripts v63 send the pack for companions at home too; the settlement
    # arrival/leaving offers are for the ones travelling with the player.
    import inspect
    from src.conversation import context
    src = inspect.getsource(context)
    i = src.index("companions = [Companion(")
    assert "if not npc.is_player_character and npc.is_teammate]" in src[i:i + 900]


class TestTheSameSettlementWrittenTwoWays:

    def test_a_change_of_case_is_no_second_arrival(self):
        watch = _watch()
        first = _poll(watch, settle=False, where="", now=1000.0)
        arrived = _poll(watch, settle=True, where="Sanctuary Hills", now=1010.0)
        again = _poll(watch, settle=True, where="Sanctuary hills", now=1020.0)
        assert first == [] and len(arrived) == 1, arrived
        assert again == [], again
