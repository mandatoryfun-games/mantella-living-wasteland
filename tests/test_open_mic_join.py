"""Open mic, phase 3, the second part: calling someone brings them into the conversation that is running.

In game the player, talking with a companion, called to a man walking past - "Hey Bob, where you going?" - and the
companion answered that they were talking to the air: nobody is added to a running conversation by voice. Twice
before that the player had spoken OF him to the companion ("Here's Bob", "I'm not sure Bob can hear us though") and
the rules took each as said TO him: a name mentioned was a name called.

Decided with the player: a look alone brings nobody in (the head is turned to someone else as often as not). They
join when called - by name ("Hey Bob", "Bob, ...", "..., Bob?"), or hailed while looked at ("Hey you", "Excuse me",
"Hey, settler"). A follower too joins only when called.

The player's line is not answered by those already in it: the words go back to the game with who to bring in, the
game adds them and sends the words again with everyone in it, and the one called answers.
"""
import logging
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink
from src.open_mic_rules import called_by_name, hails

PIPER, NICK, BOB, SETTLER = "00002F1E", "00002F25", "000028F6", "FF00A1B2"
T0 = datetime(2026, 12, 3, 20, 0, 0)


def npc(ref, name, hears=True, in_convo=False, follower=False, degrees=40.0, distance=2.0):
    return {"ref": ref, "name": name, "distance": distance, "degrees": degrees, "in_cone": degrees < 15,
            "hears": hears, "follower": follower, "in_convo": in_convo, "dead": False, "speaker": True}


def picture(*npcs, look=None, ids=(), player_in=False, starts=True, menus=(), names=None):
    convo = {"player_in": player_in, "ids": list(ids)}
    if names:
        convo["names"] = names
    return {"v": 12, "look": look, "menus": list(menus), "open_mic_start": starts, "convo": convo, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text, idle=False):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=idle)

    def talking_with_piper(self, *others, look=PIPER, **kw):
        """Mantella's conversation: the player and Piper. The others stand near, not in it."""
        self.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=5.0), *others, look=PIPER, ids=[PIPER],
                          player_in=True, **kw))
        self.say("So what's the story today?")
        self.hold(picture(npc(PIPER, "Piper", in_convo=True), *others, look=look, ids=[PIPER], player_in=True, **kw))


@pytest.fixture
def w():
    return World()


@pytest.fixture
def live_lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith("LIVE")]


def said_line(lines, text):
    return next(l for l in lines() if l.startswith(f'LIVE open mic: "{text}"'))


