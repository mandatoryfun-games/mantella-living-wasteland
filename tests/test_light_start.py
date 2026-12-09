"""A conversation started by voice opens light: the game sends who is in it and nothing else.

Measured: between the player speaking to someone and the game's start reaching the server, 7 to 10 s went to the
game's scripts reading each person's outfit, items, stock and job and the whole place - every answer from the
engine a frame away - before a word could be answered. A light start carries only who is in it (ids, name, sex,
race, voice). The server completes it from what it last knew: each person's details as the game last sent them in
full, and the place if it was seen lately. The full picture follows with the game's next request, while the first
line is spoken.
"""
import copy

import pytest

from src.http.communication_constants import communication_constants as cc
from src.light_start import LightStart, KEY_ACTOR_LIGHT, KEY_LIGHT_START
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (a scripted model: no test reaches the model service)

PIPER_FULL = {
    cc.KEY_ACTOR_BASEID: 0x2F1E, cc.KEY_ACTOR_REFID: 0x2F1F, cc.KEY_ACTOR_NAME: "Piper", cc.KEY_ACTOR_ISPLAYER: False,
    cc.KEY_ACTOR_GENDER: 1, cc.KEY_ACTOR_RACE: "[Race <HumanRace (00013746)>]",
    cc.KEY_ACTOR_VOICETYPE: "[VoiceType <NPCFPiper (0001928A)>]", cc.KEY_ACTOR_RELATIONSHIPRANK: 3,
    cc.KEY_ACTOR_ISINCOMBAT: False, cc.KEY_ACTOR_ISENEMY: False, cc.KEY_ACTOR_WORN: "Press Cap, Red Leather Trench Coat",
    cc.KEY_ACTOR_CUSTOMVALUES: {"mantella_actor_inventory": "aid:Stimpak x2"},
}
PIPER_LIGHT = {
    cc.KEY_ACTOR_BASEID: 0x2F1E, cc.KEY_ACTOR_REFID: 0x2F1F, cc.KEY_ACTOR_NAME: "Piper", cc.KEY_ACTOR_ISPLAYER: False,
    cc.KEY_ACTOR_GENDER: 1, cc.KEY_ACTOR_RACE: "[Race <HumanRace (00013746)>]",
    cc.KEY_ACTOR_VOICETYPE: "[VoiceType <NPCFPiper (0001928A)>]", KEY_ACTOR_LIGHT: True,
}
PLACE = {cc.KEY_CONTEXT_LOCATION: "Sanctuary", cc.KEY_CONTEXT_TIME: 14, cc.KEY_CONTEXT_INGAMEEVENTS: ["old event"]}


def request(actors, context):
    return {cc.KEY_ACTORS: copy.deepcopy(actors), cc.KEY_CONTEXT: copy.deepcopy(context)}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def light(clock):
    return LightStart(now=clock)


class TestWhoIsInIt:

    def test_a_person_seen_in_full_before_is_completed_from_then(self, light):
        light.apply(request([PIPER_FULL], PLACE))
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True})
        light.apply(r)
        piper = r[cc.KEY_ACTORS][0]
        assert piper[cc.KEY_ACTOR_WORN] == "Press Cap, Red Leather Trench Coat"
        assert piper[cc.KEY_ACTOR_CUSTOMVALUES] == {"mantella_actor_inventory": "aid:Stimpak x2"}
        assert piper[cc.KEY_ACTOR_RELATIONSHIPRANK] == 3

    def test_a_stranger_gets_what_the_loader_cannot_do_without(self, light):
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True})
        light.apply(r)
        piper = r[cc.KEY_ACTORS][0]
        assert piper[cc.KEY_ACTOR_ISINCOMBAT] is False and piper[cc.KEY_ACTOR_ISENEMY] is False
        assert piper[cc.KEY_ACTOR_RELATIONSHIPRANK] == 0
        assert cc.KEY_ACTOR_WORN not in piper                      # nothing known: nothing made up

    def test_what_the_light_start_itself_says_wins(self, light):
        light.apply(request([PIPER_FULL], PLACE))
        renamed = dict(PIPER_LIGHT, **{cc.KEY_ACTOR_NAME: "Piper Wright"})
        r = request([renamed], {KEY_LIGHT_START: True})
        light.apply(r)
        assert r[cc.KEY_ACTORS][0][cc.KEY_ACTOR_NAME] == "Piper Wright"

    def test_the_full_picture_that_follows_replaces_what_was_remembered(self, light):
        light.apply(request([PIPER_FULL], PLACE))
        changed = dict(PIPER_FULL, **{cc.KEY_ACTOR_WORN: "Vault 111 Jumpsuit"})
        light.apply(request([changed], PLACE))
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True})
        light.apply(r)
        assert r[cc.KEY_ACTORS][0][cc.KEY_ACTOR_WORN] == "Vault 111 Jumpsuit"

    def test_a_full_request_is_left_as_it_came(self, light):
        r = request([PIPER_FULL], PLACE)
        before = copy.deepcopy(r)
        light.apply(r)
        assert r == before


