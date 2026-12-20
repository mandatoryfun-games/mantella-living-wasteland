"""An automatic outfit change never leaves a companion with nothing on.

A companion in a coat that fills the body slot: the game can report the
worldspace ("Commonwealth") for a single poll while the player is inside a
settlement. That false "departure" put all armour on - the plates share body
slots with the coat, the coat came off, nothing went on underneath - and the
"arrival" seconds later took the plates off again, leaving the companion
naked. A spoken promise to re-dress never reached the game when the player
spoke before that sentence was sent, since the change rode on the sentence.

Swimwear, underwear and nightwear are offered in the prompt only indoors at
a settlement.
"""
import inspect
import pathlib

import pytest

from src import outfit_orders, outfit_plan
from src.http.communication_constants import communication_constants as cc
from src.inventory_context import ARMOUR_KEYWORD, WEAR_RULE, underlayer_for
from src.outfit_triggers import BARE_GRACE_SECONDS, HOLD_SECONDS, Companion, OutfitTriggerWatch

ON, OFF = cc.ACTION_NPC_EQUIP_PREFIX, cc.ACTION_NPC_UNEQUIP_PREFIX
ALL_ON, ALL_OFF = f"{ON}{ARMOUR_KEYWORD}", f"{OFF}{ARMOUR_KEYWORD}"

# Her pack that evening, as the game sent it.
PIPER_PACK = ("weapons:Plasma|apparel:Sporty Underwear (Blue),Sporty Underwear (Red),Combat Armor Right Leg,"
              "Combat Armor Chest Piece,Combat Armor Right Arm,Red Leather Trench Coat,Combat Armor Left Leg,"
              "Combat Armor Helmet,Combat Armor Left Arm")
IN_COAT = "body:Red Leather Trench Coat|weapon:Plasma"
BARE = "body:|weapon:Plasma"
PLATES_ONLY = "body:|armor:Combat Armor Chest Piece,Combat Armor Left Arm|head:Combat Armor Helmet"
PSC = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
       ).read_text(encoding="utf-8", errors="replace")


@pytest.fixture(autouse=True)
def _fresh():
    outfit_orders.reset_for_tests()
    yield
    outfit_orders.reset_for_tests()


def _function(name: str) -> str:
    body = PSC[PSC.index(f"Function {name}("):]
    return body[:body.index("EndFunction")]