class TestANameCalledIsNotANameMentioned:

    @pytest.mark.parametrize("text", [
        "Hey Bob, where you going?", "hey Bob", "Bob, where you going?", "Bob?", "Bob!", "Bob",
        "What do you think, Bob?", "So, Bob, what do you make of it?", "Excuse me, Bob.", "Hi Bob how are you",
        "Good evening, Bob.", "Thanks, Bob.",
    ])
    def test_called(self, text):
        assert called_by_name("Bob", text), text

    @pytest.mark.parametrize("text", [
        "He's singing today Here's Bob", "I'm not sure Bob can hear us though", "Bob is singing today",
        "Did you see what Bob did?", "That was Bob's idea.", "I was talking to Bob", "Bob can hear us",
    ])
    def test_only_mentioned(self, text):
        assert not called_by_name("Bob", text), text

    def test_a_name_of_two_words_is_called_by_either_or_both(self):
        assert called_by_name("Nick Valentine", "Nick, got a minute?")
        assert called_by_name("Nick Valentine", "Hey Valentine")
        assert called_by_name("Nick Valentine", "What do you say, Nick Valentine?")
        assert not called_by_name("Nick Valentine", "I heard Valentine took the case")

    def test_a_title_alone_calls_nobody_by_name(self):
        assert not called_by_name("Doctor Sun", "Hey doctor")

    def test_spoken_of_to_the_partner_it_stays_with_the_partner(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        for text in ("He's singing today Here's Bob", "I'm not sure Bob can hear us though"):
            w.say(text)
            assert "-> to Piper" in said_line(live_lines, text), said_line(live_lines, text)

    def test_called_it_goes_to_them(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        assert "-> to Bob (named)" in said_line(live_lines, "Hey Bob, where you going?")


class TestHailingTheOneLookedAt:

    @pytest.mark.parametrize("text", [
        "Hey you", "Hey, you there!", "Excuse me", "Excuse me, do you know where the clinic is?", "Hey, settler.",
        "Hello?", "Hey there", "Pardon me, miss", "Hey mister, got a light?", "Hey.",
        "Hey dude, do you want our bourbon?", "Hey mate", "Hey fella, over here",
    ])
    def test_a_hail(self, text):
        assert hails(text), text

    @pytest.mark.parametrize("text", [
        "Hey, let's go and see what's in the bar.", "Hello again to the bar", "That might be why they can hear it",
        "You there yet?", "Hi how are things", "What should I test now?",
    ])
    def test_not_a_hail(self, text):
        assert not hails(text), text

    def test_a_hail_goes_to_the_one_looked_at_though_the_partner_was_just_spoken_with(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        w.say("Excuse me, where's the clinic?")
        assert "-> to Bob (hailed)" in said_line(live_lines, "Excuse me, where's the clinic?")

    def test_a_settler_with_a_given_name_is_still_hailed_as_settler(self, live_lines):
        w = World()
        w.link.alias_for = lambda ref: "Charles Vane" if ref == SETTLER else None
        w.talking_with_piper(npc(SETTLER, "Settler", degrees=5.0), look=SETTLER)
        w.say("Hey, settler.")
        assert '-> to Settler "Charles Vane" (hailed)' in said_line(live_lines, "Hey, settler.")

    def test_an_ordinary_sentence_with_the_head_turned_stays_with_the_partner(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        w.say("Hey, let's go and see what's in the bar.")
        assert "-> to Piper (still with them)" in said_line(live_lines, "Hey, let's go and see what's in the bar.")

    def test_a_hail_with_nobody_looked_at_brings_nobody(self, w):
        w.talking_with_piper(npc(BOB, "Bob"), look=None)
        w.say("Excuse me")
        assert w.link.take_join("Excuse me") is None


class TestTheOneBeingSpokenWithCountsFromTheLastLineEitherSaid:
    """In game: the player spoke, the companion answered eight seconds later, and thirteen seconds after her line -
    twenty-one after the player's own - the player's next line went to a settler their head was turned to. The
    fifteen seconds were counted from the player's line alone."""

    def test_their_answer_keeps_them_the_partner(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=70.0))
        w.hold(picture(npc(PIPER, "Piper", in_convo=True), npc(BOB, "Bob"), look=PIPER, ids=[PIPER], player_in=True), 8)
        w.link.replied("002F1E")                                    # as Mantella knows her: its ref id
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=70.0), npc(BOB, "Bob", degrees=5.0), look=BOB,
                       ids=[PIPER], player_in=True), 13)
        w.say("I guess we could interview some of the guards")
        assert "-> to Piper (still with them)" in said_line(live_lines, "I guess we could interview some of the guards")

    def test_a_line_still_playing_counts_to_its_end(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=70.0))
        w.link.replied("002F1E", seconds=10.0)
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=70.0), npc(BOB, "Bob", degrees=5.0), look=BOB,
                       ids=[PIPER], player_in=True), 22)
        w.say("Right then")
        assert "-> to Piper (still with them)" in said_line(live_lines, "Right then")

    def test_without_an_answer_it_runs_from_the_players_line(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=70.0))
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=70.0), npc(BOB, "Bob", degrees=5.0), look=BOB,
                       ids=[PIPER], player_in=True), 21)
        w.say("What do you make of this?")
        assert "-> to Bob (looked at)" in said_line(live_lines, "What do you make of this?")

    def test_a_line_from_someone_not_spoken_with_changes_nothing(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob", degrees=70.0))
        w.hold(picture(npc(PIPER, "Piper", in_convo=True), npc(BOB, "Bob"), look=PIPER, ids=[PIPER], player_in=True), 8)
        w.link.replied("002F25")
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=70.0), npc(BOB, "Bob", degrees=5.0), look=BOB,
                       ids=[PIPER], player_in=True), 13)
        w.say("What do you make of this?")
        assert "-> to Bob (looked at)" in said_line(live_lines, "What do you make of this?")


