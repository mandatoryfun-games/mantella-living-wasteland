"""What three independent reviews found in the open-mic work, each pinned by a test before it was fixed.

The reviewers read the server, the game's scripts and the tests without having seen how they were built, briefed
on the kinds of fault that had got through before: a reply made and thrown away, state carried over from another
conversation, rules that fire on ordinary speech, threads nobody stops.
"""
import copy
import logging
import threading
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import flight_command as fc
from src.http.communication_constants import communication_constants as cc
from src.idle_mic import IdleMic
from src.light_start import KEY_ACTOR_LIGHT, KEY_LIGHT_START, LightStart
from src.live_link import LiveLink
from src.open_mic_rules import called_by_name, hails
from tests.test_flight_from_the_players_line import cockpit, scripted_game_manager  # noqa: F401  (fixtures)
from tests.test_open_mic_join import LYDIA, called  # noqa: F401  (fixture)
from tests.test_stt_capture import go_quiet, mic, speak  # noqa: F401  (the capture harness)

PIPER, NICK, BOB, SETTLER = "00002F1E", "00002F25", "000028F6", "FF001A65"
T0 = datetime(2026, 12, 3, 15, 0, 0)


def npc(ref, name, hears=True, follower=False, degrees=40.0):
    return {"ref": ref, "name": name, "distance": 2.0 if hears else 25.0, "degrees": degrees, "in_cone": degrees < 15,
            "hears": hears, "follower": follower, "in_convo": False, "dead": False, "speaker": True}


def picture(*npcs, look=None, ids=(), player_in=False):
    return {"v": 12, "look": look, "menus": [], "open_mic_start": True,
            "convo": {"player_in": player_in, "ids": list(ids)}, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)
        self.left: list[str] = []
        self.ended = 0
        self.link.on_left = self.left.append
        self.link.on_walked_away = lambda: setattr(self, "ended", self.ended + 1)

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text, idle=True):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=idle)


@pytest.fixture
def w():
    return World()


# --- a light start must not inherit another conversation's moment ------------------------------------------------

class TestALightStartDoesNotInheritACall:
    """After a handset call, the next start by voice was completed from the call's own context: "this is a radio
    call" came with it, the switchboard opened, and the first words went down the line as a hail."""

    def _after(self, values):
        light = LightStart()
        light.apply({cc.KEY_ACTORS: [], cc.KEY_CONTEXT: {
            cc.KEY_CONTEXT_LOCATION: "Sanctuary", cc.KEY_CONTEXT_TIME: 14,
            cc.KEY_CONTEXT_CUSTOMVALUES: dict(values, mantella_weather="clear")}})
        r = {cc.KEY_ACTORS: [], cc.KEY_CONTEXT: {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: []}}
        light.apply(r)
        return r[cc.KEY_CONTEXT]

    @pytest.mark.parametrize("key", [cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL, cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_INCOMING,
                                     cc.KEY_CONTEXT_IS_FLYING, cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE,
                                     cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE])
    def test_what_was_true_only_of_that_moment_is_left_behind(self, key):
        ctx = self._after({key: True})
        assert key not in (ctx.get(cc.KEY_CONTEXT_CUSTOMVALUES) or {})

    def test_the_place_and_the_rest_still_stand_in(self):
        ctx = self._after({cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True})
        assert ctx[cc.KEY_CONTEXT_LOCATION] == "Sanctuary"
        assert ctx[cc.KEY_CONTEXT_CUSTOMVALUES]["mantella_weather"] == "clear"


# --- the words that start a conversation are never answered into the void -----------------------------------------

