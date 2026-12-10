"""Incoming radio calls: who calls, why, how often, and missed calls.
src/incoming_calls.py on its own - the game check and the call path are wired in
game_manager and the scripts."""
import random
from types import SimpleNamespace

from src.incoming_calls import IncomingCalls, ANSWER_WINDOW_SECONDS

CONTACTS = {
    "Piper": {"name": "Piper", "is_companion": True, "is_pilot": False, "dial_ref_id": "00002F1F",
              "ref_id": "002F1F", "last_seen": "Sanctuary"},
    "Cait": {"name": "Cait", "is_companion": True, "is_pilot": False, "dial_ref_id": "00079305",
             "ref_id": "079305", "last_seen": "Nakano Residence"},
    "Porter Gage": {"name": "Porter Gage", "is_companion": True, "dial_ref_id": "0600A5B1",
                    "unreachable": "dead", "last_seen": "Sanctuary"},
    "Pilot Kessler": {"name": "Pilot Kessler", "is_companion": False, "is_pilot": True, "dial_ref_id": "FF06EBC7",
                    "ref_id": "06EBC7", "last_seen": "Spectacle Island"},
}
SETTLER = SimpleNamespace(ref_id="002DE2", assigned_name="Felicia Bright", voice_model="rand_f01", bio="A farmer.",
                          gender=1, last_seen_settlement="Starlight Drive-In")


def _calls(tmp_path, chance=0.0):
    rng = random.Random(1)
    calls = IncomingCalls(str(tmp_path), rng=rng)
    calls._rng = SimpleNamespace(random=lambda: chance)   # 0.0 = always within the check-in chance
    return calls


def check(day, skk="", followers="", pilot=""):
    return {"mantella_game_days": day, "mantella_skk_attack": skk, "mantella_followers": followers,
            "mantella_pilot_status": pilot}