class TestThePlanner:

    def test_what_counts_as_not_clothes_for_outdoors(self):
        for name in ("Sporty Underwear (Blue)", "Red Bikini", "Bathrobe", "Pajamas", "Swimsuit"):
            assert outfit_plan.is_skimpy(name), name
        for name in ("Red Leather Trench Coat", "Corset", "Road Leathers", "Sequin Dress", "Raider Harness",
                     "Combat Armor Chest Piece", "Vault 111 Jumpsuit"):
            assert not outfit_plan.is_skimpy(name), name

    def test_the_re_arm_leaves_her_coat_on(self):
        # Plates do not fit over the coat and only swimwear would go under
        # them: the coat is the travelling outfit.
        assert outfit_plan.rearm(IN_COAT, PIPER_PACK) == []

    def test_the_re_arm_prefers_proper_clothes_under_the_plates(self):
        pack = PIPER_PACK + ",Road Leathers"
        assert outfit_plan.rearm(IN_COAT, pack) == [f"{ON}Road Leathers", ALL_ON]
        assert outfit_plan.rearm("body:Road Leathers", pack) == [ALL_ON]
        # in a bikini with proper clothes in the pack: the clothes go on first
        assert outfit_plan.rearm("body:Sporty Underwear (Blue)", pack) == [f"{ON}Road Leathers", ALL_ON]

    def test_the_re_arm_dresses_a_bare_body_rather_than_plating_it(self):
        assert outfit_plan.rearm(BARE, PIPER_PACK) == [f"{ON}Red Leather Trench Coat"]

    def test_asked_for_by_name_the_plates_go_over_swimwear_never_bare_skin(self):
        # "[wear: armour]" is the companion's own decision (or the player's):
        # honoured, with a layer under it.
        assert outfit_plan.rearm(IN_COAT, PIPER_PACK, explicit=True) == [f"{ON}Sporty Underwear (Blue)", ALL_ON]
        no_layer = "apparel:Red Leather Trench Coat,Combat Armor Chest Piece"
        assert outfit_plan.rearm(IN_COAT, no_layer, explicit=True) == []

    def test_armour_off_ends_in_a_full_outfit(self):
        # Plates on a bare body, "[remove: armour]" used to leave nothing on. Now the coat goes back on.
        assert outfit_plan.disarm(PLATES_ONLY, PIPER_PACK, "Red Leather Trench Coat") == [
            ALL_OFF, f"{ON}Red Leather Trench Coat"]
        # no memory of what she wore: still a proper outfit from the pack
        assert outfit_plan.disarm(PLATES_ONLY, PIPER_PACK) == [ALL_OFF, f"{ON}Red Leather Trench Coat"]
        # dressed under the plates already: just the plates
        assert outfit_plan.disarm("body:Road Leathers|armor:Combat Armor Chest Piece", PIPER_PACK) == [ALL_OFF]

    def test_a_bikini_under_the_plates_is_an_outfit_only_indoors(self):
        worn = "body:Sporty Underwear (Blue)|armor:Combat Armor Chest Piece"
        assert outfit_plan.disarm(worn, PIPER_PACK, indoors=False) == [ALL_OFF, f"{ON}Red Leather Trench Coat"]
        assert outfit_plan.disarm(worn, PIPER_PACK, indoors=True) == [ALL_OFF]

    def test_with_nothing_else_to_wear_the_armour_stays_on(self):
        assert outfit_plan.disarm(PLATES_ONLY, "apparel:Combat Armor Chest Piece,Combat Armor Left Arm") == []

    def test_a_bare_body_is_dressed_from_the_pack(self):
        assert outfit_plan.dress(BARE, PIPER_PACK, "Red Leather Trench Coat") == [f"{ON}Red Leather Trench Coat"]
        assert outfit_plan.dress(IN_COAT, PIPER_PACK) == []
        # only swimwear in the pack: better than nothing
        assert outfit_plan.dress(BARE, "apparel:Sporty Underwear (Blue)") == [f"{ON}Sporty Underwear (Blue)"]

    def test_the_layer_under_a_named_piece_is_proper_clothes_first(self):
        # The first garment armour fits over used to win - the bikini at the top of her pack.
        assert underlayer_for(BARE, PIPER_PACK + ",Road Leathers") == "Road Leathers"
        assert underlayer_for(BARE, PIPER_PACK) == "Sporty Underwear (Blue)"          # nothing better: not bare skin

    def test_describe_reads_as_a_sentence(self):
        assert outfit_plan.describe([ALL_OFF, f"{ON}Red Leather Trench Coat"]) == (
            "taken off all your armour and put on your Red Leather Trench Coat")


def _piper(worn=IN_COAT, cover=None):
    return Companion("Piper", PIPER_PACK, False, worn, cover)


def _poll(w, settle, now, where="Starlight Drive-In", companions=None, deterministic=True, busy=frozenset()):
    return w.observe(in_settlement=settle, weather="The weather is clear.", in_combat=False, airborne=False,
                     now=now, location=where if settle else "Commonwealth",
                     companions=[_piper()] if companions is None else companions,
                     deterministic=deterministic, busy=busy)