class TestTheOpeningLinesAnswerReachesTheGame:
    """The opening words are answered ahead of the game's first request and that reply was thrown away - right
    for an ordinary line, whose answer waits in the queue, but "What's the plan?" and "give me a recap" are
    answered with a line that only that reply carries: silence."""

    def test_a_reply_that_carries_a_line_is_what_the_first_request_gets(self, called, monkeypatch):
        gm, stt, link, asked, start, lydia = called
        talk = gm._GameStateManager__talk
        talk.opening_line, talk.opening_answered = "Give me a recap", False
        line = {cc.KEY_REPLYTYPE: cc.KEY_REPLYTYPE_NPCTALK,
                cc.KEY_REPLYTYPE_NPCTALK: {cc.KEY_ACTOR_SPEAKER: "Guard", cc.KEY_ACTOR_LINETOSPEAK: "Last time..."}}
        monkeypatch.setattr(gm, "player_input", lambda request: copy.deepcopy(line))
        cont = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION, cc.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1}
        reply = gm.continue_conversation(cont)
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_NPCTALK
        assert reply[cc.KEY_REPLYTYPE_NPCTALK][cc.KEY_ACTOR_LINETOSPEAK] == "Last time..."

    def test_it_is_given_once(self, called, monkeypatch):
        gm, stt, link, asked, start, lydia = called
        talk = gm._GameStateManager__talk
        talk.opening_line, talk.opening_answered = "Give me a recap", False
        line = {cc.KEY_REPLYTYPE: cc.KEY_REPLYTYPE_NPCTALK,
                cc.KEY_REPLYTYPE_NPCTALK: {cc.KEY_ACTOR_SPEAKER: "Guard", cc.KEY_ACTOR_LINETOSPEAK: "Last time..."}}
        monkeypatch.setattr(gm, "player_input", lambda request: copy.deepcopy(line))
        gm._answer_opening_line(talk)
        assert gm._take_opening_reply(talk) is not None
        assert gm._take_opening_reply(talk) is None


# --- what a tool says aloud, and the player repeating it ----------------------------------------------------------

