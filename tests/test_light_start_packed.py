"""A start by voice goes to the server in a handful of calls: each person as one line of text.

Measured in game (scripts v190): the light start was sent 0.58 to 0.69 s after the order, and that time is the
script building the request - a dictionary and eight values for each person, a dictionary for the place, every
call a frame apart. Each person now goes as one line, "base id|form id|sex|player|race|voice|name", all of them in
one array, and this start's events in another: two calls where there were twenty-odd. The server unpacks them
into the light request it already knows how to complete.
"""
import copy
import pathlib
import re

import pytest

from src.http.communication_constants import communication_constants as cc
from src.light_start import KEY_ACTOR_LIGHT, KEY_LIGHT_EVENTS, KEY_LIGHT_PEOPLE, KEY_LIGHT_START, LightStart, unpack
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (a scripted model: no test reaches the model service)

PLAYER = "7|20|0|1|[Race <HumanRace (00013746)>]|[VoiceType <MaleBoston (0002F7C3)>]|Sebastian"
PIPER = "12062|12063|1|0|[Race <HumanRace (00013746)>]|[VoiceType <NPCFPiper (0001928A)>]|Piper"
SETTLER = "135246|-16727630|0|0|[Race <HumanRace (00013746)>]|[VoiceType <MaleEvenToned (00013AD2)>]|Settler"


def packed(*people, events=()):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_STARTCONVERSATION, KEY_LIGHT_PEOPLE: list(people),
            KEY_LIGHT_EVENTS: list(events)}


class TestTheLinesAreUnpacked:

    def test_each_person_becomes_a_light_actor(self):
        r = packed(PLAYER, PIPER)
        assert unpack(r) is True
        player, piper = r[cc.KEY_ACTORS]
        assert piper == {cc.KEY_ACTOR_BASEID: 12062, cc.KEY_ACTOR_REFID: 12063, cc.KEY_ACTOR_GENDER: 1,
                         cc.KEY_ACTOR_ISPLAYER: False, cc.KEY_ACTOR_RACE: "[Race <HumanRace (00013746)>]",
                         cc.KEY_ACTOR_VOICETYPE: "[VoiceType <NPCFPiper (0001928A)>]", cc.KEY_ACTOR_NAME: "Piper",
                         KEY_ACTOR_LIGHT: True}
        assert player[cc.KEY_ACTOR_ISPLAYER] is True and player[cc.KEY_ACTOR_NAME] == "Sebastian"

    def test_a_temporary_actor_keeps_its_number_as_the_game_sends_it(self):
        r = packed(PLAYER, SETTLER)
        unpack(r)
        assert r[cc.KEY_ACTORS][1][cc.KEY_ACTOR_REFID] == -16727630

    def test_a_name_may_hold_the_dividing_mark(self):
        r = packed(PLAYER, PIPER.replace("|Piper", "|Piper | the reporter"))
        unpack(r)
        assert r[cc.KEY_ACTORS][1][cc.KEY_ACTOR_NAME] == "Piper | the reporter"

    def test_the_events_are_this_starts_and_the_place_is_marked_to_be_completed(self):
        r = packed(PLAYER, PIPER, events=["The player sat down."])
        unpack(r)
        assert r[cc.KEY_CONTEXT] == {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: ["The player sat down."]}

    def test_the_packed_form_is_gone_afterwards(self):
        r = packed(PLAYER, PIPER)
        unpack(r)
        assert KEY_LIGHT_PEOPLE not in r and KEY_LIGHT_EVENTS not in r

    def test_a_line_that_cannot_be_read_is_left_out_not_a_fault(self):
        r = packed(PLAYER, "garbage", PIPER)
        unpack(r)
        assert [a[cc.KEY_ACTOR_NAME] for a in r[cc.KEY_ACTORS]] == ["Sebastian", "Piper"]

    def test_any_other_request_is_left_as_it_came(self):
        r = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_STARTCONVERSATION, cc.KEY_ACTORS: [{"x": 1}], cc.KEY_CONTEXT: {}}
        before = copy.deepcopy(r)
        assert unpack(r) is False and r == before

    def test_completing_it_takes_the_packed_form_too(self):
        light = LightStart()
        full = {cc.KEY_ACTORS: [{cc.KEY_ACTOR_BASEID: 12062, cc.KEY_ACTOR_REFID: 12063, cc.KEY_ACTOR_NAME: "Piper",
                                 cc.KEY_ACTOR_WORN: "Press Cap"}],
                cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: "Sanctuary", cc.KEY_CONTEXT_INGAMEEVENTS: []}}
        light.apply(full)
        r = packed(PLAYER, PIPER)
        assert light.apply(r) is True
        assert r[cc.KEY_ACTORS][1][cc.KEY_ACTOR_WORN] == "Press Cap"
        assert r[cc.KEY_CONTEXT][cc.KEY_CONTEXT_LOCATION] == "Sanctuary"


