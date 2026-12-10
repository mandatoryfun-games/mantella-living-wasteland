"""Open mic, phase 3, the first part: speaking to someone starts the conversation - no grip.

Between conversations the idle microphone hears the player; when what was said is for someone (named, or looked
at), the server hands the MantellaGazeVR plugin an order with its next answer - talk to this one, the player said
this - and the game starts the conversation. The plugin says whether this is wanted (its ini, bOpenMicStart); with
it off, or with a conversation running, or said to nobody, no order is given.
"""
import logging
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.live_link import LiveLink

PIPER, NICK = "00002F1F", "00002F25"
T0 = datetime(2026, 12, 3, 14, 0, 0)


def npc(ref, name, hears=True, in_convo=False):
    return {"ref": ref, "name": name, "distance": 2.0, "degrees": 5.0, "in_cone": True, "hears": hears,
            "follower": False, "in_convo": in_convo, "dead": False, "speaker": True}


def picture(*npcs, look=None, ids=(), player_in=False, starts=True, menus=()):
    return {"v": 12, "look": look, "menus": list(menus), "open_mic_start": starts,
            "convo": {"player_in": player_in, "ids": list(ids)}, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text, idle=True):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=idle)


@pytest.fixture
def w():
    return World()


class TestWhenAnOrderIsGiven:

    def test_said_to_the_one_looked_at_with_nothing_running(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        assert w.link.take_order() == {"ref": PIPER, "said": "Got a minute?"}

    def test_an_order_is_given_once(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        w.link.take_order()
        assert w.link.take_order() is None

    def test_said_by_name_while_looking_elsewhere(self, w):
        w.hold(picture(npc(PIPER, "Piper"), npc(NICK, "Nick Valentine"), look=PIPER))
        w.say("Nick, over here")
        assert w.link.take_order()["ref"] == NICK

    def test_said_to_nobody_gives_none(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=None))
        w.say("Where did I put that")
        assert w.link.take_order() is None

    def test_not_while_mantella_has_a_conversation(self, w):
        w.hold(picture(npc(PIPER, "Piper", in_convo=True), look=PIPER, ids=[PIPER], player_in=True))
        w.say("And another thing", idle=False)
        assert w.link.take_order() is None

    def test_not_from_speech_heard_inside_a_conversation(self, w):
        # the conversation's own microphone heard it: it is that conversation's line already
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?", idle=False)
        assert w.link.take_order() is None

    def test_not_when_the_plugin_says_it_is_off(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER, starts=False))
        w.say("Got a minute?")
        assert w.link.take_order() is None

    def test_a_goodbye_starts_nothing(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Goodbye")
        assert w.link.take_order() is None

    def test_an_order_nobody_took_goes_stale(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        w.t += timedelta(seconds=LiveLink.ORDER_SECONDS + 1)
        assert w.link.take_order() is None


class TestTheOrderRidesOnThePluginsAnswer:

    @pytest.fixture
    def client(self, default_mantella_route):
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        return TestClient(app)

    def test_the_answer_to_the_next_picture_carries_it(self, client, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", link)
        pic = picture(npc(PIPER, "Piper"), look=PIPER)
        assert client.post("/live", json=pic).json() == {"ok": True}
        link.said("Got a minute?", idle=True)
        answer = client.post("/live", json=pic).json()
        assert answer == {"ok": True, "open_mic": {"ref": PIPER, "said": "Got a minute?"}}
        assert client.post("/live", json=pic).json() == {"ok": True}


# --- the game's side (scripts v187): read, not run ---------------------------------------------------------------
import pathlib
import re

_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _fn(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?(?:function|event)\s+" + name + r"\b.*?^\s*end(?:function|event)", code, re.S)
    assert m, name
    return m.group(0)


class TestTheGameAsksThePlugin:
    """While no conversation runs the game asks the plugin four times a second whether the server ordered one, and
    starts it the way an arriving companion's greeting is started - the grip's checks kept."""

    def test_the_plugins_functions_are_declared_for_the_scripts(self):
        native = (_PAPYRUS / "MantellaGazeVR.psc").read_text(encoding="utf-8")
        assert re.search(r"(?i)^Scriptname MantellaGazeVR Native Hidden", native)
        assert re.search(r"(?i)Int Function GetVersion\(\) Global Native", native)
        assert re.search(r"(?i)Int Function TakeOpenMicTarget\(\) Global Native", native)

    def test_only_with_a_plugin_that_has_them(self):
        f = _fn(_code("MantellaListenerScript.psc"), "StartOpenMicWatch")
        assert re.search(r"MantellaGazeVR\.GetVersion\(\)\s*>=\s*12", f)

    def test_the_watch_is_set_at_every_load(self):
        assert "StartOpenMicWatch()" in _fn(_code("MantellaListenerScript.psc"), "OnPlayerLoadGame")

    def test_asked_only_while_nothing_runs_and_the_timer_is_set_again_first(self):
        f = _fn(_code("MantellaListenerScript.psc"), "Ontimer")
        branch = f[f.index("TimerID == OpenMicTimerID"):]
        branch = branch[:branch.index("elseif", 10)] if "elseif" in branch[10:] else branch
        assert branch.index("StartTimer(") < branch.index("TakeOpenMicTarget()")
        assert branch.index("!conversation.IsRunning()") < branch.index("TakeOpenMicTarget()")
        assert "repository.OpenMicStart(" in branch

    def test_the_start_keeps_the_grips_checks(self):
        f = _fn(_code("MantellaRepository.psc"), "OpenMicStart")
        assert "IsDead()" in f and "conversation.IsConversationalActor(" in f and "conversation.IsRunning()" in f
        assert f.index("conversation.Start()") < f.index("conversation.StartConversationLight(")
        assert "conversation.conversationIsEnding = false" in f


# --- what the player said is their first line -------------------------------------------------------------------
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: E402,F401  (the fixture)
from tests.test_conversation_flows import _dump  # noqa: E402
from tests.test_game_manager import setup_conversation  # noqa: E402


class TestWhatWasSaidIsTheFirstLine:
    """The player said it once, to nobody's microphone but the idle one: the conversation it started opens with
    it, and they are not asked to say it again."""

    def test_the_line_of_a_taken_order_waits_for_that_ones_conversation(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        w.link.take_order()
        assert w.link.opening_line_for([0x2F1F]) == "Got a minute?"
        assert w.link.opening_line_for([0x2F1F]) is None            # once

    def test_not_for_a_conversation_with_someone_else(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        w.link.take_order()
        assert w.link.opening_line_for([0x2F25]) is None

    def test_not_for_an_order_nobody_took(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        assert w.link.opening_line_for([0x2F1F]) is None

    def test_not_long_after(self, w):
        w.hold(picture(npc(PIPER, "Piper"), look=PIPER))
        w.say("Got a minute?")
        w.link.take_order()
        w.t += timedelta(seconds=LiveLink.OPENING_SECONDS + 1)
        assert w.link.opening_line_for([0x2F1F]) is None

    def test_a_temporary_actors_id_as_the_game_sends_it(self, w):
        # in game a settler's conversation started and their line was not carried over: the game sends a
        # temporary actor's form id (FF03B37F) as a negative number
        w.hold(picture(npc("FF03B37F", "Settler"), look="FF03B37F"))
        w.say("Put some clothes on")
        w.link.take_order()
        assert w.link.opening_line_for([0xFF03B37F - 2**32]) == "Put some clothes on"

    def test_a_named_actors_id_as_the_game_sends_it(self, w):
        w.hold(picture(npc("0002A82C", "Tina De Luca"), look="0002A82C"))
        w.say("Got any new stock")
        w.link.take_order()
        assert w.link.opening_line_for([174124]) == "Got any new stock"

    def test_the_conversation_opens_with_it(self, scripted_game_manager, example_start_conversation_request,
                                            example_continue_conversation_request):
        setup_conversation(scripted_game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = scripted_game_manager._GameStateManager__talk
        talk.opening_line = "Got a minute?"
        text, _, _ = talk.process_player_input("")
        assert text == "Got a minute?" and talk.opening_line is None

    def test_the_server_hands_the_line_to_the_conversation_it_started(self, scripted_game_manager, monkeypatch,
                                                                      example_start_conversation_request,
                                                                      example_continue_conversation_request):
        import src.live_link as live_module
        asked = []
        monkeypatch.setattr(live_module.live_link, "opening_line_for",
                            lambda refs: (asked.append(list(refs)), "Got a minute?")[1])
        setup_conversation(scripted_game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = scripted_game_manager._GameStateManager__talk
        # handed over at the start - and by now answered, with the game's first request
        assert asked and talk.opening_answered and talk.opening_line is None


class TestTheAnswerComesWithTheFirstRequest:
    """Started by voice, the game still went the long way round: told "the player's turn", it asked for the
    player's line and only then got the answer - two round trips for words the server already held. The first
    thing the game is given is the NPC's answer."""

    @pytest.fixture
    def started(self, scripted_game_manager, monkeypatch, example_start_conversation_request,
                example_continue_conversation_request):
        import src.live_link as live_module
        monkeypatch.setattr(live_module.live_link, "opening_line_for", lambda refs: "Got a minute?")
        gm = scripted_game_manager
        gm.start_conversation(_dump(example_start_conversation_request))
        return gm, _dump(example_continue_conversation_request)

    def test_the_first_reply_is_the_npcs_line_not_the_players_turn(self, started):
        from src.http.communication_constants import communication_constants as cc
        gm, cont = started
        first = gm.continue_conversation(cont)
        assert first[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_NPCTALK
        assert first.get(cc.KEY_REPLYTYPE_NPCTALK), "an NPC line, not an empty turn"

    def test_the_players_words_are_in_the_conversation_once(self, started):
        gm, cont = started
        gm.continue_conversation(cont)
        talk = gm._GameStateManager__talk
        said = [m for m in talk._Conversation__messages.get_openai_messages()
                if m.get("role") == "user" and "Got a minute?" in str(m.get("content"))]
        assert len(said) == 1

    def test_a_conversation_started_the_usual_way_still_begins_with_the_players_turn(
            self, scripted_game_manager, example_start_conversation_request, example_continue_conversation_request):
        from src.http.communication_constants import communication_constants as cc
        gm = scripted_game_manager
        gm.start_conversation(_dump(example_start_conversation_request))
        replies = []
        for _ in range(20):
            r = gm.continue_conversation(_dump(example_continue_conversation_request))
            replies.append(r[cc.KEY_REPLYTYPE])
            if r[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                break
        assert replies[-1] == cc.KEY_REPLYTYPE_PLAYERTALK
