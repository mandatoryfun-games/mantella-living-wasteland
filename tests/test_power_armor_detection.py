"""Power-armour detection must come from WORN GEAR, not IsInPowerArmor().

Both failure directions were measured in game:
  - A companion in a trench coat reported the flag true and false hundreds
    of times each in a single session (the known FRIK power-armour state
    flicker). PA radio comms fired on a false positive.
  - A companion sitting in a "Powered Armor Frame AtomCat" wearing Hellfire
    plate reported false on every payload, so comms never fired for
    someone genuinely sealed in a helmet.

The worn string is built from actually-equipped items and was correct in
both cases, so it is authoritative. The flag stays as a fallback for when
worn data is missing entirely.
"""
import re
from src.character_manager import Character
from src.games.equipment import Equipment
from src.http.communication_constants import communication_constants as comm_consts


def _character(worn=None, flag=None):
    custom = {}
    if worn is not None:
        custom[comm_consts.KEY_ACTOR_WORN] = worn
    if flag is not None:
        custom[comm_consts.KEY_ACTOR_INPOWERARMOR] = flag
    return Character(
        base_id="0", ref_id="0", name="Test", gender=0,
        race="[Race <HumanRace (00013746)>]", is_player_character=False,
        bio="", is_in_combat=False, is_enemy=False, relationship_rank=0,
        is_generic_npc=False, ingame_voice_model="", tts_voice_model="",
        csv_in_game_voice_model="", advanced_voice_model="",
        voice_accent="", voice_language="",
        equipment=Equipment({}), custom_character_values=custom)


class TestWornIsAuthoritative:

    def test_npc_in_a_frame_is_detected_despite_a_false_flag(self):
        # Hellfire plate on an Atom Cats frame, flag false.
        c = _character(
            worn="body:Powered Armor Frame AtomCat|armor:Hellfire Torso,"
                 "Hellfire Left Arm|weapon:Heavy Incinerator",
            flag=False)
        assert c.is_in_power_armor is True

    def test_vanilla_frame_naming_is_detected(self):
        assert _character(worn="body:Power Armor Frame|weapon:Minigun",
                          flag=False).is_in_power_armor is True

    def test_player_style_power_armor_marker_is_detected(self):
        assert _character(worn="power_armor:1|weapon:Laser",
                          flag=False).is_in_power_armor is True

    def test_a_flickering_flag_cannot_suit_someone_in_a_trench_coat(self):
        # Flag true, plainly not in power armour.
        c = _character(worn="body:Valentine's Trench Coat|head:Worn Fedora",
                       flag=True)
        assert c.is_in_power_armor is False

    def test_every_paint_and_model_variant_seen_in_game(self):
        # Frame = body slot, model = the armour pieces, paint = name suffix.
        for body in ("Powered Armor Frame", "Powered Armor Frame AtomCat",
                     "Power Armor Frame", "T-60 Armor Frame"):
            assert _character(worn=f"body:{body}|armor:X-01 Torso",
                              flag=False).is_in_power_armor is True, body

    def test_ordinary_clothes_are_not_power_armor(self):
        assert _character(worn="body:Vault Suit|armor:Leather Chest Piece",
                          flag=False).is_in_power_armor is False


class TestFallbackWhenWornIsUnknown:

    def test_empty_worn_falls_back_to_the_flag(self):
        # Worn arrives empty for unloaded or just-loaded actors.
        assert _character(worn="", flag=True).is_in_power_armor is True
        assert _character(worn="body:", flag=True).is_in_power_armor is True

    def test_missing_worn_falls_back_to_the_flag(self):
        assert _character(flag=True).is_in_power_armor is True

    def test_nothing_known_stays_none(self):
        # None must keep reading as "not in power armor" for radio decisions.
        assert _character().is_in_power_armor is None


class TestPapyrusOnlyTrustsTheFlagForThePlayer:
    """The worn string must not be built from the flag it exists to replace.

    BuildWornData short-circuited on IsInPowerArmor() for EVERY actor: when the
    flag said true it sent "power_armor:1" and skipped the slot scan, so the
    gear the server reads to sidestep that flag was never sent. The flag can
    hold true for a companion long after they have climbed out; every poll
    then carried power_armor:1, the prompt said "sealed in", and the companion
    argued with the player about it. Only the player is
    trusted to the flag now; an NPC in a real suit shows the frame in the body
    slot, which is_in_power_armor already recognises (tests above)."""

    @staticmethod
    def _build_worn_data() -> str:
        import pathlib
        import re
        psc = (pathlib.Path(__file__).resolve().parent.parent
               / "papyrus" / "MantellaConversation.psc")
        src = psc.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"String Function BuildWornData\(Actor actorToBuild\)(.*?)EndFunction",
                      src, re.S)
        assert m, "BuildWornData not found in the Papyrus source"
        # Code only: the comment above the guard names the flag too, and a
        # count over prose would fail on the explanation of the fix.
        return "\n".join(line for line in m.group(1).splitlines()
                         if not line.lstrip().startswith(";"))

    def test_the_flag_is_only_consulted_for_the_player(self):
        body = self._build_worn_data()
        # the player only: "actorToBuild == playerRef && playerRef.IsInPowerArmor()" since cbb68b6
        assert re.search(r"actorToBuild == playerRef && (?:actorToBuild|playerRef)\.IsInPowerArmor\(\)", body), body
        assert body.count("IsInPowerArmor()") == 1, "the flag must not be consulted anywhere else"

    def test_npcs_go_through_the_slot_scan(self):
        # Slot index 3 is the body slot - where a power armour frame sits.
        assert "GetWornArmorAt(actorToBuild, 3)" in self._build_worn_data()

    def test_a_frame_from_the_slot_scan_is_described(self):
        # The other half of the contract: what the scan sends is what the NPC
        # is told, frame and plates by name rather than a bare "sealed in".
        from src.worn_context import describe_worn
        out = describe_worn("body:Powered Armor Frame AtomCat|armor:Hellfire Torso,"
                            "Hellfire Left Arm|weapon:Combat Shotgun", subject="Cait")
        assert "Powered Armor Frame AtomCat" in out
        assert "Hellfire Torso" in out
        assert "Combat Shotgun" in out


