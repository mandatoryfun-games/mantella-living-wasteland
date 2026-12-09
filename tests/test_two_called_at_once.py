"""Two called in one line are both brought in.

In game "Hey Piper and Nick", said with nothing running, began a conversation with Piper alone; Nick, standing
beside her, was brought in only by a second line ("What do you think, Nick?"). A name joined to a called name
("Piper and Nick", "Piper, Nick, ...") is called with it. The one spoken to is who the conversation starts with or
the first brought in; each of the others is brought in by the same words before anyone answers - the game adds
one person a round trip, so the words go back to it once for each.
"""
import copy
from datetime import timedelta

import pytest

from src.http.communication_constants import communication_constants as cc
from src.live_link import KEY_OPEN_MIC_JOIN as OPEN_MIC_JOIN
from src.open_mic_rules import called_by_name
from tests.test_mic_turns import _player_input
from tests.test_open_mic_join import (BOB, NICK, PIPER, LYDIA, LYDIA_REF, World, _names, called, live_lines, npc,  # noqa: F401
                                      picture, w)

FARKAS, FARKAS_REF = "000A2C8D", 0x000A2C8D


class TestANameJoinedToACalledName:

    @pytest.mark.parametrize("text", [
        "Hey Piper and Nick", "Piper and Nick, come here", "Piper, Nick, listen up", "What do you think, Piper and Nick?",
        "Hey Piper, Nick, got a minute?", "Hey Nick and Piper how are you",
    ])
    def test_both_are_called(self, text):
        assert called_by_name("Piper", text, with_names=["Nick Valentine"]), text
        assert called_by_name("Nick Valentine", text, with_names=["Piper"]), text

    @pytest.mark.parametrize("text", [
        "Piper and Nick are at the bar", "I saw Piper and Nick earlier", "That was Piper and Nick's idea",
    ])
    def test_spoken_of_together_neither_is(self, text):
        assert not called_by_name("Piper", text, with_names=["Nick Valentine"]), text
        assert not called_by_name("Nick Valentine", text, with_names=["Piper"]), text

    def test_one_called_and_one_spoken_of(self):
        text = "Piper, did you see Nick?"
        assert called_by_name("Piper", text, with_names=["Nick Valentine"])
        assert not called_by_name("Nick Valentine", text, with_names=["Piper"])

    def test_without_the_others_names_it_is_as_before(self):
        assert not called_by_name("Nick Valentine", "Hey Piper and Nick")


class TestWhatTheOpenMicOrders:

    def _joins(self, link, text):
        out = []
        while True:
            join = link.take_join(text)
            if not join:
                return out
            out.append(join["ref"])

    def test_with_nothing_running_it_starts_with_one_and_the_other_is_brought_in(self, w, live_lines):
        w.hold(picture(npc(PIPER, "Piper", degrees=5.0), npc(NICK, "Nick Valentine"), look=PIPER))
        w.say("Hey Piper and Nick", idle=True)
        assert w.link.take_order()["ref"] == PIPER
        w.t += timedelta(seconds=3)                         # the game takes a few seconds to start it
        assert self._joins(w.link, "Hey Piper and Nick") == [NICK]
        assert any("Nick Valentine" in l and "brought in" in l for l in live_lines())

    def test_two_called_into_a_running_conversation(self, w):
        w.talking_with_piper(npc(BOB, "Bob", distance=3.0), npc(NICK, "Nick Valentine", distance=4.0))
        w.say("Bob, Nick, come over here")
        assert self._joins(w.link, "Bob, Nick, come over here") == [BOB, NICK]

    def test_one_of_the_two_is_in_it_already(self, w):
        w.talking_with_piper(npc(NICK, "Nick Valentine"))
        w.say("Hey Piper and Nick")
        assert self._joins(w.link, "Hey Piper and Nick") == [NICK]

    def test_for_another_line_nobody(self, w):
        w.talking_with_piper(npc(BOB, "Bob"), npc(NICK, "Nick Valentine"))
        w.say("Bob, Nick, come over here")
        assert self._joins(w.link, "Something else") == []

    def test_a_join_for_a_start_nobody_took_goes_stale(self, w):
        w.hold(picture(npc(PIPER, "Piper", degrees=5.0), npc(NICK, "Nick Valentine"), look=PIPER))
        w.say("Hey Piper and Nick", idle=True)
        w.t += timedelta(seconds=120)
        assert self._joins(w.link, "Hey Piper and Nick") == []