class TestThePlayerMayRepeatWhatTheGuideSaid:
    """A guide says "say bye or see you later to end it" - and the player's "See you later", a moment after, was
    dropped as the guide's own words for half a minute. The words are the tool's only while it is speaking them."""

    GUIDE = "Say bye or see you later to end it."

    def test_while_it_plays_the_words_are_the_tools(self, w):
        w.link.spoken_aloud(self.GUIDE, seconds=4.0)
        w.t += timedelta(seconds=3)
        assert w.link.is_spoken_aloud("say bye or see you later to end it")

    def test_a_moment_after_it_ended_they_are_the_players(self, w):
        w.link.spoken_aloud(self.GUIDE, seconds=4.0)
        w.t += timedelta(seconds=4.0 + LiveLink.SPOKEN_ALOUD_AFTER + 0.5)
        assert not w.link.is_spoken_aloud("See you later")

    def test_with_no_length_given_it_is_reckoned_from_the_words(self, w):
        w.link.spoken_aloud(self.GUIDE)
        w.t += timedelta(seconds=2)
        assert w.link.is_spoken_aloud("say bye or see you later to end it")
        w.t += timedelta(seconds=LiveLink.SPOKEN_ALOUD_SECONDS)
        assert not w.link.is_spoken_aloud("say bye or see you later to end it")

    def test_the_route_takes_the_length(self, default_mantella_route, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", link)
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        client = TestClient(app)
        assert client.post("/live/spoken", json={"text": self.GUIDE, "seconds": 4.0}).json() == {"ok": True}
        assert link.is_spoken_aloud("say bye or see you later to end it")

    def test_the_tools_words_then_the_players_own(self, w):
        w.link.spoken_aloud(self.GUIDE, seconds=4.0)
        assert w.link.without_spoken_aloud("Say bye or see you later to end it Where did he go") == "Where did he go"

    def test_the_players_own_then_the_tools(self, w):
        w.link.spoken_aloud(self.GUIDE, seconds=4.0)
        assert w.link.without_spoken_aloud("Where did he go say bye or see you later to end it") == "Where did he go"


# --- one listener for one server ------------------------------------------------------------------------------------

class TestANewServerStopsTheOldListener:
    """Saving the settings builds the server's manager anew; the old one's idle microphone went on listening,
    for ever, beside the new one: every sentence heard twice."""

    def test_the_one_before_is_stopped(self, skyrim, default_chat_manager, default_config, english_language_info,
                                       llm_client):
        from src.game_manager import GameStateManager
        first = GameStateManager(skyrim, default_chat_manager, default_config, english_language_info, llm_client,
                                 "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
        first.idle_mic.start()
        second = GameStateManager(skyrim, default_chat_manager, default_config, english_language_info, llm_client,
                                  "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
        assert first.idle_mic._stopped is True and second.idle_mic._stopped is False


class TestNoMicrophone:
    """With no input device the listener tried to open one, and restarted the sound system, three times a second."""

    def test_it_waits_before_trying_again(self):
        class NoMic:
            is_listening = False
            starts = 0

            def start_listening(self, prompt=""):
                self.starts += 1

            def stop_listening(self, between_turns=False):
                pass

        mic_, clock = NoMic(), [1000.0]
        idle = IdleMic(get_stt=lambda: mic_, in_conversation=lambda: False, link_fresh=lambda: True,
                       now=lambda: clock[0])
        for _ in range(20):
            idle.step()
            clock[0] += 0.25
        assert mic_.starts == 1
        clock[0] += IdleMic.NO_MIC_SECONDS
        idle.step()
        assert mic_.starts == 2


# --- names --------------------------------------------------------------------------------------------------------

class TestASettlerNamedLater:
    """The plugin sees a settler before Mantella has named them; "nobody by that id" was remembered for the
    whole session, and "Deacon, come here" named nobody."""

    def test_the_name_is_asked_after_again(self, w):
        names: dict = {}
        w.link.alias_for = names.get
        w.hold(picture(npc(SETTLER, "Settler")), 2)
        names[SETTLER] = "Deacon Nye"
        w.t += timedelta(seconds=LiveLink.ALIAS_RETRY_SECONDS + 1)
        w.hold(picture(npc(SETTLER, "Settler")), 1)
        w.say("Hey Deacon")
        assert w.link.take_order() == {"ref": SETTLER, "said": "Hey Deacon"}


class TestAWordThatIsAlsoAName:
    """"Raider!" shouted at one, "Idiot!" with a carrier of that name in earshot: a call by name, in the rules."""

    @pytest.mark.parametrize("name, text", [("Raider", "Raider!"), ("Synth", "Synth!"), ("Settler", "Settler"),
                                            ("Idiot", "Idiot!")])
    def test_shouted_on_its_own_it_calls_nobody(self, name, text):
        assert not called_by_name(name, text)

    @pytest.mark.parametrize("name, text", [("Settler", "Hey, settler."), ("Idiot", "Hey Idiot"),
                                            ("Idiot", "Idiot, where are you going?"), ("Raider", "Excuse me, raider")])
    def test_called_it_still_does(self, name, text):
        assert called_by_name(name, text)

    def test_an_ordinary_name_alone_is_a_call_as_before(self):
        assert called_by_name("Bob", "Bob!") and called_by_name("Nick Valentine", "Nick?")


class TestAHailIsNotASentenceThatStartsWithHey:

    @pytest.mark.parametrize("text", ["Hey, you know what? Let's head out.", "Hey man, that's not what I meant.",
                                      "Hey, there's the bar.", "Hey you guys are slow today"])
    def test_said_to_the_one_being_spoken_with(self, text):
        assert not hails(text), text

    @pytest.mark.parametrize("text", ["Hey you", "Hey, you there!", "Hey there", "Hey mister, got a light?",
                                      "Hey dude, do you want our bourbon?", "Excuse me, where's the clinic?", "Hey."])
    def test_a_hail_still_is(self, text):
        assert hails(text), text


# --- the pilot ------------------------------------------------------------------------------------------------------

class TestThePilotIsNotToldHeMissedAnOrderInOrdinaryTalk:

    @pytest.fixture(autouse=True)
    def oakes(self):
        fc.set_pilot_names(["Pilot Oakes"])
        yield
        fc.set_pilot_names([])

    @pytest.mark.parametrize("text", ["Of course, thanks.", "How was the flight?", "Did you see any combat?",
                                      "This land is beautiful.", "Where did you learn to fly?",
                                      "That was some landing"])
    def test_talk_about_flying_is_not_an_order(self, text):
        assert not fc.sounds_like_an_order(text), text

    @pytest.mark.parametrize("text", ["fly sideways over the hills", "take off and do something",
                                      "do a barrel roll and fly sideways over the hills", "can you land on that roof?",
                                      "set a course for somewhere nice", "leave the combat zone quickly",
                                      "come and get us, then head home"])
    def test_an_order_he_does_not_know_still_sounds_like_one(self, text):
        assert fc.sounds_like_an_order(text), text

    @pytest.mark.parametrize("text", ["Oakes, how are you?", "Oakes, what's up?", "Oakes, I'm back.", "Thanks, Oakes",
                                      "Oakes?"])
    def test_a_few_words_to_him_are_not_garbled(self, text):
        assert not fc.garbled_to_the_pilot(text), text

    def test_one_made_up_word_to_him_is(self):
        assert fc.garbled_to_the_pilot("Oakes, Zirgolaz")


class TestTakeOffIsForThePilot:

    def test_with_others_about_only_the_bare_words_or_his_name(self):
        assert fc.takeoff_order("Take off", bare_only=True).plugin == "orbit"
        assert fc.takeoff_order("Lift off.", bare_only=True).plugin == "orbit"
        assert fc.takeoff_order("All right, take off then.", bare_only=True) is None
        assert fc.takeoff_order("Okay, go ahead and take off", bare_only=True) is None
        assert fc.takeoff_order("Okay, go ahead and take off").plugin == "orbit"

    def test_getting_up_there_is_not_taking_off(self):
        assert fc.takeoff_order("Okay, go ahead and get up there") is None

    def test_a_place_named_a_moment_ago_is_read_back_not_flown_past(self, cockpit):
        cockpit.say("What about Diamond City?")
        cockpit.say("Take off")
        assert cockpit.flights() == [], cockpit.flights()
        assert cockpit.held is not None and cockpit.held.destination.name == "Diamond City"


class TestBackToAPlaceNeedsThePlacesName:
    """"Let's get back to the point" was a flight request for a marker with "Point" in its name."""

    PLACES = ["Sanctuary", "Jamaica Plain", "Murkwater Construction Site", "The Castle", "Rayburn Point",
              "Gunners Camp", "Old North Church"]

    def place(self, text):
        found = fc.resolve_destination(text, self.PLACES)
        return found.name if found else None

    @pytest.mark.parametrize("text", ["Let's get back to the point.", "I can't wait to get back to camp.",
                                      "When did they return to the church?", "Go back to the point you made"])
    def test_one_word_of_a_name_is_not_the_place(self, text):
        assert self.place(text) is None, text

    @pytest.mark.parametrize("text, where", [("go back to Jamaica Plain", "Jamaica Plain"),
                                             ("head back to The Castle", "The Castle"),
                                             ("return to Rayburn Point", "Rayburn Point"),
                                             ("Actually, Flight of Merkwater construction site",
                                              "Murkwater Construction Site")])
    def test_the_name_itself_still_is(self, text, where):
        assert self.place(text) == where

    def test_the_old_wordings_are_as_they_were(self):
        assert self.place("fly to the castle") == "The Castle"
        assert self.place("take us to Sanctuary") == "Sanctuary"


# --- leaving ----------------------------------------------------------------------------------------------------------

class TestWhoIsNotInThePictureAtAll:
    """The plugin lists nobody beyond fifteen metres: someone walked away from has no row, not a row that says
    they cannot hear."""

    def test_one_of_several_gone_from_the_picture_leaves(self, w):
        w.hold(picture(npc(PIPER, "Piper"), npc(BOB, "Bob"), ids=[PIPER, BOB], player_in=True), 2)
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER, BOB], player_in=True), 22)
        assert w.left == [BOB]

    def test_everyone_gone_from_the_picture_ends_it(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER], player_in=True), 2)
        w.hold(picture(ids=[PIPER], player_in=True), 32)
        assert w.ended == 1