class TestAPlaceHasToHold:

    def _settled(self):
        w = OutfitTriggerWatch()
        _poll(w, True, 0.0)
        _poll(w, True, HOLD_SECONDS + 1)
        w.pending_actions.clear()
        return w

    def test_one_poll_of_commonwealth_inside_the_settlement_is_not_a_departure(self):
        # "Current location is now Commonwealth", then the settlement again five seconds later.
        w = self._settled()
        assert _poll(w, False, 100.0) == []
        assert _poll(w, True, 105.0) == []
        assert w.pending_actions == []

    def test_gone_for_good_is_a_departure_once_it_has_held(self):
        w = self._settled()
        assert _poll(w, False, 100.0) == []
        assert _poll(w, False, 110.0) == []                      # not yet
        pack = PIPER_PACK + ",Road Leathers"
        events = _poll(w, False, 100.0 + HOLD_SECONDS + 1, companions=[Companion("Piper", pack, False, IN_COAT)])
        assert len(events) == 1 and "leaving Starlight Drive-In" in events[0]
        assert w.pending_actions == [("Piper", f"{ON}Road Leathers"), ("Piper", ALL_ON)]

    def test_her_evening_again_ends_with_the_coat_on(self):
        # The same polls with her real pack: the departure, had it held,
        # would have left the coat on - nothing to do, nothing said.
        w = self._settled()
        _poll(w, False, 100.0)
        assert _poll(w, False, 100.0 + HOLD_SECONDS + 1) == []
        assert w.pending_actions == []

    def test_an_arrival_waits_for_the_hold_too(self):
        w = OutfitTriggerWatch()
        armoured = [_piper("body:Road Leathers|armor:Combat Armor Chest Piece")]
        assert _poll(w, True, 0.0, companions=armoured) == []
        events = _poll(w, True, HOLD_SECONDS + 1, companions=armoured)
        # (found there when the server started: "you are at", not "you have just arrived at")
        assert len(events) == 1 and "you are at Starlight Drive-In" in events[0]

    def test_found_in_a_settlement_at_server_start_is_not_an_arrival(self):
        # The watch knew nothing (server just started) and told the companion
        # they had "just arrived" at the place they were already standing in.
        w = OutfitTriggerWatch(hold=0.0)
        armoured = [_piper("body:Road Leathers|armor:Combat Armor Chest Piece")]
        events = _poll(w, True, 0.0, companions=armoured)
        assert "you are at Starlight Drive-In" in events[0] and "just arrived" not in events[0]
        _poll(w, False, 1000.0, companions=armoured)
        events = _poll(w, True, 2000.0, where="Sanctuary Hills", companions=armoured)
        assert "you have just arrived at Sanctuary Hills" in events[0]

    def test_no_arrival_offer_for_someone_with_no_armour_on(self):
        w = OutfitTriggerWatch(hold=0.0)
        assert _poll(w, True, 0.0, companions=[_piper(IN_COAT)]) == []


class TestSwimwearIsForIndoors:

    ARMOURED = "body:Road Leathers|armor:Combat Armor Chest Piece"

    def test_outdoors_the_arrival_names_no_swimwear(self):
        w = OutfitTriggerWatch(hold=0.0)
        events = _poll(w, True, 0.0, companions=[_piper(self.ARMOURED, cover=False)])
        assert "[remove: armour]" in events[0]
        assert "Bikini" not in events[0] and "Underwear" not in events[0]

    def test_not_known_counts_as_outdoors(self):
        w = OutfitTriggerWatch(hold=0.0)
        events = _poll(w, True, 0.0, companions=[_piper(self.ARMOURED, cover=None)])
        assert "Bikini" not in events[0]

    def test_under_a_roof_they_may_be_named(self):
        w = OutfitTriggerWatch(hold=0.0)
        events = _poll(w, True, 0.0, companions=[_piper(self.ARMOURED, cover=True)])
        assert "Sporty Underwear (Blue)" in events[0] and "Sporty Underwear (Red)" in events[0]

    def test_stepping_outside_in_swimwear_put_on_indoors_covers_up(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0, companions=[_piper(IN_COAT, cover=True)])
        _poll(w, True, 10.0, companions=[_piper("body:Sporty Underwear (Blue)", cover=True)])     # changed indoors
        w.pending_actions.clear()
        events = _poll(w, True, 20.0, companions=[_piper("body:Sporty Underwear (Blue)", cover=False)])
        assert w.pending_actions == [("Piper", f"{ON}Red Leather Trench Coat")]
        assert "stepped outside" in events[0]

    def test_swimwear_put_on_outdoors_was_asked_for_and_stays(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0, companions=[_piper(IN_COAT, cover=False)])
        _poll(w, True, 10.0, companions=[_piper("body:Sporty Underwear (Blue)", cover=False)])    # the player asked, outside
        _poll(w, True, 20.0, companions=[_piper("body:Sporty Underwear (Blue)", cover=True)])
        w.pending_actions.clear()
        assert _poll(w, True, 30.0, companions=[_piper("body:Sporty Underwear (Blue)", cover=False)]) == []
        assert w.pending_actions == []

    def test_the_rule_is_in_the_prompt(self):
        assert "Swimwear, underwear and nightwear are for indoors" in WEAR_RULE