class TestWhereTheyAre:

    def test_the_place_seen_a_moment_ago_stands_in(self, light, clock):
        light.apply(request([PIPER_FULL], PLACE))
        clock.t += 60
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: ["The player sat down."]})
        light.apply(r)
        ctx = r[cc.KEY_CONTEXT]
        assert ctx[cc.KEY_CONTEXT_LOCATION] == "Sanctuary"
        assert ctx[cc.KEY_CONTEXT_INGAMEEVENTS] == ["The player sat down."]      # this start's own, not the old ones
        assert KEY_LIGHT_START not in ctx

    def test_a_place_seen_long_ago_does_not(self, light, clock):
        light.apply(request([PIPER_FULL], PLACE))
        clock.t += LightStart.PLACE_SECONDS + 1
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True})
        light.apply(r)
        assert cc.KEY_CONTEXT_LOCATION not in r[cc.KEY_CONTEXT]

    def test_with_no_place_known_the_events_go_alone(self, light):
        r = request([PIPER_LIGHT], {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: ["x"]})
        light.apply(r)
        assert r[cc.KEY_CONTEXT] == {cc.KEY_CONTEXT_INGAMEEVENTS: ["x"]}


class TestTheServerTakesALightStart:

    def test_the_conversation_starts_and_knows_what_was_remembered(self, scripted_game_manager,
                                                                   example_start_conversation_request):
        from tests.test_conversation_flows import _dump
        gm = scripted_game_manager
        full = _dump(example_start_conversation_request)
        gm.start_conversation(copy.deepcopy(full))
        gm.end_conversation({})
        light = copy.deepcopy(full)
        for actor in light[cc.KEY_ACTORS]:
            for key in (cc.KEY_ACTOR_RELATIONSHIPRANK, cc.KEY_ACTOR_ISINCOMBAT, cc.KEY_ACTOR_ISENEMY,
                        cc.KEY_ACTOR_CUSTOMVALUES, cc.KEY_ACTOR_WORN, cc.KEY_ACTOR_EQUIPMENT):
                actor.pop(key, None)
            actor[KEY_ACTOR_LIGHT] = True
        light[cc.KEY_CONTEXT] = {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: []}
        reply = gm.start_conversation(light)
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED
        talk = gm._GameStateManager__talk
        assert len(talk.context.npcs_in_conversation.get_all_characters()) == len(full[cc.KEY_ACTORS])
        assert talk.context.location == full[cc.KEY_CONTEXT][cc.KEY_CONTEXT_LOCATION]


# --- the game's side (scripts v188): read, not run ---------------------------------------------------------------
import pathlib
import re