class TestAPauseIsNotTimeAway:
    """No picture comes while the game is paused; a minute in the menu counted as a minute out of earshot."""

    def test_the_pause_is_not_counted(self, w):
        gone = picture(npc(PIPER, "Piper"), npc(BOB, "Bob", hears=False), ids=[PIPER, BOB], player_in=True)
        w.hold(picture(npc(PIPER, "Piper"), npc(BOB, "Bob"), ids=[PIPER, BOB], player_in=True), 2)
        w.hold(gone, 5)
        w.t += timedelta(seconds=60)                    # paused
        w.hold(gone, 5)
        assert w.left == []
        w.hold(gone, 12)
        assert w.left == [BOB]


class TestWalkingAwayEndsItQuietly:
    """The parting word was written and voiced for a conversation the game had already closed."""

    def test_no_parting_word_is_asked_for(self, scripted_game_manager, example_start_conversation_request):
        from tests.test_conversation_flows import _dump
        gm = scripted_game_manager
        gm.start_conversation(_dump(example_start_conversation_request))
        talk = gm._GameStateManager__talk
        goodbyes = []
        talk.initiate_end_sequence = lambda: goodbyes.append(1)
        gm._open_mic_walked_away(wait=True)
        assert goodbyes == [] and talk.has_already_ended