class TestOutInTheRain:
    """Rain that started before the conversation: a companion walking out into
    it with a hat in the pack must be offered it, not only when the weather
    CHANGES."""

    PACK = "apparel:MacCready's Duster,Minuteman Outfit,Combat Armor Helmet,Sunglasses,MacCready's Hat"
    RAIN = "It is raining."

    def _poll(self, w, now, worn, cover):
        return w.observe(in_settlement=True, weather=self.RAIN, in_combat=False, airborne=False, now=now,
                         location="Spectacle Island",
                         companions=[Companion("MacCready", self.PACK, False, worn, cover)], deterministic=True)

    def test_stepping_out_into_rain_that_was_falling_all_along(self):
        w = OutfitTriggerWatch(hold=0.0)
        assert self._poll(w, 0.0, "body:Minuteman Outfit", True) == []              # indoors: nothing
        events = self._poll(w, 10.0, "body:Minuteman Outfit", False)
        assert len(events) == 1 and "it is raining now and you are out in it" in events[0]
        assert "MacCready's Hat" in events[0] and "MacCready's Duster" in events[0]
        assert self._poll(w, 20.0, "body:Minuteman Outfit", False) == []            # once, not every poll

    def test_not_under_a_roof_and_not_over_a_helmet(self):
        w = OutfitTriggerWatch(hold=0.0)
        assert self._poll(w, 0.0, "body:Minuteman Outfit", True) == []
        w2 = OutfitTriggerWatch(hold=0.0)
        # first look, armoured: the settlement offer; then out in the rain in a helmet: no hat offer
        self._poll(w2, 0.0, "body:Minuteman Outfit|head:Combat Armor Helmet", False)
        assert self._poll(w2, 10.0, "body:Minuteman Outfit|head:Combat Armor Helmet", False) == []
        # the helmet comes off out there: now
        events = self._poll(w2, 20.0, "body:Minuteman Outfit", False)
        assert len(events) == 1 and "MacCready's Hat" in events[0]

    def test_the_roof_has_to_hold_ten_seconds_not_thirty(self):
        from src.outfit_triggers import COVER_HOLD_SECONDS
        w = OutfitTriggerWatch()
        self._poll(w, 0.0, "body:Minuteman Outfit", True)
        self._poll(w, HOLD_SECONDS + 1, "body:Minuteman Outfit", True)            # the place has held
        assert self._poll(w, 100.0, "body:Minuteman Outfit", False) == []           # just out of the door
        assert COVER_HOLD_SECONDS <= 10
        events = self._poll(w, 100.0 + COVER_HOLD_SECONDS + 1, "body:Minuteman Outfit", False)
        assert len(events) == 1 and "out in it" in events[0]

    def test_what_is_on_already_is_not_offered(self):
        w = OutfitTriggerWatch(hold=0.0)
        self._poll(w, 0.0, "body:MacCready's Duster", True)
        events = self._poll(w, 10.0, "body:MacCready's Duster", False)
        assert "MacCready's Hat" in events[0] and "Duster" not in events[0]


class TestABareBodyIsDressedAgain:

    def _left_bare_by_us(self, w, now):
        outfit_orders.state_for("Piper").last_outfit = "Red Leather Trench Coat"
        outfit_orders.state_for("Piper").last_change_at = now
        return _poll(w, True, now, companions=[_piper(BARE)])

    def test_after_the_grace_the_last_outfit_goes_back_on(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0)
        assert self._left_bare_by_us(w, 100.0) == []
        w.pending_actions.clear()
        events = _poll(w, True, 100.0 + BARE_GRACE_SECONDS + 1, companions=[_piper(BARE)])
        assert w.pending_actions == [("Piper", f"{ON}Red Leather Trench Coat")]
        assert "nothing on" in events[0] and "your Red Leather Trench Coat" in events[0]

    def test_not_when_she_undressed_herself(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0)
        self._left_bare_by_us(w, 100.0)
        outfit_orders.state_for("Piper").chose_bare = True
        assert _poll(w, True, 100.0 + BARE_GRACE_SECONDS + 1, companions=[_piper(BARE)]) == []

    def test_not_while_she_is_busy_and_not_when_another_mod_undressed_her(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0)
        self._left_bare_by_us(w, 100.0)
        assert _poll(w, True, 130.0, companions=[_piper(BARE)], busy={"Piper"}) == []
        w2 = OutfitTriggerWatch(hold=0.0)
        outfit_orders.reset_for_tests()
        _poll(w2, True, 0.0)
        _poll(w2, True, 100.0, companions=[_piper(BARE)])            # this server changed nothing
        assert _poll(w2, True, 130.0, companions=[_piper(BARE)]) == []