class TestWhoIsBroughtIn:

    def test_one_called_by_name_who_is_not_in_it(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        assert w.link.join_wanted("Hey Bob, where you going?")
        assert w.link.take_join("Hey Bob, where you going?") == {"ref": BOB, "said": "Hey Bob, where you going?"}

    def test_once(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        w.link.take_join("Hey Bob, where you going?")
        assert not w.link.join_wanted("Hey Bob, where you going?")
        assert w.link.take_join("Hey Bob, where you going?") is None

    def test_it_is_said_in_the_log(self, w, live_lines):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        assert any("bringing Bob into the conversation (named)" in l for l in live_lines()), live_lines()

    def test_one_hailed_while_looked_at(self, w):
        w.talking_with_piper(npc(SETTLER, "Settler", degrees=5.0), look=SETTLER)
        w.say("Excuse me")
        assert w.link.take_join("Excuse me")["ref"] == SETTLER

    def test_a_look_alone_brings_nobody(self, w):
        w.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=70.0), npc(BOB, "Bob", degrees=5.0), look=BOB,
                       ids=[PIPER], player_in=True), 40)
        w.say("What do you make of this?")                          # long after: the rules send it to Bob
        assert not w.link.join_wanted("What do you make of this?")

    def test_a_name_only_mentioned_brings_nobody(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("I'm not sure Bob can hear us though")
        assert not w.link.join_wanted("I'm not sure Bob can hear us though")

    def test_someone_already_in_it_is_not_brought_in_again(self, w):
        w.talking_with_piper()
        w.say("Piper, what do you think?")
        assert not w.link.join_wanted("Piper, what do you think?")

    def test_a_follower_joins_only_when_called(self, w):
        w.talking_with_piper(npc(NICK, "Nick Valentine", follower=True))
        w.say("And then what happened?")
        assert not w.link.join_wanted("And then what happened?")
        w.say("Nick, what do you think?")
        assert w.link.take_join("Nick, what do you think?")["ref"] == NICK

    def test_another_line_is_not_taken_for_it(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        assert not w.link.join_wanted("Never mind")
        assert w.link.take_join("Never mind") is None

    def test_it_goes_stale(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Hey Bob, where you going?")
        w.t += timedelta(seconds=LiveLink.JOIN_SECONDS + 1)
        assert w.link.take_join("Hey Bob, where you going?") is None

    def test_not_with_nothing_running(self, w):
        w.hold(picture(npc(BOB, "Bob")))
        w.say("Hey Bob", idle=True)
        assert not w.link.join_wanted("Hey Bob")                    # that is a start, the plugin's order

    def test_not_into_a_conversation_the_player_is_not_in(self, w):
        w.hold(picture(npc(PIPER, "Piper", in_convo=True), npc(BOB, "Bob"), ids=[PIPER, NICK], player_in=False))
        w.say("Hey Bob")
        assert not w.link.join_wanted("Hey Bob")

    def test_not_into_a_radio_call(self, w):
        relay = "FF000A11"
        w.hold(picture(npc(BOB, "Bob"), ids=[relay], player_in=True, names={relay: "Mantella Radio"}))
        w.say("Hey Bob, you there?")
        assert not w.link.join_wanted("Hey Bob, you there?")

    def test_not_when_the_plugin_says_voice_starts_are_off(self, w):
        w.talking_with_piper(npc(BOB, "Bob"), starts=False)
        w.say("Hey Bob")
        assert not w.link.join_wanted("Hey Bob")

    def test_a_goodbye_brings_nobody(self, w):
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("Bye, Bob")
        assert not w.link.join_wanted("Bye, Bob")



# --- through the real game manager: a scripted microphone and model, the game's requests simulated -----------------
import copy

from src.http.communication_constants import communication_constants as cc
from tests.test_mic_turns import _player_input

LYDIA_REF = 0x000A2C94            # as the game sends it; the plugin's form id for her is 000A2C94
LYDIA = "000A2C94"
from src.live_link import KEY_OPEN_MIC_JOIN as OPEN_MIC_JOIN


class FakeLink:
    """The live link, as far as the game manager asks it: who a line calls into the conversation."""

    def __init__(self):
        self.join: dict | None = None
        self.replies: list[tuple[str, float]] = []

    def join_wanted(self, text):
        return bool(self.join and self.join["said"] == (text or "").strip())

    def take_join(self, text):
        join = self.join if self.join_wanted(text) else None
        if join:
            self.join = None
        return join

    def replied(self, ref_id, seconds=0.0):
        self.replies.append((str(ref_id), float(seconds or 0.0)))

    def __getattr__(self, name):            # everything else the server tells it: taken and dropped
        return lambda *a, **k: None


@pytest.fixture
def called(skyrim, default_config, english_language_info, llm_client, monkeypatch,
           example_start_conversation_request, example_continue_conversation_request):
    """A conversation between the player and a guard, by microphone, and a third who stands near."""
    import src.game_manager as gm_module
    import src.live_link as live_module
    from src.game_manager import GameStateManager
    from src.output_manager import ChatManager
    from tests.scripted_transcriber import ScriptedTranscriber
    from tests.test_conversation_flows import StubTTS, _dump
    default_config.advanced_actions_enabled = False
    link = FakeLink()
    monkeypatch.setattr(live_module, "live_link", link)
    asked: list[str] = []

    async def streaming_call(*args, messages=None, **kwargs):
        talk = messages.get_talk_only(include_system_generated_messages=True) if messages is not None else []
        asked.append(talk[-1].get_formatted_content() if talk else "")
        yield ("content", "Right.")
    monkeypatch.setattr(llm_client, "streaming_call", streaming_call)
    monkeypatch.setattr(llm_client, "request_call", lambda *a, **k: "Right.")
    monkeypatch.setattr(gm_module, "Transcriber", ScriptedTranscriber)
    chat = ChatManager(default_config, StubTTS(default_config), llm_client)
    gm = GameStateManager(skyrim, chat, default_config, english_language_info, llm_client,
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    start = _dump(example_start_conversation_request)
    start[cc.KEY_INPUTTYPE] = cc.KEY_INPUTTYPE_MIC
    for actor in start[cc.KEY_ACTORS]:
        # as in the game: the player and each person have their own reference
        actor[cc.KEY_ACTOR_REFID] = 0x14 if actor.get(cc.KEY_ACTOR_ISPLAYER) else 0x0001A2B3
    lydia = copy.deepcopy(next(a for a in start[cc.KEY_ACTORS] if not a.get(cc.KEY_ACTOR_ISPLAYER)))
    lydia[cc.KEY_ACTOR_NAME], lydia[cc.KEY_ACTOR_REFID], lydia[cc.KEY_ACTOR_BASEID] = "Lydia", LYDIA_REF, 0x000A2C8E
    cont = _dump(example_continue_conversation_request)
    gm.start_conversation(copy.deepcopy(start))
    for _ in range(200):                                   # the greeting, then the player's turn
        if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
            break
    yield gm, ScriptedTranscriber.last, link, asked, start, lydia
    if getattr(gm, "_GameStateManager__talk", None) is not None:
        try:
            gm.end_conversation({})
        except Exception:
            pass


def _names(gm):
    talk = gm._GameStateManager__talk
    return sorted(c.name for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character)


class TestTheLineWaitsForTheOneCalled:

    def test_the_words_go_back_to_the_game_with_who_to_bring_in(self, called):
        gm, stt, link, asked, start, lydia = called
        before = len(asked)
        link.join = {"ref": LYDIA, "said": "Hey Lydia, where are you going?"}
        stt.say("Hey Lydia, where are you going?")
        reply = gm.player_input(_player_input())
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS
        assert reply[cc.KEY_TRANSCRIBE] == "Hey Lydia, where are you going?"
        assert reply[OPEN_MIC_JOIN] == LYDIA_REF
        assert len(asked) == before, "those already in it were asked to answer a line called to someone else"

    def test_a_temporary_actor_goes_as_the_game_reads_it(self, called):
        gm, stt, link, asked, start, lydia = called
        link.join = {"ref": "FF00A1B2", "said": "Excuse me"}
        stt.say("Excuse me")
        assert gm.player_input(_player_input())[OPEN_MIC_JOIN] == 0xFF00A1B2 - 0x100000000

    def test_a_line_that_calls_nobody_is_answered_as_ever(self, called):
        gm, stt, link, asked, start, lydia = called
        stt.say("And another thing.")
        reply = gm.player_input(_player_input())
        assert OPEN_MIC_JOIN not in reply
        assert reply[cc.KEY_REPLYTYPE] != cc.KEY_REQUESTTYPE_TTS

    def _call_lydia(self, gm, stt, link, start, lydia, brought_in=True):
        link.join = {"ref": LYDIA, "said": "Hey Lydia, where are you going?"}
        stt.say("Hey Lydia, where are you going?")
        reply = gm.player_input(_player_input())
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + ([copy.deepcopy(lydia)] if brought_in else [])
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        return gm.player_input(back)

    def test_the_game_sends_them_and_they_are_in_it(self, called):
        gm, stt, link, asked, start, lydia = called
        assert _names(gm) == ["Guard"]
        self._call_lydia(gm, stt, link, start, lydia)
        assert _names(gm) == ["Guard", "Lydia"]

    def test_the_one_called_is_told_to_answer(self, called):
        gm, stt, link, asked, start, lydia = called
        before = len(asked)
        self._call_lydia(gm, stt, link, start, lydia)
        assert len(asked) == before + 1
        line = asked[-1]
        assert "Hey Lydia, where are you going?" in line.split("<events>", 1)[0]
        assert "Lydia" in line.split("<events>", 1)[1] and "called" in line and "answers" in line

    def test_when_the_game_did_not_bring_them_in_nothing_is_said_of_it(self, called):
        gm, stt, link, asked, start, lydia = called
        before = len(asked)
        self._call_lydia(gm, stt, link, start, lydia, brought_in=False)
        assert _names(gm) == ["Guard"]
        assert len(asked) == before + 1, "the player's line was answered by nobody"
        assert "Hey Lydia, where are you going?" in asked[-1]
        assert "<events>" not in asked[-1] or "called" not in asked[-1]


class TestCalledWhileSomeoneIsStillTalking:
    """In game four calls went unanswered - "Hey Curie" twice, "Hey Nick", "Hey there, what are you drinking?" -
    each said while the others were talking among themselves. Speech over a line is taken inside the request
    that fetches the next line, and the words-go-back reply made there was thrown away: the game never heard
    who to bring in, and the player's line was lost."""

    def test_the_words_still_go_back_to_the_game(self, called):
        import threading
        gm, stt, link, asked, start, lydia = called
        link.join = {"ref": LYDIA, "said": "Hey Lydia"}
        stt.say("Hey Lydia")                                        # heard while the next line is being fetched
        cont = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION, cc.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1}
        replies = []
        fetching = threading.Thread(target=lambda: replies.append(gm.continue_conversation(cont)), daemon=True)
        fetching.start()
        fetching.join(15)
        assert not fetching.is_alive(), "the request for the next line never came back"
        assert replies[0][cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS
        assert replies[0][cc.KEY_TRANSCRIBE] == "Hey Lydia" and replies[0][OPEN_MIC_JOIN] == LYDIA_REF

    def test_and_the_one_called_answers_when_they_come_back(self, called):
        gm, stt, link, asked, start, lydia = called
        link.join = {"ref": LYDIA, "said": "Hey Lydia"}
        stt.say("Hey Lydia")
        cont = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION, cc.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1}
        reply = gm.continue_conversation(cont)
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        gm.player_input(back)
        assert _names(gm) == ["Guard", "Lydia"]
        assert "Hey Lydia" in asked[-1] and "answers" in asked[-1]


class TestANameWithAParticle:
    """"Hey Tina, do you like Palmer?" five times, and Tina De Luca was never called: a name of three words
    counted only in full. "De" is no word of its own - she is Tina, and De Luca."""

    @pytest.mark.parametrize("text", [
        "Hey Tina, do you like Palmer?", "Hey Tina, how are you?", "Do you like the singer, Tina?",
        "How you doing, Tina?", "Hey Tina, have a drink", "Miss De Luca, a word?", "Hey, Tina DeLuca",
        "Here's a beer for you, Tina DeLuca",
    ])
    def test_called(self, text):
        assert called_by_name("Tina De Luca", text), text

    def test_a_place_name_of_three_words_still_counts_only_in_full(self):
        assert not called_by_name("Diamond City Security", "Hey Diamond, over here")
        assert not called_by_name("Diamond City Security", "Hey security")
        assert called_by_name("Diamond City Security", "Hey, Diamond City Security")

    def test_the_particle_alone_calls_nobody(self):
        assert not called_by_name("Tina De Luca", "Hey de, what")

    def test_called_in_from_the_bar(self, w):
        tina = "0001D9B4"
        w.talking_with_piper(npc(tina, "Tina De Luca"))
        w.say("Hey Tina, do you like Palmer?")
        assert w.link.take_join("Hey Tina, do you like Palmer?")["ref"] == tina


class TestALineHandedToTheGameIsToldToTheLiveLink:

    def test_who_spoke_and_for_how_long(self, called):
        gm, stt, link, asked, start, lydia = called
        stt.say("How are things?")
        gm.player_input(_player_input())
        cont = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION, cc.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1}
        for _ in range(200):
            if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK or link.replies:
                break
        talk = gm._GameStateManager__talk
        guard = next(c for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character)
        assert link.replies and link.replies[0][0] == str(guard.ref_id)
        assert link.replies[0][1] > 0, "the line's length was not passed on: a line still playing would not count"


class TestTheWordsComeBackLight:
    """The game sends the words back with who is in it now and nothing else (as a start by voice does): building
    every person and the whole place again would hold the answer up by seconds."""

    def test_the_newcomer_joins_and_the_rest_keep_what_was_known_of_them(self, called):
        from src.light_start import KEY_ACTOR_LIGHT, KEY_LIGHT_START
        gm, stt, link, asked, start, lydia = called
        link.join = {"ref": LYDIA, "said": "Excuse me"}
        stt.say("Excuse me")
        reply = gm.player_input(_player_input())
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = []
        for actor in copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]:
            for key in (cc.KEY_ACTOR_RELATIONSHIPRANK, cc.KEY_ACTOR_ISINCOMBAT, cc.KEY_ACTOR_ISENEMY,
                        cc.KEY_ACTOR_CUSTOMVALUES, cc.KEY_ACTOR_WORN, cc.KEY_ACTOR_EQUIPMENT):
                actor.pop(key, None)
            actor[KEY_ACTOR_LIGHT] = True
            back[cc.KEY_ACTORS].append(actor)
        back[cc.KEY_CONTEXT] = {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: []}
        gm.player_input(back)
        assert _names(gm) == ["Guard", "Lydia"]
        talk = gm._GameStateManager__talk
        assert talk.context.location == start[cc.KEY_CONTEXT][cc.KEY_CONTEXT_LOCATION]
        assert "Lydia" in asked[-1] and "answers" in asked[-1]


# --- the game's side (scripts v189): read, not run ---------------------------------------------------------------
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


class TestTheGameBringsThemIn:
    """The server is told first, as for a start by voice: adding someone restarts the quest that makes everyone
    stand and talk (0.85 s and more, measured), and the answer was held up by it."""

    CONV = _code("MantellaConversation.psc")

    def test_the_words_coming_back_say_who_to_bring_in(self):
        assert OPEN_MIC_JOIN == "mantella_open_mic_join"            # the name the game's scripts read
        assert re.search(r'int\s+callsIn\s*=\s*F4SE_HTTP\.getInt\(handle,\s*"mantella_open_mic_join",\s*0\)', self.CONV)
        assert re.search(r"if\s+callsIn\s*!=\s*0\s*&&\s*OpenMicJoin\(transcribe,\s*Game\.GetForm\(callsIn\)\s+as\s+Actor\)\s+"
                         r"else\s+sendTranscriptWithEvents\(transcribe\)", self.CONV)

    def test_only_into_a_running_conversation_the_player_is_in_and_never_a_call(self):
        f = _fn(self.CONV, "CanBeCalledIn")
        for check in ("_isRadioCall", "!IsRunning()", "!IsPlayerInConversation()", "who.IsDead()", "who == playerRef",
                      "Participants.Find(who) >= 0", "IsConversationalActor(who)"):
            assert check in f, check

    def test_one_who_cannot_be_called_in_changes_nothing(self):
        f = _fn(self.CONV, "OpenMicJoin")
        assert re.search(r"if\s+!CanBeCalledIn\(who\)\s+return\s+false\s+endif", f)
        assert f.index("CanBeCalledIn(who)") < f.index("sendTranscriptWithNewcomer(")

    def test_the_server_hears_before_they_are_added(self):
        f = _fn(self.CONV, "OpenMicJoin")
        assert f.index("sendTranscriptWithNewcomer(transcribe, who)") < f.index("AddActorsToConversation(")

    def test_the_one_added_afterwards_is_the_one_the_words_named(self):
        f = _fn(self.CONV, "OpenMicJoin")
        after = f[f.index("AddActorsToConversation("):]
        assert "_castGenAtFull = _castGen" in after

    def test_the_words_go_back_with_who_is_in_it_and_the_newcomer_and_nothing_slow(self):
        # (v196) one newcomer or several go the same way: sendTranscriptWithNewcomer hands its one on
        f = _fn(self.CONV, "sendTranscriptWithNewcomers")
        # (v192) each person one line: tests/test_light_start_packed.py
        assert "KEY_REQUESTTYPE_PLAYERINPUT, transcribe" in f and '"mantella_light_people"' in f
        assert "LightPerson(newcomers[j])" in f and "Participants.GetAt(" in f
        assert "AddCurrentActorsAndContext(" not in f and "CauseReassignmentOfParticipantAlias(" not in f

    def test_the_answer_is_fetched_at_once_and_the_full_picture_follows(self):
        f = _fn(self.CONV, "sendTranscriptWithNewcomers")
        after = f[f.index("sendHTTPRequest("):]
        assert "MarkFullRequestSent()" in after and "_firstContinueSent = false" in after


class TestSeveralOfThemCalledAtOnce:
    """In game: "Hey, Minutemen. What happens here?", said twice to three Minutemen standing there, called
    nobody - the speech went on to the companion - until "Hey, Minuteman" did. What several of them are called
    together calls one of them: the one looked at, else the nearest, as with one."""

    @pytest.mark.parametrize("text", [
        "Hey, Minutemen. What happens here?", "What are you reading there, Minutemen?", "Minutemen, over here!",
    ])
    def test_the_plural_of_what_they_are_calls_one_of_them(self, text):
        assert called_by_name("Minuteman", text), text

    def test_settlers_and_guards_too(self):
        assert called_by_name("Settler", "Hey settlers, gather round")
        assert called_by_name("Guard", "Evening, guards.")

    def test_spoken_of_they_are_not_called(self):
        assert not called_by_name("Minuteman", "Looks like the Minutemen")
        assert not called_by_name("Settler", "The settlers are doing well")

    def test_a_given_name_has_no_plural(self):
        assert not called_by_name("Bob", "Hey Bobs")
        assert not called_by_name("Piper", "Hey pipers")

    @pytest.mark.parametrize("text", ["Hey, settlers.", "Hey guards", "Hello, Minutemen!", "Hey guys", "Hey fellas"])
    def test_hailed_together(self, text):
        assert hails(text), text

    def test_it_goes_to_the_one_of_them_looked_at(self, w, live_lines):
        w.talking_with_piper(npc("FF0A42E6", "Minuteman", distance=6.0, degrees=5.0),
                             npc("FF0A3BEF", "Minuteman", distance=3.0), look="FF0A42E6")
        w.say("Hey, Minutemen. What happens here?")
        assert "-> to Minuteman (named)" in said_line(live_lines, "Hey, Minutemen. What happens here?")