# --- after a conversation the game ended ----------------------------------------------------------------------------

class TestAfterAConversationThatEndedWithoutGoodbye:
    """The one last spoken with stayed "the one being spoken with" after Mantella's conversation was over (the
    NPC ended it, or the game): the next words, said looking at someone else, started nothing."""

    def test_the_next_one_looked_at_is_spoken_to(self, w):
        w.hold(picture(npc(PIPER, "Piper", degrees=5.0), npc(NICK, "Nick Valentine"), look=PIPER, ids=[PIPER],
                       player_in=True), 2)
        w.say("So what's the story?", idle=False)
        w.hold(picture(npc(PIPER, "Piper"), npc(NICK, "Nick Valentine", degrees=5.0), look=NICK), 5)   # it ended
        w.say("What do you make of this?")
        assert w.link.take_order() == {"ref": NICK, "said": "What do you make of this?"}


# --- speech-to-text ------------------------------------------------------------------------------------------------

class TestTheLiveLinkIsToldOutsideTheMicrophonesLock:
    """Told inside it, the model's answer on "was that meant for them?" held the audio loop for up to a second
    and a half."""

    def test_the_lock_is_free_while_it_is_told(self, mic, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        held = []
        monkeypatch.setattr(link, "said", lambda *a, **k: held.append(mic._lock.locked()))
        monkeypatch.setattr(live_module, "live_link", link)
        mic.heard = ["Where did he go"]
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Where did he go"
        assert held == [False]


class TestTheIdleMicrophonesOwnPath:
    """Every real start by voice comes through said() with no word on who heard it: it asks the idle microphone's
    own mark. No test went that way."""

    def test_heard_by_the_idle_microphone_it_may_start_a_conversation(self, w):
        w.hold(picture(npc(PIPER, "Piper", degrees=5.0), look=PIPER))
        w.link.idle_holding = True
        w.link.said("Hey Piper", start=w.t - timedelta(seconds=1), end=w.t)
        assert w.link.take_order() == {"ref": PIPER, "said": "Hey Piper"}

    def test_heard_by_a_conversations_microphone_it_does_not(self, w):
        w.hold(picture(npc(PIPER, "Piper", degrees=5.0), look=PIPER))
        w.link.idle_holding = False
        w.link.said("Hey Piper", start=w.t - timedelta(seconds=1), end=w.t)
        assert w.link.take_order() is None


# --- the plugin's picture -------------------------------------------------------------------------------------------

class TestANameThatIsNotCleanText:
    """A name saved in an old encoding (an accent, a curly apostrophe) made the whole picture unreadable: refused,
    with nothing in either log, for as long as that person stood near."""

    def test_the_picture_is_taken_all_the_same(self, default_mantella_route, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", link)
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        body = (b'{"v": 12, "look": null, "menus": [], "open_mic_start": true, "convo": {"player_in": false, "ids": []},'
                b' "npcs": [{"ref": "00002F1E", "name": "Ren\x92e", "distance": 2.0, "degrees": 5.0, "in_cone": true,'
                b' "hears": true, "follower": false, "in_convo": false, "dead": false, "speaker": true}]}')
        answer = TestClient(app).post("/live", content=body).json()
        assert answer["ok"] is True and link.received == 1


class TestWhatSomeoneIsStillCallsThemInASentence:
    """The first cut of the rule above wanted a greeting before "Settler" every time: "Settler, you too" then
    called nobody, and someone spoken to that way never came into the conversation."""

    def test_with_more_said_it_is_a_call(self):
        assert called_by_name("Settler", "Settler, you too")
        assert called_by_name("Settler", "What do you think, settler?")