class TestReviewFixes:
    """Fixes from a code review."""

    def test_a_reading_from_before_her_remove_landed_does_not_undo_her_choice(self):
        w = OutfitTriggerWatch(hold=0.0)
        _poll(w, True, 0.0)
        outfit_orders.plan_and_send(_Speaker(IN_COAT), [{"identifier": f"{OFF}Red Leather Trench Coat"}])
        st = outfit_orders.state_for("Piper")
        st.last_outfit = "Red Leather Trench Coat"
        st.last_change_at = 1.0
        _poll(w, True, 2.0)                                   # the stale reading: coat still listed
        assert st.chose_bare is True
        _poll(w, True, 3.0, companions=[_piper(BARE)])
        assert _poll(w, True, 3.0 + BARE_GRACE_SECONDS + 1, companions=[_piper(BARE)]) == []
        _poll(w, True, 200.0)                                 # she puts it on again herself later
        assert st.chose_bare is False

    def test_armour_off_in_a_dungeon_is_not_a_bikini(self):
        worn = "body:Sporty Underwear (Blue)|armor:Combat Armor Chest Piece,Combat Armor Left Arm"
        st = outfit_orders.state_for("Piper")
        st.last_outfit, st.under_cover = "Red Leather Trench Coat", True
        outfit_orders.set_place(False, "")
        left = outfit_orders.plan_and_send(_Speaker(worn), [{"identifier": ALL_OFF}])
        assert f"{ON}Red Leather Trench Coat" in [a["identifier"] for a in left]
        outfit_orders.reset_for_tests()
        st = outfit_orders.state_for("Piper")
        st.last_outfit, st.under_cover = "Red Leather Trench Coat", True
        outfit_orders.set_place(True, "Sanctuary Hills")
        left = outfit_orders.plan_and_send(_Speaker(worn), [{"identifier": ALL_OFF}])
        assert [a["identifier"] for a in left] == [ALL_OFF]

    def test_putting_on_a_bathrobe_is_not_told_off_for_a_token_it_never_wrote(self):
        outfit_orders.set_supported(True)
        pack = "apparel:Bathrobe,Red Leather Trench Coat"
        outfit_orders.plan_and_send(_Speaker("body:|weapon:Plasma", pack),
                                    [{"identifier": ALL_OFF}, {"identifier": f"{ON}Bathrobe"}])
        assert not any("off already" in n for n in outfit_orders.take_notes())

    def test_wear_armour_with_no_plates_says_so(self):
        pack = "apparel:Red Leather Trench Coat,Sporty Underwear (Blue)"
        assert outfit_orders.plan_and_send(_Speaker(IN_COAT, pack), [{"identifier": ALL_ON}]) == []
        notes = outfit_orders.take_notes()
        assert notes and "no armour pieces" in notes[0] and "does not fit" not in notes[0]

    def test_bare_on_the_road_with_only_plates_gets_the_plates(self):
        plan = outfit_plan.dress(BARE, "apparel:Combat Armor Chest Piece,Combat Armor Left Arm", "", False)
        assert plan == [ALL_ON]

    def test_swimwear_from_indoors_is_covered_up_once_outside_whatever_the_poll(self):
        w = OutfitTriggerWatch(hold=0.0)
        bikini = "body:Sporty Underwear (Blue)|weapon:Plasma"
        _poll(w, True, 0.0, companions=[_piper(IN_COAT, cover=True)])
        _poll(w, True, 1.0, companions=[_piper(bikini, cover=True)])
        assert outfit_orders.state_for("Piper").skimpy_since_indoors is True
        # out of an interior settlement into the open Commonwealth: the roof reads unknown
        w.pending_actions.clear()
        _poll(w, False, 2.0, companions=[_piper(bikini, cover=None)])
        _poll(w, False, 3.0, companions=[_piper(bikini, cover=None)])
        assert ("Piper", f"{ON}Red Leather Trench Coat") in w.pending_actions

    def test_orders_left_at_the_end_of_a_conversation_are_dropped(self):
        import inspect as _inspect
        from src import game_manager
        outfit_orders.set_supported(True)
        outfit_orders.file_orders("00002F1E", [ALL_OFF], "Piper")
        outfit_orders.add_note("Piper: done")
        outfit_orders.drop_pending("test")
        assert outfit_orders.take_orders() == [] and outfit_orders.take_notes() == []
        assert _inspect.getsource(game_manager).count("_outfit_orders.drop_pending(") == 3


class _Speaker:
    def __init__(self, worn, pack=PIPER_PACK, ref="00002F1E", name="Piper"):
        self.prompt_name = self.name = name
        from src.radio_contacts import FULL_REF_ID_KEY
        self._values = {cc.KEY_ACTOR_WORN: worn, cc.KEY_ACTOR_INVENTORY: pack, FULL_REF_ID_KEY: ref}

    def get_custom_character_value(self, key):
        return self._values.get(key)