class TestANakedLoadedActorIsNotSealedIn:
    """After an outfit change a companion's worn string can be "body:" while the
    game's flag says true. The prompt then said they were sealed in power
    armour, no token was written, and the wardrobe skipped them as
    un-dressable. A frame occupies the body slot; a scanned pack means the
    actor is loaded; so "body:" with a pack is a naked actor, not a frame."""

    def test_bare_body_with_a_pack_is_not_power_armour_whatever_the_flag_says(self):
        from src.http.communication_constants import communication_constants as cc
        c = _character(worn="body:", flag=True)
        c.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "apparel:Corset")
        assert c.is_in_power_armor is False

    def test_bare_body_without_a_pack_still_defers_to_the_flag(self):
        # An unloaded actor (a radio callee) sends "body:" and no pack.
        assert _character(worn="body:", flag=True).is_in_power_armor is True

    def test_the_outfit_code_reads_the_frame_from_the_gear_only(self):
        from src.inventory_context import in_power_armour_frame
        assert in_power_armour_frame("body:") is False
        assert in_power_armour_frame("") is False
        assert in_power_armour_frame(None) is False
        assert in_power_armour_frame("body:Powered Armor Frame AtomCat|armor:Hellfire Torso") is True
        assert in_power_armour_frame("power_armor:1|weapon:Laser") is True
        assert in_power_armour_frame("body:Corset|armor:Combat Armor Chest Piece") is False

    def test_the_prompt_note_and_the_wardrobe_use_it(self):
        import inspect
        from src.conversation.context import Context
        src = inspect.getsource(Context)
        assert "in_power_armour_frame(npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN))" in src
        assert "_in_frame(npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN))" in src
        assert "bool(npc.is_in_power_armor)" not in src

    def test_the_parser_reads_the_frame_from_the_gear(self):
        from unittest.mock import MagicMock
        from src.character_manager import Character
        from src.http.communication_constants import communication_constants as cc
        from src.llm.output.output_parser import sentence_generation_settings
        from src.llm.output.wear_parser import wear_parser
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        naked = _character(worn="body:", flag=True)
        naked.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, "apparel:Corset")
        content = SentenceContent(naked, "Right. [wear: Corset]", SentenceTypeEnum.SPEECH)
        out, _ = wear_parser().modify_sentence_content(content, None, sentence_generation_settings(naked))
        assert out.actions == [{"identifier": f"{cc.ACTION_NPC_EQUIP_PREFIX}Corset"}]


class TestTheGameSideNoLongerAsksTheFlagForNpcs:
    """IsInPowerArmor() is unreliable for NPCs. The wire flag is now
    built from two real signals: the frame in the body slot while loaded,
    and the frame the actor is USING as furniture (keywords isPowerArmorFrame
    0015503F and FurnitureTypePowerArmor 0003430B), loaded or not. Only the
    player's own IsInPowerArmor() is trusted."""

    @staticmethod
    def _psc() -> str:
        import pathlib
        return (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
                ).read_text(encoding="utf-8", errors="replace")

    def test_the_wire_flag_comes_from_the_frame_check(self):
        psc = self._psc()
        assert "KEY_ACTOR_INPOWERARMOR, InPowerArmourFrame(actorToBuild))" in psc
        assert "KEY_ACTOR_INPOWERARMOR, actorToBuild.IsInPowerArmor())" not in psc

    def test_the_frame_check_uses_the_furniture_and_the_body_slot(self):
        psc = self._psc()
        body = psc[psc.index("bool Function InPowerArmourFrame(Actor who)"):]
        body = body[:body.index("EndFunction")]
        code = "\n".join(l for l in body.splitlines() if not l.strip().startswith(";"))
        assert "who.GetFurnitureReference()" in code
        assert "Game.GetForm(0x0015503F) as Keyword" in code
        assert "Game.GetForm(0x0003430B) as Keyword" in code
        assert 'StringContains(bodyItem.GetName(), "Armor Frame")' in code
        # the flag only for the player
        assert code.count("IsInPowerArmor()") == 1 and "who == playerRef" in code

    def test_the_equip_guard_uses_it_too(self):
        psc = self._psc()
        equip = psc[psc.index("Function EquipByName"):]
        equip = equip[:equip.index("EndFunction")]
        assert "if InPowerArmourFrame(who)" in equip