class TestWhoCalls:

    def test_checkin_after_three_days_not_following(self, tmp_path):
        c = _calls(tmp_path)
        assert c.decide(check(600.2), CONTACTS, [], now=0) is None          # first sight: counting starts
        assert c.decide(check(602.5), CONTACTS, [], now=100) is None        # 2.3 days: not yet
        o = c.decide(check(603.4, followers="Piper"), CONTACTS, [], now=200)
        assert o.name == "Cait" and o.reason == "checkin" and o.dial_ref_id == "00079305"
        assert "3 days" in o.reason_text and "own initiative" in o.reason_text

    def test_one_checkin_per_day_and_never_the_dead(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600), CONTACTS, [], now=0)
        o = c.decide(check(605), CONTACTS, [], now=10)
        assert o.name in ("Piper", "Cait")
        c.answer(str(int(o.dial_ref_id, 16)), now=20)
        assert c.decide(check(605.5), CONTACTS, [], now=1000) is None       # today's call is used
        assert c.decide(check(606.1), CONTACTS, [], now=2000).name != "Porter Gage"

    def test_the_checkin_gap_and_the_daily_limit_are_settings(self, tmp_path):
        rng = SimpleNamespace(random=lambda: 0.0)
        c = IncomingCalls(str(tmp_path), checkin_days=1.0, calls_per_day=2)
        c._rng = rng
        assert c.decide(check(600), CONTACTS, [], now=0) is None             # counting starts
        first = c.decide(check(601.2), CONTACTS, [], now=10)                  # a day is enough now
        assert first is not None and first.reason == "checkin"
        c.answer(str(int(first.dial_ref_id, 16)), now=20)
        second = c.decide(check(601.5), CONTACTS, [], now=30)                 # two a day allowed
        assert second is not None and second.name != first.name
        c.answer(str(int(second.dial_ref_id, 16)), now=40)
        assert c.decide(check(601.7), CONTACTS, [], now=50) is None           # the day's two are used

    def test_zero_days_turns_checkins_off_but_not_urgent_calls(self, tmp_path):
        c = IncomingCalls(str(tmp_path), checkin_days=0)
        c._rng = SimpleNamespace(random=lambda: 0.0)
        c.decide(check(600), CONTACTS, [], now=0)
        assert c.decide(check(650), CONTACTS, [], now=10) is None             # fifty days: still nobody
        o = c.decide(check(650.1, skk="attack|Sanctuary|Raider,Raider|2"), CONTACTS, [], now=20)
        assert o is not None and o.reason == "attack"

    def test_talking_resets_the_clock(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600), CONTACTS, [], now=0)
        c.note_talked(["Piper", "Cait"], 604)
        assert c.decide(check(605), CONTACTS, [], now=10) is None

    def test_attack_caller_is_a_contact_there_else_a_settler(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(610, skk="attack|Sanctuary|Raider,Raider|5"), CONTACTS, [SETTLER], now=0)
        assert o.name == "Piper" and o.reason == "attack" and "Sanctuary is under attack right now by raiders" in o.reason_text
        c.answer(str(int(o.dial_ref_id, 16)), now=5)
        assert c.decide(check(610.1, skk="attack|Sanctuary|Raider|3"), CONTACTS, [SETTLER], now=50) is None  # once per attack
        o2 = c.decide(check(611, skk="warning|Starlight Drive-In"), CONTACTS, [SETTLER], now=100)
        assert o2.name == "Felicia Bright" and o2.dial_ref_id == "" and "about to be attacked" in o2.reason_text
        # the game resolves the settler's six-digit id to a full one: matched on the low 24 bits
        assert c.answer(str(0xFF002DE2), now=110) is o2

    def test_attacks_ignore_the_daily_limit(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600), CONTACTS, [], now=0)
        o = c.decide(check(605), CONTACTS, [], now=10)
        c.answer(str(int(o.dial_ref_id, 16)), now=11)
        assert c.decide(check(605.2, skk="attack|Sanctuary|Gunner|4"), CONTACTS, [], now=100).reason == "attack"

    def test_pilot_calls_about_damage_not_when_aboard(self, tmp_path):
        c = _calls(tmp_path)
        assert c.decide(check(620, pilot="fuel:80|hull:20|state:0|aboard:1"), CONTACTS, [], now=0) is None
        o = c.decide(check(620, pilot="fuel:80|hull:20|state:0|aboard:0"), CONTACTS, [], now=10)
        assert o.name == "Pilot Kessler" and "badly damaged" in o.reason_text and "20%" in o.reason_text
        assert c.decide(check(620, pilot="fuel:80|hull:100|state:0|aboard:0"), CONTACTS, [], now=10000) is None

    def test_low_core_with_spares_in_the_hold_is_no_call(self, tmp_path):
        """A low fusion core is no reason to call while spare cores are in the hold."""
        c = _calls(tmp_path)
        assert c.decide(check(620, pilot="fuel:15|cores:4|hull:90|state:0|aboard:0"), CONTACTS, [], now=0) is None
        o = c.decide(check(620, pilot="fuel:15|cores:0|hull:90|state:0|aboard:0"), CONTACTS, [], now=10)
        assert o is not None and o.name == "Pilot Kessler" and o.reason == "pilot"

    def test_a_pilot_problem_rings_once_per_24_real_hours(self, tmp_path):
        """The same pilot problem must not ring again and again within the hour."""
        c = _calls(tmp_path)
        o = c.decide(check(620, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=0)
        c.answer(str(int(o.dial_ref_id, 16)), now=5)
        c.note_talked(["Piper", "Cait"], 640)          # companions just seen: no check-ins in the way
        for day, now in ((621, 3600), (630, 20 * 3600)):
            o = c.decide(check(day, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=now)
            assert o is None or o.reason != "pilot"
            if o is not None:
                c.answer(str(int(o.dial_ref_id, 16)), now=now + 1)
        assert c.decide(check(640, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=25 * 3600).name == "Pilot Kessler"

    def test_the_pilot_of_the_measured_aircraft_calls(self, tmp_path):
        two = dict(CONTACTS)
        two["Pilot Reyes"] = {"name": "Pilot Reyes", "is_companion": False, "is_pilot": True,
                              "dial_ref_id": "FF0A57DC", "ref_id": "0A57DC", "last_seen": "Nakano Residence"}
        c = _calls(tmp_path)
        reyes = str(0xFF0A57DC - 2**32)
        o = c.decide(check(620, pilot=f"fuel:5|hull:90|state:0|aboard:0|pilot:{reyes}"), two, [], now=0)
        assert o.name == "Pilot Reyes"


class TestAnsweringAndMissing:

    def test_answer_only_the_caller_in_time(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        assert c.answer(str(int("00079305", 16)), now=5) is None            # someone else
        assert c.answer(str(int(o.dial_ref_id, 16)), now=ANSWER_WINDOW_SECONDS + 60) is None   # too late
        assert c.pending is o

    def test_missed_call_is_remembered_once(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        assert c.decide(check(610.01), CONTACTS, [], now=ANSWER_WINDOW_SECONDS + 60) is None
        line = c.take_missed("Piper")
        assert "did not pick up" in line and "about the attack" in line
        assert c.take_missed("Piper") == ""

    def test_a_missed_pilot_call_does_not_ring_again_soon(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(620, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=0)
        c.decide(check(620.01), CONTACTS, [], now=100)                      # missed
        assert c.decide(check(620.2, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=600) is None

    def test_missed_urgent_call_may_come_again_later(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        c.decide(check(610.01, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=100)   # expires -> missed
        assert c.decide(check(610.05, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=200) is None  # too soon
        assert c.decide(check(610.2, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=300).name == "Piper"

    def test_state_survives_a_restart(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600), CONTACTS, [], now=0)
        c2 = _calls(tmp_path)
        assert c2.decide(check(604), CONTACTS, [], now=0).reason == "checkin"


def test_form_ids_for_papyrus_are_signed():
    from src.incoming_calls import papyrus_form_id
    assert papyrus_form_id("00002F1F") == str(0x2F1F)
    assert papyrus_form_id("FF06EBC7") == str(0xFF06EBC7 - 2**32)
    assert int(papyrus_form_id("FF06EBC7")) & 0xFFFFFF == 0x06EBC7


def test_answer_with_a_negative_id(tmp_path):
    c = _calls(tmp_path)
    o = c.decide(check(620, pilot="fuel:5|hull:90|state:0|aboard:0"), CONTACTS, [], now=0)
    assert o.name == "Pilot Kessler" and "fuel is nearly gone" in o.reason_text
    assert c.answer(str(0xFF06EBC7 - 2**32), now=3) is o


def test_a_call_for_help_says_who_comes_to_whom():
    """A companion calling for help with an attack on a settlement stays there when the player says
    they are coming: the model must not answer OnMyWay and walk the caller away towards the player."""
    from src.incoming_calls import help_call_line, Offer
    o = Offer("Cait", "", "attack", "Sanctuary is under attack right now by raiders.", 0.0)
    line = help_call_line(o)
    assert "Sanctuary is under attack" in line and "stay" in line and "Never use OnMyWay" in line
    # an order to go back to the settlement must not be refused in character: already on the road means turn back
    assert "StayPut:" in line and "turn back" in line
    assert help_call_line(Offer("Cait", "", "checkin", "Just checking in.", 0.0)) == ""
    assert help_call_line(None) == ""


class TestBlocked:
    """A contact the player blocked on the contacts page never calls; the player can still dial them."""

    def test_a_blocked_companion_never_checks_in(self, tmp_path):
        from src.incoming_calls import set_blocked
        set_blocked(str(tmp_path), "Piper", True)
        set_blocked(str(tmp_path), "Cait", True)
        c = _calls(tmp_path)
        c.decide(check(600.0), CONTACTS, [], now=0)
        assert c.decide(check(605.0), CONTACTS, [], now=100) is None

    def test_unblocking_lets_them_call_again(self, tmp_path):
        from src.incoming_calls import set_blocked
        set_blocked(str(tmp_path), "Piper", True)
        set_blocked(str(tmp_path), "Cait", True)
        c = _calls(tmp_path)
        c.decide(check(600.0), CONTACTS, [], now=0)
        set_blocked(str(tmp_path), "Piper", False)
        offer = c.decide(check(605.0), CONTACTS, [], now=100)
        assert offer is not None and offer.name == "Piper"

    def test_a_ringing_call_is_dropped_when_its_caller_is_blocked(self, tmp_path):
        from src.incoming_calls import set_blocked
        c = _calls(tmp_path)
        c.decide(check(600.0), CONTACTS, [], now=0)
        offer = c.decide(check(605.0), CONTACTS, [], now=100)
        assert offer is not None
        set_blocked(str(tmp_path), offer.name, True)
        c.decide(check(605.01), CONTACTS, [], now=105)
        assert c.pending is None or c.pending.name != offer.name

    def test_a_blocked_callers_unanswered_ring_is_not_a_missed_call(self, tmp_path):
        # the next idle check comes long after the ring ran out: the drop must come before "missed"
        from src.incoming_calls import set_blocked
        c = _calls(tmp_path)
        c.decide(check(600.0), CONTACTS, [], now=0)
        offer = c.decide(check(605.0), CONTACTS, [], now=100)
        assert offer is not None
        set_blocked(str(tmp_path), offer.name, True)
        c.decide(check(605.1), CONTACTS, [], now=100 + 180)
        assert c.take_missed(offer.name, "") == ""

    def test_a_blocked_contact_does_not_call_about_an_attack(self, tmp_path):
        from src.incoming_calls import set_blocked
        set_blocked(str(tmp_path), "Piper", True)
        c = _calls(tmp_path)
        offer = c.decide(check(600.0, skk="attack|Sanctuary|Raider|3"), CONTACTS, [], now=0)
        assert offer is None or offer.name != "Piper"

    def test_no_block_file_blocks_nobody(self, tmp_path):
        from src.incoming_calls import load_blocked
        assert load_blocked(str(tmp_path)) == set()

    def test_a_damaged_block_file_blocks_nobody(self, tmp_path):
        from src.incoming_calls import load_blocked, BLOCKED_FILE
        (tmp_path / BLOCKED_FILE).write_text("{not json", encoding="utf-8")
        assert load_blocked(str(tmp_path)) == set()

class TestASettlerTheGameCannotFind:
    """An attack caller from the settler registry has only a six-digit id; the game may find no actor
    for it (another load index, a settler from an earlier playthrough) and ring nobody. Such an offer
    must not come back every two game hours for the whole attack, must not become a "missed call" the
    settler later remembers, and once the game has said "no actor" the settler is never offered again."""

    def test_an_unanswered_settler_offer_is_not_repeated_and_leaves_no_missed_call(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(611, skk="attack|Starlight Drive-In|Raider|4"), CONTACTS, [SETTLER], now=0)
        assert o is not None and o.name == "Felicia Bright" and o.dial_ref_id == ""
        late = ANSWER_WINDOW_SECONDS + 20
        # the window passes with nobody answering; the attack goes on for hours
        assert c.decide(check(611.05, skk="attack|Starlight Drive-In|Raider|4"), CONTACTS, [SETTLER], now=late) is None
        assert c.decide(check(611.2, skk="attack|Starlight Drive-In|Raider|3"), CONTACTS, [SETTLER], now=late + 600) is None
        assert c.decide(check(611.4, skk="attack|Starlight Drive-In|Raider|2"), CONTACTS, [SETTLER], now=late + 1200) is None
        assert c.take_missed("Felicia Bright") == ""

    def test_a_contacts_unanswered_urgent_call_still_comes_back_and_is_remembered(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(611, skk="attack|Sanctuary|Raider|4"), CONTACTS, [], now=0)
        assert o.name == "Piper" and o.dial_ref_id
        late = ANSWER_WINDOW_SECONDS + 20
        assert c.decide(check(611.01, skk="attack|Sanctuary|Raider|4"), CONTACTS, [], now=late) is None
        again = c.decide(check(611.1, skk="attack|Sanctuary|Raider|3"), CONTACTS, [], now=late + 60)
        assert again is not None and again.name == "Piper"
        assert "did not pick up" in c.take_missed("Piper")

    def test_a_contact_the_game_could_not_find_does_not_ring_again(self, tmp_path):
        """A companion from a mod whose place in the load order moved: the stored id points at nothing, the ring
        played for a call the game then dropped, and the same caller rang again the next day."""
        c = _calls(tmp_path)
        book = {"Piper": dict(CONTACTS["Piper"])}
        o = c.decide(check(611, skk="attack|Sanctuary|Raider|4"), book, [], now=0)
        assert o is not None and o.name == "Piper"
        c.mark_unresolved("Piper")
        assert c.decide(check(612, skk="attack|Sanctuary|Gunner|5"), book, [], now=5000) is None
        assert _calls(tmp_path).decide(check(613, skk="attack|Sanctuary|Gunner|5"), book, [], now=9000) is None

    def test_meeting_them_again_brings_their_calls_back(self, tmp_path):
        c = _calls(tmp_path)
        book = {"Piper": dict(CONTACTS["Piper"])}
        c.decide(check(611, skk="attack|Sanctuary|Raider|4"), book, [], now=0)
        c.mark_unresolved("Piper")
        book["Piper"]["dial_ref_id"] = "55" + book["Piper"]["dial_ref_id"][2:]     # seen again: the id as it is now
        o = c.decide(check(612, skk="attack|Sanctuary|Gunner|5"), book, [], now=5000)
        assert o is not None and o.name == "Piper" and o.dial_ref_id.startswith("55")

    def test_meeting_them_with_the_same_id_brings_their_calls_back_too(self, tmp_path):
        """Not every caller the game fails to find has a wrong id: far away and unloaded, some are just not there
        to be found. Talking to them face to face shows the id is good."""
        c = _calls(tmp_path)
        book = {"Piper": dict(CONTACTS["Piper"])}
        c.decide(check(611, skk="attack|Sanctuary|Raider|4"), book, [], now=0)
        c.mark_unresolved("Piper")
        c.note_talked(["Piper"], 611.5)
        o = c.decide(check(612, skk="attack|Sanctuary|Gunner|5"), book, [], now=5000)
        assert o is not None and o.name == "Piper"

    def test_a_settler_reported_unresolved_is_never_offered_again(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(611, skk="attack|Starlight Drive-In|Raider|4"), CONTACTS, [SETTLER], now=0)
        assert o is not None and o.name == "Felicia Bright"
        c.mark_unresolved("Felicia Bright")            # the game's next check: no actor for them
        assert c.pending is None                        # the ring still open is withdrawn
        assert c.decide(check(612, skk="attack|Starlight Drive-In|Gunner|5"), CONTACTS, [SETTLER], now=5000) is None
        # the list survives a restart
        c2 = _calls(tmp_path)
        assert c2.decide(check(613, skk="attack|Starlight Drive-In|Gunner|5"), CONTACTS, [SETTLER], now=9000) is None


class TestWhereTheCallBelongs:

    def test_a_missed_call_is_filed_under_its_own_world(self, tmp_path):
        c = _calls(tmp_path)
        o = c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0, world_id="first")
        assert o is not None
        # a save of another playthrough was loaded before the ring timed out
        c.decide(check(12.0), CONTACTS, [], now=ANSWER_WINDOW_SECONDS + 60, world_id="second")
        assert c.take_missed("Piper", "second") == ""
        assert "did not pick up" in c.take_missed("Piper", "first")

    def test_people_of_another_playthrough_do_not_call(self, tmp_path):
        c = _calls(tmp_path)
        elsewhere = {n: dict(e, last_seen_world="first") for n, e in CONTACTS.items()}
        settler = SimpleNamespace(**dict(vars(SETTLER), last_seen_world="first"))
        assert c.decide(check(611, skk="warning|Starlight Drive-In"), elsewhere, [settler], now=0,
                        world_id="second") is None
        assert c.decide(check(611.1, skk="warning|Starlight Drive-In"), elsewhere, [settler], now=10,
                        world_id="first").name == "Felicia Bright"


class TestARingWithdrawn:

    def test_a_dead_caller(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        c.withdraw("Piper", "the caller is dead")
        assert c.pending is None
        c.decide(check(610.01), CONTACTS, [], now=ANSWER_WINDOW_SECONDS + 60)
        assert c.take_missed("Piper") == ""

    def test_face_to_face_with_the_caller(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        c.note_talked(["Piper"], 610)
        assert c.pending is None
        c.decide(check(610.01), CONTACTS, [], now=ANSWER_WINDOW_SECONDS + 60)
        assert c.take_missed("Piper") == ""

    def test_blocked_while_it_rang(self, tmp_path):
        from src.incoming_calls import set_blocked
        c = _calls(tmp_path)
        o = c.decide(check(610, skk="attack|Sanctuary|Raider|5"), CONTACTS, [], now=0)
        set_blocked(str(tmp_path), "Piper", True)
        assert c.answer(str(int(o.dial_ref_id, 16)), now=5) is None


class TestASettlerFromALightPlugin:

    def test_answered_by_the_full_id(self, tmp_path):
        c = _calls(tmp_path)
        light = SimpleNamespace(**dict(vars(SETTLER), ref_id="0003AB", console_ref_id="FE0123AB"))
        o = c.decide(check(611, skk="warning|Starlight Drive-In"), CONTACTS, [light], now=0)
        assert o.persona["settler_full"] == "FE0123AB"
        assert c.answer(str(0xFE0123AB - 0x100000000), now=5) is o


class TestWhyACheckInCallerRings:
    """Three check-in callers in one afternoon opened the same way: how long it had been, then a joke about the
    player being eaten by a mirelurk. Each call now has an angle of its own, and that opener is named as the
    one not to use."""

    def test_calls_differ_in_their_reason(self):
        from types import SimpleNamespace
        from src.incoming_calls import checkin_text, CHECKIN_ANGLES
        texts = {checkin_text("Piper", 14, SimpleNamespace(random=lambda r=r: r)) for r in (0.0, 0.35, 0.72, 0.99)}
        assert len(texts) == 4
        assert len(set(CHECKIN_ANGLES)) == len(CHECKIN_ANGLES) >= 8

    def test_with_something_real_to_ring_about_every_general_angle_can_still_come_up(self):
        # the quarter of calls that are not about a real event spread over ALL the general angles: before,
        # the roll was used as it came, and only the last quarter of the angles could come up
        from types import SimpleNamespace
        from src.incoming_calls import checkin_text, CHECKIN_ANGLES, REAL_HOOK_CHANCE
        hooks = ["You heard that Gunners attacked Sanctuary Hills: ask whether everyone came through it."]
        seen = set()
        for i in range(40):
            r = REAL_HOOK_CHANCE + (1 - REAL_HOOK_CHANCE) * i / 40
            text = checkin_text("Piper", 14, SimpleNamespace(random=lambda r=r: r), hooks)
            assert "Gunners" not in text
            seen |= {a for a in CHECKIN_ANGLES if a in text}
        assert seen == set(CHECKIN_ANGLES), set(CHECKIN_ANGLES) - seen

    def test_the_opener_everyone_reaches_for_is_ruled_out(self):
        from types import SimpleNamespace
        from src.incoming_calls import checkin_text
        for r in (0.0, 0.5, 0.99):
            text = checkin_text("Deacon", 16, SimpleNamespace(random=lambda r=r: r))
            assert "Do not open with how long it has been" in text and "eaten" in text
            assert "mirelurk" not in text.lower() and "16 days" in text


class TestTheCallerKnowsWhereTheyHaveBeen:

    def test_where_the_caller_was_last_seen_goes_to_what_they_ring_about(self, tmp_path):
        c = _calls(tmp_path)
        asked = []
        c.hooks_for = lambda *args: asked.append(args) or []
        c.decide(check(600.2), CONTACTS, [], now=0)
        o = c.decide(check(603.4, followers="Piper"), CONTACTS, [], now=200)
        assert o.name == "Cait"
        assert asked and asked[-1][3] == "Cait" and asked[-1][4] == "Nakano Residence"


class TestNobodyRadiosFromTheSamePlace:
    """MacCready rang to check in from Sanctuary while the player stood in Sanctuary - "We're standing right here."
    A check-in comes from someone who is somewhere else."""

    def test_one_at_the_players_settlement_does_not_check_in(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600.2), CONTACTS, [], now=0, player_at="Nakano Residence")
        o = c.decide(check(605.0), CONTACTS, [], now=100, player_at="Nakano Residence")
        assert o is not None and o.name == "Piper"            # Cait is at Nakano Residence, where the player is

    def test_with_the_place_unknown_anyone_may(self, tmp_path):
        c = _calls(tmp_path)
        c.decide(check(600.2), CONTACTS, [], now=0)
        o = c.decide(check(603.4, followers="Piper"), CONTACTS, [], now=200)
        assert o.name == "Cait"