class TestHerOwnTokens:

    def test_remove_armour_on_a_bare_body_puts_the_outfit_back(self):
        outfit_orders.state_for("Piper").last_outfit = "Red Leather Trench Coat"
        left = outfit_orders.plan_and_send(_Speaker(PLATES_ONLY), [{"identifier": ALL_OFF}])
        assert [a["identifier"] for a in left] == [ALL_OFF, f"{ON}Red Leather Trench Coat"]
        assert any("properly dressed" in n for n in outfit_orders.take_notes())

    def test_remove_armour_with_a_garment_named_in_the_same_line_is_left_alone(self):
        left = outfit_orders.plan_and_send(_Speaker(PLATES_ONLY), [{"identifier": ALL_OFF},
                                                                   {"identifier": f"{ON}Red Leather Trench Coat"}])
        assert [a["identifier"] for a in left] == [ALL_OFF, f"{ON}Red Leather Trench Coat"]

    def test_wear_armour_over_the_coat_is_told_why_not(self):
        pack = "apparel:Red Leather Trench Coat,Combat Armor Chest Piece"
        assert outfit_orders.plan_and_send(_Speaker(IN_COAT, pack), [{"identifier": ALL_ON}]) == []
        notes = outfit_orders.take_notes()
        assert notes and "does not fit over your Red Leather Trench Coat" in notes[0]

    def test_remove_armour_with_none_on_sends_nothing_and_says_so(self):
        # The model may repeat [remove: armour] long after the armour is off.
        outfit_orders.set_supported(True)
        speaker = _Speaker("body:Minuteman Outfit|weapon:Hunting Rifle", name="MacCready")
        assert outfit_orders.plan_and_send(speaker, [{"identifier": ALL_OFF}]) == []
        assert outfit_orders.take_orders() == []
        assert any("armour is off already" in n for n in outfit_orders.take_notes())

    def test_a_helmet_alone_still_counts_as_armour_on(self):
        outfit_orders.set_supported(True)
        speaker = _Speaker("body:Minuteman Outfit|head:Combat Armor Helmet", name="MacCready")
        outfit_orders.plan_and_send(speaker, [{"identifier": ALL_OFF}])
        assert outfit_orders.take_orders() == [(0x2F1E, ALL_OFF)]

    def test_a_change_that_was_sent_is_said_back_once(self):
        outfit_orders.set_supported(True)
        worn = "body:Minuteman Outfit|armor:Combat Armor Chest Piece|head:Combat Armor Helmet"
        outfit_orders.plan_and_send(_Speaker(worn, name="MacCready"), [{"identifier": ALL_OFF}])
        notes = outfit_orders.take_notes()
        assert len(notes) == 1 and "MacCready: asked for - taken off all your armour" in notes[0]   # not "done"
        assert "do not write it again" in notes[0].lower()

    def test_wearing_what_is_on_already_sends_nothing(self):
        outfit_orders.set_supported(True)
        assert outfit_orders.plan_and_send(_Speaker(IN_COAT), [{"identifier": f"{ON}Red Leather Trench Coat"}]) == []
        assert outfit_orders.take_orders() == []

    def test_taking_her_own_clothes_off_is_her_choice(self):
        outfit_orders.plan_and_send(_Speaker(IN_COAT), [{"identifier": f"{OFF}Red Leather Trench Coat"}])
        assert outfit_orders.state_for("Piper").chose_bare is True

    def test_with_scripts_v77_the_change_goes_out_addressed_not_on_the_sentence(self):
        outfit_orders.set_supported(True)
        left = outfit_orders.plan_and_send(_Speaker(IN_COAT), [{"identifier": f"{ON}Sporty Underwear (Blue)"}])
        assert left == []
        reply = outfit_orders.attach({"mantella_reply_type": "mantella_player_talk"})
        assert reply[outfit_orders.KEY_REPLY_REFS] == [0x2F1E]
        assert reply[outfit_orders.KEY_REPLY_ACTIONS] == [f"{ON}Sporty Underwear (Blue)"]
        assert outfit_orders.take_orders() == []

    def test_a_reply_that_is_thrown_away_gives_its_orders_back(self):
        outfit_orders.set_supported(True)
        outfit_orders.file_orders("FF014ADE", [ALL_OFF], "Abel")
        reply = outfit_orders.attach({})
        assert reply[outfit_orders.KEY_REPLY_REFS] == [0xFF014ADE - 0x100000000]     # as Papyrus holds it
        outfit_orders.detach(reply)
        assert outfit_orders.KEY_REPLY_REFS not in reply
        assert outfit_orders.take_orders() == [(0xFF014ADE - 0x100000000, ALL_OFF)]

    def test_older_scripts_keep_the_sentence_route(self):
        assert outfit_orders.file_orders("00002F1E", [ALL_OFF], "Piper") is False
        assert outfit_orders.attach({}) == {}