class TestTheServerStartsFromIt:

    def test_a_conversation_starts_and_knows_what_was_remembered(self, scripted_game_manager,
                                                                 example_start_conversation_request):
        from tests.test_conversation_flows import _dump
        gm = scripted_game_manager
        full = _dump(example_start_conversation_request)
        gm.start_conversation(copy.deepcopy(full))
        gm.end_conversation({})
        lines = []
        for a in full[cc.KEY_ACTORS]:
            lines.append("|".join(str(x) for x in (
                a[cc.KEY_ACTOR_BASEID], a[cc.KEY_ACTOR_REFID], a[cc.KEY_ACTOR_GENDER],
                1 if a.get(cc.KEY_ACTOR_ISPLAYER) else 0, a[cc.KEY_ACTOR_RACE], a[cc.KEY_ACTOR_VOICETYPE],
                a[cc.KEY_ACTOR_NAME])))
        start = {k: v for k, v in full.items() if k not in (cc.KEY_ACTORS, cc.KEY_CONTEXT)}
        start[KEY_LIGHT_PEOPLE], start[KEY_LIGHT_EVENTS] = lines, []
        reply = gm.start_conversation(start)
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED
        talk = gm._GameStateManager__talk
        assert len(talk.context.npcs_in_conversation.get_all_characters()) == len(full[cc.KEY_ACTORS])
        assert talk.context.location == full[cc.KEY_CONTEXT][cc.KEY_CONTEXT_LOCATION]


# --- the game's side (scripts v192): read, not run ---------------------------------------------------------------
_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _fn(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*(?:[\w\[\]]+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", code, re.S)
    assert m, name
    return m.group(0)


class TestTheGameSendsLines:

    CONV = _code("MantellaConversation.psc")

    def test_one_person_is_one_line_in_the_order_the_server_reads(self):
        f = _fn(self.CONV, "LightPerson")
        order = [f.index(x) for x in ("st.baseId", "st.refId", "st.sex", "isPlayer +", "st.raceName", "st.voiceName",
                                      "st.actorName")]
        assert order == sorted(order), f
        assert f.count('"|"') == 6

    @pytest.mark.parametrize("name", ["SendLightStartAhead", "sendTranscriptWithNewcomers"])
    def test_everyone_goes_in_one_array_and_the_events_in_another(self, name):
        f = _fn(self.CONV, name)
        assert re.search(r'F4SE_HTTP\.setStringArray\(handle,\s*"mantella_light_people",', f)
        assert re.search(r'F4SE_HTTP\.setStringArray\(handle,\s*"mantella_light_events",\s*_ingameEvents\)', f)
        assert "LightPerson(" in f

    @pytest.mark.parametrize("name", ["SendLightStartAhead", "sendTranscriptWithNewcomers"])
    def test_no_dictionary_is_built_for_anyone_or_for_the_place(self, name):
        f = _fn(self.CONV, name)
        assert "BuildActorLight(" not in f and "setNestedDictionariesArray(" not in f
        # (v198, v199 for a start) one small dictionary: the aircraft as it is now (a pilot who had landed said she
        # was in the air; a start by voice judged the opening words "not aboard")
        assert f.count("setNestedDictionary(") == 1 and 'setNestedDictionary(handle, "mantella_light_aircraft"' in f
        assert f.count("F4SE_HTTP.createDictionary()") <= 2     # the request itself, where it is made here