_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _fn(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*(?:[\w\[\]]+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", code, re.S)
    assert m, name
    return m.group(0)


class TestTheGameSendsOnlyWhoIsInIt:

    CONV = _code("MantellaConversation.psc")

    def test_a_voice_start_is_a_light_one(self):
        f = _fn(_code("MantellaRepository.psc"), "OpenMicStart")
        assert "conversation.StartConversationLight(" in f

    def test_the_light_start_sets_its_mark_only_for_itself(self):
        f = _fn(self.CONV, "StartConversationLight")
        assert f.index("_lightStart = true") < f.index("StartConversation(") < f.index("_lightStart = false")

    def test_light_people_carry_identity_and_their_mark_and_nothing_slow(self):
        f = _fn(self.CONV, "BuildActorLight")
        for key in ("KEY_ACTOR_BASEID", "KEY_ACTOR_REFID", "KEY_ACTOR_NAME", "KEY_ACTOR_GENDER", "KEY_ACTOR_RACE",
                    "KEY_ACTOR_VOICETYPE", "KEY_ACTOR_ISPLAYER"):
            assert key in f, key
        assert '"mantella_actor_light"' in f
        assert "WornFor(" not in f and "BuildCustomActorValues(" not in f

    def test_the_light_place_is_its_mark_and_this_starts_events(self):
        f = _fn(self.CONV, "AddLightActorsAndContext")
        assert '"mantella_light_start"' in f and "KEY_CONTEXT_INGAMEEVENTS" in f
        assert "BuildContext()" not in f and "RefreshSettlementNow()" not in f

    def test_the_start_takes_the_light_way_when_marked(self):
        f = _fn(self.CONV, "StartConversation")
        assert re.search(r"if\s+sendLight\s+AddLightActorsAndContext\(handle\)\s+else\s+AddCurrentActorsAndContext\(handle\)", f)

    def test_the_first_request_after_it_goes_out_at_once_and_the_full_picture_follows(self):
        # the first continue fetches the answer: it carries the events alone; the full build is the next one's,
        # made while the first line plays
        f = _fn(self.CONV, "StartConversation")
        after = f[f.index("AddLightActorsAndContext(handle)"):]
        assert "MarkFullRequestSent()" in after
        assert "_firstContinueSent = false" in after


class TestTheServerHearsOfItBeforeTheGameSetsUp:
    """Measured: between the order to start and the start reaching the server, the game spent 0.85 to 0.93 s
    adding the two to the conversation (the quest that makes them stand and talk is stopped, reset and started)
    and 0.12 s on follow and drink checks - all before sending anything. A start by voice sends first: who is in
    it is known from the order, and the server answers while the game sets up."""

    CONV = _code("MantellaConversation.psc")

    def test_a_light_start_is_sent_before_anyone_is_added(self):
        f = _fn(self.CONV, "StartConversation")
        assert re.search(r"if\s+sendLight\s+sentAhead\s*=\s*SendLightStartAhead\(handle,\s*actorsToStartConversationWith\)", f)
        assert f.index("SendLightStartAhead(") < f.index("AddActors(actorsToStartConversationWith)")

    def test_it_carries_who_is_in_it_from_the_order_and_this_starts_events(self):
        f = _fn(self.CONV, "SendLightStartAhead")
        # (v192) each person one line, the events beside them: tests/test_light_start_packed.py
        assert "LightPerson(people[i])" in f and '"mantella_light_people"' in f
        assert '"mantella_light_events", _ingameEvents' in f and "repository.TakeEarlierFor(people)" in f
        assert "KEY_REQUESTTYPE_STARTCONVERSATION" in f and "mantella_worldid" in f and "KEY_INPUTTYPE" in f
        for slow in ("AddActors(", "CauseReassignmentOfParticipantAlias(", "BuildContext()", "RestoreDrunk("):
            assert slow not in f, slow

    def test_the_first_request_after_it_goes_out_at_once(self):
        f = _fn(self.CONV, "SendLightStartAhead")
        after = f[f.index("sendHTTPRequest("):]
        assert "MarkFullRequestSent()" in after and "_firstContinueSent = false" in after

    def test_those_added_afterwards_are_the_ones_the_start_named(self):
        # adding them counts as a change of cast; left so, every line of the first reply rebuilt everyone
        f = _fn(self.CONV, "StartConversation")
        after = f[f.index("AddActors(actorsToStartConversationWith)"):]
        assert re.search(r"if\s+sentAhead\s*&&\s*_castGen\s*==\s*castBefore\s*\+\s*1\s+_castGenAtFull\s*=\s*_castGen\s+endif", after)

    def test_it_is_not_sent_a_second_time(self):
        f = _fn(self.CONV, "StartConversation")
        tail = f[f.index("RestoreDrunk()"):]
        assert re.search(r"if\s+sentAhead\b.*?return\s+endif", tail, re.S)
        assert tail.index("if sentAhead") < tail.index("sendHTTPRequest(")

    def test_when_nobody_could_be_added_after_all_the_server_is_told_it_is_over(self):
        f = _fn(self.CONV, "StartConversation")
        refused = f[f.index("if Participants.GetSize() < 2"):f.index("FollowCheckIfFollowed()")]
        assert re.search(r"if\s+sentAhead\s+EndConversation\(\)\s+return\s+endif", refused)