class TestThroughTheContext:

    def test_a_departure_with_v77_scripts_files_orders_for_that_actor(self, default_context):
        import src.outfit_triggers as ot
        from src.radio_contacts import FULL_REF_ID_KEY
        ot._shared = ot.OutfitTriggerWatch(hold=0.0)
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, PIPER_PACK + ",Road Leathers")
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, IN_COAT)
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)
        npc.set_custom_character_value(FULL_REF_ID_KEY, "00002F1E")
        npc.set_custom_character_value(outfit_orders.KEY_ACTOR_UNDER_COVER, 0)
        here = {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: True, outfit_orders.KEY_SUPPORTED: True,
                "mantella_settlement_name": "Starlight Drive-In"}
        # the map calls this corner of the settlement "Commonwealth"; the game's own name for it wins
        default_context.update_context("Commonwealth", 12, [], "The weather is clear.", None, here, None)
        assert outfit_orders.supported() and outfit_orders.place() == (True, "Starlight Drive-In")
        default_context.update_context("Commonwealth", 12, [], "The weather is clear.", None,
                                       {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: False, outfit_orders.KEY_SUPPORTED: True}, None)
        assert outfit_orders.take_orders() == [(0x2F1E, f"{ON}Road Leathers"), (0x2F1E, ALL_ON)]
        blob = str(getattr(default_context, "_Context__ingame_events", []))
        assert "leaving Starlight Drive-In" in blob and "your Road Leathers and all your armour" in blob
        # the prompt says where she stands
        assert "outdoors, in the open." in default_context.get_game_context()
        ot._shared = None

    def test_going_indoors_rebuilds_the_prompt_once_it_has_held(self, default_context):
        # The game's roof check can read 1, 0, 1 as the player walks in, out
        # and in again; the prompt must follow instead of saying "indoors"
        # throughout because nothing rebuilt it.
        import src.outfit_triggers as ot
        ot._shared = ot.OutfitTriggerWatch(hold=0.0)
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, PIPER_PACK)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, IN_COAT)
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)
        here = {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: True, outfit_orders.KEY_SUPPORTED: True}

        def poll(cover):
            npc.set_custom_character_value(outfit_orders.KEY_ACTOR_UNDER_COVER, cover)
            default_context.update_context("Spectacle Island", 12, [], "The weather is clear.", None, dict(here), None)

        poll(1)
        assert "indoors, under a roof." in default_context.get_game_context()
        default_context._Context__game_context_changed = False
        poll(1)
        assert default_context._Context__game_context_changed is False        # nothing moved: no rebuild
        poll(0)
        assert default_context._Context__game_context_changed is True
        assert "outdoors, in the open." in default_context.get_game_context()
        ot._shared = None

    def test_the_prompt_line_follows_the_games_reading_at_once(self, default_context):
        # The 30-second hold is for the clothing triggers. On the prompt line
        # it had a companion say "it's good to be indoors" half a minute after
        # walking out into the rain.
        import src.outfit_triggers as ot
        ot._shared = ot.OutfitTriggerWatch()             # the real 30 seconds
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(cc.KEY_ACTOR_INVENTORY, PIPER_PACK)
        npc.set_custom_character_value(cc.KEY_ACTOR_WORN, IN_COAT)
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)
        here = {cc.KEY_CONTEXT_IS_PLAYER_SETTLEMENT: True, outfit_orders.KEY_SUPPORTED: True}
        npc.set_custom_character_value(outfit_orders.KEY_ACTOR_UNDER_COVER, 1)
        default_context.update_context("Spectacle Island", 12, [], "The weather is clear.", None, dict(here), None)
        default_context._Context__game_context_changed = False
        npc.set_custom_character_value(outfit_orders.KEY_ACTOR_UNDER_COVER, 0)      # out through the door
        default_context.update_context("Spectacle Island", 12, [], "The weather is clear.", None, dict(here), None)
        assert "outdoors, in the open." in default_context.get_game_context()
        assert default_context._Context__game_context_changed is True
        # the clothing triggers still wait: nothing has held yet
        assert outfit_orders.state_for(npc.prompt_name).under_cover is True
        ot._shared = None