class QueueLink:
    """The live link, as far as the game manager asks it: who a line calls in, one after another."""

    def __init__(self, text="", refs=()):
        self.text, self.refs = text, list(refs)

    def join_wanted(self, text):
        return bool(self.refs) and self.text == (text or "").strip()

    def take_join(self, text):
        return {"ref": self.refs.pop(0), "said": self.text} if self.join_wanted(text) else None

    def __getattr__(self, name):
        return lambda *a, **k: None


class TestTheWordsGoBackOnceForEach:

    def _back(self, reply, start, *people):
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(p) for p in people]
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        return back

    def _farkas(self, lydia):
        farkas = copy.deepcopy(lydia)
        farkas[cc.KEY_ACTOR_NAME], farkas[cc.KEY_ACTOR_REFID], farkas[cc.KEY_ACTOR_BASEID] = "Farkas", FARKAS_REF, 0x000A2C8B
        return farkas

    def test_the_second_is_asked_for_when_the_first_is_in(self, called, monkeypatch):
        import src.live_link as live_module
        gm, stt, _, asked, start, lydia = called
        text = "Lydia, Farkas, over here"
        monkeypatch.setattr(live_module, "live_link", QueueLink(text, [LYDIA, FARKAS]))
        before = len(asked)
        stt.say(text)
        first = gm.player_input(_player_input())
        assert first[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS and first[OPEN_MIC_JOIN] == LYDIA_REF
        second = gm.player_input(self._back(first, start, lydia))
        assert second[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS and second[cc.KEY_TRANSCRIBE] == text
        assert second[OPEN_MIC_JOIN] == FARKAS_REF
        assert len(asked) == before, "someone answered before everyone called was in"

    def test_then_the_line_is_answered_once_with_both_in_it(self, called, monkeypatch):
        import src.live_link as live_module
        gm, stt, _, asked, start, lydia = called
        text = "Lydia, Farkas, over here"
        monkeypatch.setattr(live_module, "live_link", QueueLink(text, [LYDIA, FARKAS]))
        before = len(asked)
        stt.say(text)
        first = gm.player_input(_player_input())
        second = gm.player_input(self._back(first, start, lydia))
        gm.player_input(self._back(second, start, lydia, self._farkas(lydia)))
        assert _names(gm) == ["Farkas", "Guard", "Lydia"]
        assert len(asked) == before + 1
        line, events = asked[-1].split("<events>", 1)
        assert text in line
        assert "Lydia" in events and "Farkas" in events and "called" in events
        assert events.count("who answers") == 1, events


class TestStartedByWordsThatCallTwo:

    @pytest.fixture
    def started(self, skyrim, default_config, english_language_info, llm_client, monkeypatch,
                example_start_conversation_request, example_continue_conversation_request):
        import src.game_manager as gm_module
        import src.live_link as live_module
        from src.game_manager import GameStateManager
        from src.output_manager import ChatManager
        from tests.scripted_transcriber import ScriptedTranscriber
        from tests.test_conversation_flows import StubTTS, _dump
        default_config.advanced_actions_enabled = False
        default_config.automatic_greeting = False              # the player spoke first: that is what started it
        link = QueueLink("Hey guard and Lydia", [LYDIA])
        link.opening_line_for = lambda refs: "Hey guard and Lydia"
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
            actor[cc.KEY_ACTOR_REFID] = 0x14 if actor.get(cc.KEY_ACTOR_ISPLAYER) else 0x0001A2B3
        lydia = copy.deepcopy(next(a for a in start[cc.KEY_ACTORS] if not a.get(cc.KEY_ACTOR_ISPLAYER)))
        lydia[cc.KEY_ACTOR_NAME], lydia[cc.KEY_ACTOR_REFID], lydia[cc.KEY_ACTOR_BASEID] = "Lydia", LYDIA_REF, 0x000A2C8E
        gm.start_conversation(copy.deepcopy(start))
        yield gm, asked, start, lydia, _dump(example_continue_conversation_request)
        if getattr(gm, "_GameStateManager__talk", None) is not None:
            try:
                gm.end_conversation({})
            except Exception:
                pass

    def test_the_games_first_request_is_given_the_words_and_who_to_bring_in(self, started):
        gm, asked, start, lydia, cont = started
        first = gm.continue_conversation(cont)
        assert first[cc.KEY_REPLYTYPE] == cc.KEY_REQUESTTYPE_TTS
        assert first[cc.KEY_TRANSCRIBE] == "Hey guard and Lydia" and first[OPEN_MIC_JOIN] == LYDIA_REF
        assert asked == [], "the line was answered before the second one called was in"

    def test_and_it_is_answered_once_with_both_there(self, started):
        gm, asked, start, lydia, cont = started
        first = gm.continue_conversation(cont)
        back = _player_input(first[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        gm.player_input(back)
        assert _names(gm) == ["Guard", "Lydia"]
        assert len(asked) == 1 and "Hey guard and Lydia" in asked[0]
        said = [m for m in gm._GameStateManager__talk._Conversation__messages.get_openai_messages()
                if m.get("role") == "user" and "Hey guard and Lydia" in str(m.get("content"))]
        assert len(said) == 1


class TestWhoIsToldTheLineIsTheirs:
    """The one the words were said to answers; whoever was called along with them joins without being told so."""

    def test_the_joins_say_who_was_called_along(self, w):
        w.talking_with_piper(npc(BOB, "Bob", distance=3.0), npc(NICK, "Nick Valentine", distance=4.0))
        w.say("Bob, Nick, come over here")
        first, second = w.link.take_join("Bob, Nick, come over here"), w.link.take_join("Bob, Nick, come over here")
        assert first == {"ref": BOB, "said": "Bob, Nick, come over here"}
        assert second == {"ref": NICK, "said": "Bob, Nick, come over here", "also": True}

    def test_the_one_called_along_at_a_start_is_not_told_to_answer(self, called, monkeypatch):
        import src.live_link as live_module
        gm, stt, _, asked, start, lydia = called
        link = QueueLink("Hey guard and Lydia", [LYDIA])
        link.take_join = lambda text: ({"ref": link.refs.pop(0), "said": link.text, "also": True}
                                       if link.join_wanted(text) else None)
        monkeypatch.setattr(live_module, "live_link", link)
        stt.say("Hey guard and Lydia")
        first = gm.player_input(_player_input())
        back = _player_input(first[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        gm.player_input(back)
        import time
        until = time.time() + 5                 # the answer is written on a thread of its own
        while time.time() < until and not any("Hey guard and Lydia" in a for a in asked):
            time.sleep(0.05)
        events = next(a for a in reversed(asked) if "Hey guard and Lydia" in a).split("<events>", 1)[1]
        assert "Lydia" in events and "as well" in events and "who answers" not in events


class TestOneCalledAndOneSpokenOf:
    """A review of the change found that any other name standing in front of a name made it called: "Hey Piper,
    Nick wants to see you" called Nick in, and "Nick, Piper is here" no longer called Nick at all."""

    def test_after_a_greeted_name_and_a_comma_the_next_name_is_spoken_of(self):
        text = "Hey Piper, Nick wants to see you"
        assert called_by_name("Piper", text, with_names=["Nick Valentine"])
        assert not called_by_name("Nick Valentine", text, with_names=["Piper"])

    @pytest.mark.parametrize("text", ["Nick, Piper is here", "Nick, Piper said you could help",
                                      "Nick, Piper and I are leaving"])
    def test_called_and_then_told_about_the_other(self, text):
        assert called_by_name("Nick Valentine", text, with_names=["Piper"]), text
        assert not called_by_name("Piper", text, with_names=["Nick Valentine"]), text

    def test_a_list_by_commas_needs_its_pause(self):
        assert called_by_name("Nick Valentine", "Hey Piper, Nick, got a minute?", with_names=["Piper"])
        assert not called_by_name("Nick Valentine", "Hey Piper, Nick got a minute", with_names=["Piper"])


class TestSeveralWhoShareAName:
    """"Hey, settler" with five settlers in earshot brought all five in: everyone the name fits was taken for
    someone else called along. One is called - the one looked at, else the nearest."""

    def _joins(self, link, text):
        out = []
        while True:
            join = link.take_join(text)
            if not join:
                return out
            out.append(join["ref"])

    def _settlers(self, name="Settler"):
        return [npc(f"FF00A1B{i}", name, distance=2.0 + i, degrees=5.0 if i == 2 else 40.0) for i in range(5)]

    def test_in_a_running_conversation_one_of_them_is_brought_in(self, w):
        w.talking_with_piper(*self._settlers(), look="FF00A1B2")
        w.say("Hey, settler")
        assert self._joins(w.link, "Hey, settler") == ["FF00A1B2"]

    def test_called_together_one_of_them_is_brought_in(self, w):
        w.talking_with_piper(*self._settlers("Minuteman"), look="FF00A1B2")
        w.say("Hey, Minutemen. What happens here?")
        assert self._joins(w.link, "Hey, Minutemen. What happens here?") == ["FF00A1B2"]

    def test_with_nothing_running_it_starts_with_one_and_brings_nobody_else(self, w):
        w.hold(picture(*self._settlers(), look="FF00A1B2"))
        w.say("Hey, settler", idle=True)
        assert w.link.take_order()["ref"] == "FF00A1B2"
        assert self._joins(w.link, "Hey, settler") == []

    def test_someone_of_another_name_called_with_them_still_comes(self, w):
        w.talking_with_piper(*self._settlers(), npc(NICK, "Nick Valentine", distance=9.0), look="FF00A1B2")
        w.say("Settler, Nick, come here")
        assert self._joins(w.link, "Settler, Nick, come here") == ["FF00A1B2", NICK]

    def test_one_named_who_is_not_near_calls_nobody_along(self, w):
        # the one spoken to is in the conversation and out of earshot (a pilot overhead): no fault, nobody along
        w.hold(picture(npc(PIPER, "Piper", in_convo=True, degrees=5.0), npc(BOB, "Bob"), look=PIPER,
                       ids=[PIPER, NICK], player_in=True, names={NICK: "Nick Valentine"}))
        w.say("Nick, come back down")
        assert self._joins(w.link, "Nick, come back down") == []


class TestTheSecondOneIsNotLostOnTheWay:
    """The game adds one person a round trip. The second one called had the same few seconds to be asked for as
    the first, counted from when the line was said - used up by the first one's round trip - and a line said
    meanwhile to someone already in the conversation threw the wait away."""

    TEXT = "Bob, Nick, come over here"

    def _two_called(self, w):
        w.talking_with_piper(npc(BOB, "Bob", distance=3.0), npc(NICK, "Nick Valentine", distance=4.0))
        w.say(self.TEXT)

    def test_the_wait_for_the_second_starts_when_the_first_is_taken(self, w):
        self._two_called(w)
        w.t += timedelta(seconds=3)
        assert w.link.take_join(self.TEXT)["ref"] == BOB
        w.t += timedelta(seconds=4)                         # the game adds Bob and sends the words back
        assert w.link.take_join(self.TEXT)["ref"] == NICK

    def test_but_nobody_waits_for_good(self, w):
        self._two_called(w)
        assert w.link.take_join(self.TEXT)["ref"] == BOB
        w.t += timedelta(seconds=60)
        assert w.link.take_join(self.TEXT) is None

    def test_a_line_said_meanwhile_to_someone_in_it_leaves_the_wait_alone(self, w):
        self._two_called(w)
        assert w.link.take_join(self.TEXT)["ref"] == BOB
        w.say("Piper, hold on")
        assert w.link.take_join(self.TEXT)["ref"] == NICK


WITH = {"Piper": ["Nick Valentine", "Bob"], "Nick Valentine": ["Piper", "Bob"], "Bob": ["Piper", "Nick Valentine"]}


def who(text):
    """Which of Piper, Nick Valentine and Bob - all three near - the line calls."""
    return [name.split()[0] for name in WITH if called_by_name(name, text, with_names=WITH[name])]


class TestNamesSaidTogetherAreOneCall:
    """A second review found forms the first rework lost. Names said together - joined by "and", by commas, each
    with a greeting or a title of its own - are read as one: called together or spoken of together. Where a word
    follows the last of them directly, the names after the last plain comma are what the sentence is about, and
    only those in front of it are called. Each sentence of a line is read by itself."""

    @pytest.mark.parametrize("text, called", [
        ("Hey Piper, hey Nick, come here", ["Piper", "Nick"]),
        ("Hi Piper, hi Nick.", ["Piper", "Nick"]),
        ("Good morning Piper, good morning Nick", ["Piper", "Nick"]),
        ("Hey Piper and Mr Valentine", ["Piper", "Nick"]),
        ("Thanks Piper. Nick, your turn.", ["Piper", "Nick"]),
        ("Hey Piper. Nick, got a minute?", ["Piper", "Nick"]),
        ("Piper! Nick! Over here!", ["Piper", "Nick"]),
        ("Piper! Nick! Bob!", ["Piper", "Nick", "Bob"]),
        ("Hey Piper, Nick and Bob come here", ["Piper", "Nick", "Bob"]),
        ("Piper, Nick and Bob, listen up", ["Piper", "Nick", "Bob"]),
        ("What do you think, Piper, Nick and Bob?", ["Piper", "Nick", "Bob"]),
    ])
    def test_called_together(self, text, called):
        assert who(text) == called, text

    @pytest.mark.parametrize("text, called", [
        ("Hey Piper, Nick and Bob want to see you", ["Piper"]),
        ("Hey Nick, Piper and Bob are waiting", ["Nick"]),
        ("Piper, Nick, and Bob are here", ["Piper"]),
        ("Piper, Nick and Bob come here", ["Piper"]),           # no greeting, no pause after the list: only her
        ("Hey Piper, Nick wants to see you", ["Piper"]),
        ("Nick, Piper is here", ["Nick"]),
        ("Piper and Nick are at the bar", []),
        ("I saw Piper and Nick earlier. Bob too", []),
        ("He left with Piper. Hey Bob!", ["Bob"]),
    ])
    def test_some_called_and_some_spoken_of(self, text, called):
        assert who(text) == called, text

    @pytest.mark.parametrize("text", ["What do you think, Bob? I mean it.", "Okay. Bob, your turn.", "Right. Bob?"])
    def test_a_sentence_of_the_line_that_calls_them(self, text):
        assert called_by_name("Bob", text), text

    @pytest.mark.parametrize("text", ["I asked him. Bob said no.", "Look at that. Bob is singing today."])
    def test_a_sentence_of_the_line_that_only_names_them(self, text):
        assert not called_by_name("Bob", text), text


class TestTwoWhoAnswerToTheSameName:

    def _joins(self, link, text):
        out = []
        while True:
            join = link.take_join(text)
            if not join:
                return out
            out.append(join["ref"])

    def test_a_first_name_two_carry_calls_one(self, w):
        w.link.alias_for = lambda ref: "Nick" if ref == "FF00A1B2" else None
        w.talking_with_piper(npc(NICK, "Nick Valentine", distance=3.0, degrees=5.0), npc("FF00A1B2", "Settler", distance=5.0),
                             look=NICK)
        w.say("Hey Nick")
        assert self._joins(w.link, "Hey Nick") == [NICK]

    def test_a_surname_two_carry_calls_one(self, w):
        w.talking_with_piper(npc("00019FDC", "Marcy Long", distance=3.0, degrees=5.0),
                             npc("00019FDA", "Jun Long", distance=5.0), look="00019FDC")
        w.say("Long, come here")
        assert self._joins(w.link, "Long, come here") == ["00019FDC"]


class TestAWaitIsNotThrownAwayByAnotherCall:

    def test_the_next_line_calls_someone_else_in(self, w):
        w.talking_with_piper(npc(BOB, "Bob", distance=3.0), npc(NICK, "Nick Valentine", distance=4.0),
                             npc("00079305", "Cait", distance=5.0))
        w.say("Bob, Nick, come over here")
        assert w.link.take_join("Bob, Nick, come over here")["ref"] == BOB
        w.say("Hey Cait")
        assert w.link.take_join("Bob, Nick, come over here")["ref"] == NICK
        assert w.link.take_join("Hey Cait")["ref"] == "00079305"


class TestWhatAThirdReviewFound:

    @pytest.mark.parametrize("text, called", [
        # a title in front of a name that is only spoken of joins nothing
        ("Hey Piper, Mr Valentine wants to see you", ["Piper"]),
        ("Piper, Mr Valentine is looking for you", ["Piper"]),
        ("Hey Piper, hey Mr Valentine", ["Piper", "Nick"]),
        # a word that can follow a name spoken of ("here", "you") does not make it called
        ("Hey Piper, Nick here wants a word", ["Piper"]),
        ("Hey Piper, Nick you know is a synth", ["Piper"]),
        ("Hey Piper, Nick and Bob come here", ["Piper", "Nick", "Bob"]),
        # the comma between two names left out by speech-to-text
        ("Hey Piper Nick and Bob", ["Piper", "Nick", "Bob"]),
        ("Piper Nick, come here", ["Piper", "Nick"]),
        # a title before the name that closes a sentence
        ("What do you think, Mr Valentine?", ["Nick"]),
        ("What do you think, Miss Piper?", ["Piper"]),
    ])
    def test_names_and_titles(self, text, called):
        assert who(text) == called, text

    @pytest.mark.parametrize("text", [
        "I was talking to Mr. Valentine, he said no", "I was talking to Dr. Valentine, he said rest",
        "I don't know... Nick, maybe", "It was the detective. Nick Valentine. He sent me.",
        "Who did it? Nick, I think.", "Ok. Thanks. Piper said that. Nick, too.",
    ])
    def test_a_stop_does_not_make_a_mention_a_call(self, text):
        assert not called_by_name("Nick Valentine", text, with_names=["Piper", "Bob"]), text

    @pytest.mark.parametrize("text", [
        "What do you think, Mr. Valentine?", "Thanks Piper. Nick, your turn.", "Hey Piper. Nick, got a minute?",
        "Piper! Nick! Bob!", "Okay. Nick, can you hear me?", "Right. Nick?", "He left with Piper. Hey Nick!",
        "Yeah, you might be right, Nick. I'm going to have to go down to the basement level.",
    ])
    def test_a_sentence_of_the_line_still_calls(self, text):
        assert called_by_name("Nick Valentine", text, with_names=["Piper", "Bob"]), text

    def test_someone_whose_name_is_a_title(self):
        near = {"Piper": ["Scribe", "Knight"], "Scribe": ["Piper", "Knight"], "Knight": ["Piper", "Scribe"]}
        for text, called in (("Hey Piper and Scribe", ["Piper", "Scribe"]),
                             ("Knight and Scribe, with me", ["Scribe", "Knight"]),
                             ("Piper, Scribe, listen", ["Piper", "Scribe"])):
            assert [n for n in near if called_by_name(n, text, with_names=near[n])] == called, text

    def test_two_of_one_family_one_named_in_full(self):
        assert called_by_name("Marcy Long", "Jun Long, Marcy, come here", with_names=["Jun Long"])
        assert called_by_name("Jun Long", "Jun Long, Marcy, come here", with_names=["Marcy Long"])
        assert called_by_name("Marcy Long", "Hey Jun Long and Marcy", with_names=["Jun Long"])

    def test_the_same_one_called_again_is_not_owed_twice(self, w):
        w.talking_with_piper(npc(BOB, "Bob", distance=3.0), npc(NICK, "Nick Valentine", distance=4.0))
        w.say("Bob, Nick, come over here")
        assert w.link.take_join("Bob, Nick, come over here")["ref"] == BOB
        w.say("Nick, hurry up")
        taken = [w.link.take_join("Bob, Nick, come over here"), w.link.take_join("Nick, hurry up")]
        assert [j["ref"] for j in taken if j] == [NICK]