class TestThePlayerTalkingAboutClothes:

    def test_the_game_s_reading_goes_out_beside_their_words(self):
        from src.worn_context import clothes_note
        note = clothes_note("What are you wearing?", [("Piper", BARE), ("Pilot Reyes", "body:Camo Shorts")])
        assert "Piper is wearing nothing at all." in note and "Pilot Reyes is wearing Camo Shorts." in note
        assert "what the player is looking at" in note
        for said in ("Piper, put some clothes on", "Stop walking around the settlement naked",
                     "take that off", "why are you in a bikini"):
            assert clothes_note(said, [("Piper", BARE)]), said

    def test_not_on_other_talk(self):
        from src.worn_context import clothes_note
        assert clothes_note("How far away are we from Spectacle Island?", [("Piper", BARE)]) == ""
        assert clothes_note("What are you wearing?", [("Piper", None)]) == ""

    def test_the_prompt_says_whose_word_counts(self):
        assert "never argue from what you remember putting on" in WEAR_RULE


class TestTheFlightSaysHowFar:

    def test_the_distance_follows_the_journey_line(self):
        from src.flight_events import CRUISING, GROUNDED, LANDING, remaining_line
        line = remaining_line(1600, 2400, CRUISING)
        assert "Still 1.6 km to go of about 2.4 km" in line and "30% of the way" in line
        assert "until this section says the vertibird is coming in to land" in line
        assert remaining_line(450, 2400, CRUISING).startswith(" Still 450 m to go")
        assert remaining_line(-1, 0, CRUISING) == ""              # scripts before v77
        assert remaining_line(100, 2400, LANDING) == "" and remaining_line(0, 0, GROUNDED) == ""

    def test_the_game_sends_it(self):
        assert "int remaining = GetVertibirdRemainingMetres()" in PSC
        assert '"mantella_vertibird_remaining", remaining)' in PSC
        body = _function("GetVertibirdRemainingMetres")
        assert "0x830" in body and "/ 70.0" in body and "IsPlayerAboardVertibird()" in body


class TestTheGameSide:

    def test_a_settlement_is_the_build_area_not_the_map_name(self):
        body = _function("PlayerSettlementWorkshop")
        assert "playerRef.IsWithinBuildableArea(_lastSettlementWs)" in body
        assert "FindAllReferencesWithKeyword(benchKeyword" in body and "0x00054BA7" in body
        ctx = PSC[PSC.index("int function BuildContext()"):]
        ctx = ctx[:ctx.index("endFunction")]
        assert "PlayerSettlementWorkshop(currentLocation)" in ctx
        assert '"mantella_settlement_name"' in ctx and '"mantella_outfit_orders_ok", true' in ctx

    def test_orders_are_applied_to_the_actor_named_on_any_reply(self):
        cont = PSC[PSC.index("function ContinueConversation(int handle)"):]
        cont = cont[:cont.index("endFunction")]
        assert 'F4SE_HTTP.hasKey(handle, "mantella_outfit_refs")' in cont
        assert cont.index("ApplyOutfitOrders(") < cont.index("KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED")
        body = _function("ApplyOutfitOrders")
        assert "ParticipantByFormId(refs[i])" in body
        assert "EquipByName(who, SUP_F4SEVR.StringErase(order, 0, 19), true)" in body
        assert "EquipByName(who, SUP_F4SEVR.StringErase(order, 0, 21), false)" in body

    def test_the_roof_check_is_the_game_s_own_line_of_sight(self):
        body = _function("CastForRoof")
        # a first cast from just over the head proves the pick sees the actor at all
        assert body.index('MoveTo(who, 0.0, 0.0, 140.0, false)') < body.index('MoveTo(who, 0.0, 0.0, 1000.0, false)')
        assert body.count('_coverMarker.HasDirectLOS(who, "", "HEAD")') == 2
        assert "return -1" in body
        assert '"mantella_actor_under_cover", UnderCover(actorToBuildCustomValuesFor)' in PSC
        assert "_coverMarker.Delete()" in _function("CleanupConversation")

    def test_inside_the_border_a_location_change_is_not_announced(self):
        listener = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaListenerScript.psc"
                    ).read_text(encoding="utf-8", errors="replace")
        assert "conversation.PlaceToAnnounce(akNewLoc)" in listener
        assert "playerRef.IsWithinBuildableArea(_lastSettlementWs)" in _function("PlaceToAnnounce")
