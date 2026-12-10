"""Mic-mode turns through the real game manager, with a scripted microphone and model.

The player's words come from tests/scripted_transcriber.py; the model always answers one short line and
records what it was sent. Only the game's requests are simulated: start, poll, player input, end.
"""
import threading
import time

import pytest

import src.game_manager as gm_module
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc
from src.output_manager import ChatManager
from tests.scripted_transcriber import ScriptedTranscriber
from tests.test_conversation_flows import StubTTS, _dump


class RecordingModel:
    def __init__(self, line="Right."):
        self.line = line
        self.heard: list[str] = []

    async def streaming_call(self, *args, messages=None, **kwargs):
        talk = messages.get_talk_only(include_system_generated_messages=True) if messages is not None else []
        self.heard.append(talk[-1].text if talk else "")
        yield ("content", self.line)

    def request_call(self, *args, **kwargs):
        return self.line


@pytest.fixture
def mic(skyrim, default_config, english_language_info, llm_client, monkeypatch,
        example_start_conversation_request, example_continue_conversation_request):
    default_config.advanced_actions_enabled = False
    model = RecordingModel()
    monkeypatch.setattr(llm_client, "streaming_call", model.streaming_call)
    monkeypatch.setattr(llm_client, "request_call", model.request_call)
    monkeypatch.setattr(gm_module, "Transcriber", ScriptedTranscriber)
    chat = ChatManager(default_config, StubTTS(default_config), llm_client)
    gm = GameStateManager(skyrim, chat, default_config, english_language_info, llm_client,
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    start = _dump(example_start_conversation_request)
    start[cc.KEY_INPUTTYPE] = cc.KEY_INPUTTYPE_MIC
    cont = _dump(example_continue_conversation_request)
    gm.start_conversation(start)
    for _ in range(200):                                   # the greeting, then the player's turn
        if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
            break
    yield gm, ScriptedTranscriber.last, model, cont
    talk = getattr(gm, "_GameStateManager__talk", None)
    if talk is not None:
        try:
            gm.end_conversation({})
        except Exception:
            pass


def _player_input(text=""):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_PLAYERINPUT, cc.KEY_REQUESTTYPE_PLAYERINPUT: text,
            cc.KEY_CONTEXT: {}}


class TestTheMicStaysOpenAcrossATurn:
    """In interruption mode the microphone is never closed between the player's line and the reply: the seam
    where "Take off" became "Off." and six seconds of model time heard nothing."""

    def test_a_full_turn_never_closes_the_mic(self, mic):
        gm, stt, model, cont = mic
        assert stt.is_listening
        stt.say("How's the weather up there?")
        reply = gm.player_input(_player_input())
        if reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS:   # a slow line goes back for fresh events
            gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))
        for _ in range(200):                                   # the reply plays out, the turn comes back
            if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                break
        assert any("weather" in h for h in model.heard), model.heard
        assert stt.hard_stops == 0 and stt.kept_open >= 1 and stt.is_listening

    def test_the_end_of_the_conversation_closes_it(self, mic):
        gm, stt, model, cont = mic
        gm.end_conversation({})
        assert stt.hard_stops >= 1 and not stt.is_listening


class TestACompanionWhoWalksUp:
    """A companion summoned over the radio walked up mid-conversation; the game queued their greeting, but the
    server heard of them only with the player's next line and they stood there silent until then."""

    def test_they_greet_at_once_without_the_players_line(self, mic):
        gm, stt, model, cont = mic
        talk = gm._GameStateManager__talk
        silences = talk._Conversation__silence_auto_response_count
        asked = len(model.heard)
        replies = []
        waiting = threading.Thread(target=lambda: replies.append(gm.player_input(_player_input())))
        waiting.start()
        assert stt.waiting.wait(5), "the mic was never opened"
        arrival = dict(cont)
        arrival[cc.KEY_REQUESTTYPE] = cc.KEY_REQUESTTYPE_ARRIVAL
        arrival[cc.KEY_ARRIVAL_NAME] = "Piper"
        began = time.time()
        assert gm.arrival(arrival)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_ARRIVAL
        waiting.join(10)
        assert not waiting.is_alive() and time.time() - began < 3, "the greeting waited for the player"
        assert len(model.heard) > asked and "Piper speaks now" in model.heard[-1], model.heard[asked:]
        assert talk._Conversation__silence_auto_response_count == silences      # not the player's silence

    def test_a_line_the_player_is_saying_comes_first(self, mic):
        gm, stt, model, cont = mic
        talk = gm._GameStateManager__talk
        stt.say("Piper, over here.")
        talk.npc_turn_now("[Piper speaks now.]")
        reply = gm.player_input(_player_input())
        if reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS:
            gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))
        assert any("over here" in h for h in model.heard), model.heard


@pytest.fixture
def no_greeting(skyrim, default_config, english_language_info, llm_client, monkeypatch,
                example_start_conversation_request, example_continue_conversation_request):
    """A server with automatic_greeting off and no conversation running yet."""
    default_config.advanced_actions_enabled = False
    default_config.automatic_greeting = False
    model = RecordingModel()
    monkeypatch.setattr(llm_client, "streaming_call", model.streaming_call)
    monkeypatch.setattr(llm_client, "request_call", model.request_call)
    monkeypatch.setattr(gm_module, "Transcriber", ScriptedTranscriber)
    chat = ChatManager(default_config, StubTTS(default_config), llm_client)
    gm = GameStateManager(skyrim, chat, default_config, english_language_info, llm_client,
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    start = _dump(example_start_conversation_request)
    start[cc.KEY_INPUTTYPE] = cc.KEY_INPUTTYPE_MIC
    yield gm, model, start, _dump(example_continue_conversation_request)
    if getattr(gm, "_GameStateManager__talk", None) is not None:
        try:
            gm.end_conversation({})
        except Exception:
            pass


class TestAnArrivalThatOpensTheConversation:
    """A summoned companion reached a player who was not talking to anyone. With automatic_greeting off the server
    went straight to the mic: the cue played and the companion said nothing until the player spoke."""
    ARRIVED = ("Codsworth has just arrived, having walked here after the player called on the radio and asked them "
               "to come, and has joined the conversation. Codsworth speaks first: announce your arrival and greet "
               "the player in your own words.")

    @staticmethod
    def _until_the_players_turn(gm, cont):
        for _ in range(200):
            if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                return
        raise AssertionError("the player's turn never came")

    def test_they_speak_before_the_player_says_anything(self, no_greeting):
        gm, model, start, cont = no_greeting
        start[cc.KEY_CONTEXT][cc.KEY_CONTEXT_INGAMEEVENTS] = [self.ARRIVED]
        gm.start_conversation(start)
        self._until_the_players_turn(gm, cont)
        assert len(model.heard) == 1, "the arrival waited for the player"

    def test_with_someone_already_standing_there_too(self, no_greeting):
        gm, model, start, cont = no_greeting
        start[cc.KEY_CONTEXT][cc.KEY_CONTEXT_INGAMEEVENTS] = [self.ARRIVED]
        other = dict(next(a for a in start[cc.KEY_ACTORS] if not a[cc.KEY_ACTOR_ISPLAYER]))
        other[cc.KEY_ACTOR_NAME] = "Lydia"
        other[cc.KEY_ACTOR_BASEID] = 1
        start[cc.KEY_ACTORS].append(other)
        gm.start_conversation(start)
        self._until_the_players_turn(gm, cont)
        assert len(model.heard) == 1, "the arrival waited for the player"

    def test_any_other_event_still_waits_for_the_player(self, no_greeting):
        gm, model, start, cont = no_greeting
        start[cc.KEY_CONTEXT][cc.KEY_CONTEXT_INGAMEEVENTS] = ["The player sat down."]
        gm.start_conversation(start)
        self._until_the_players_turn(gm, cont)
        assert model.heard == []


class TestAnNpcTurnHeardOrTalkedOver:
    """The overflight line was written, the player spoke 0.04 s later, the reply was dropped before any of it
    reached the game - and the flight's one line counted as said. The conversation now tells which it was."""

    MSG = "[The vertibird is passing over Abernathy Farm. Say one line about it.]"

    def _turn(self, mic):
        gm, stt, model, cont = mic
        talk = gm._GameStateManager__talk
        waiting = threading.Thread(target=gm.player_input, args=(_player_input(),))
        waiting.start()
        assert stt.waiting.wait(5), "the mic was never opened"
        talk.npc_turn_now(self.MSG)
        waiting.join(10)
        assert not waiting.is_alive()
        return gm, stt, talk, cont

    def test_a_turn_that_plays_is_heard(self, mic):
        gm, stt, talk, cont = self._turn(mic)
        for _ in range(200):
            if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                break
        assert talk.npc_turn_outcome(self.MSG) == "heard"

    def test_a_turn_talked_over_before_it_plays_is_lost(self, mic):
        gm, stt, talk, cont = self._turn(mic)
        stt.say("What are you planning on?")
        gm.continue_conversation(cont)                        # the game's poll finds the player speaking
        reply = gm.player_input(_player_input())
        if reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS:
            gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))
        assert talk.npc_turn_outcome(self.MSG) == "lost"


class TestAnEndWhileTheMicIsOpen:

    def test_nothing_is_generated_for_the_ended_conversation(self, mic):
        gm, stt, model, _ = mic
        talk = gm._GameStateManager__talk
        asked = len(model.heard)
        waiting = threading.Thread(target=gm.player_input, args=(_player_input(),))
        waiting.start()
        assert stt.waiting.wait(5), "the mic was never opened"
        gm.end_conversation({})
        waiting.join(10)
        time.sleep(0.5)                                    # a generation thread would have called by now
        assert len(model.heard) == asked, model.heard[asked:]
        spoken = [m.text for m in talk._Conversation__messages.get_talk_only(True)]
        assert not any("minute goes by" in t.lower() or "silence" in t.lower() for t in spoken[-1:]), spoken[-1:]


class TestSpeakingAgainRightAfterATranscript:

    def test_the_new_words_are_answered_without_the_echo_wait(self, mic):
        gm, stt, model, cont = mic
        # the player took a while: the transcript goes back to the game, which returns it with fresh events
        talk = gm._GameStateManager__talk
        usual = talk._Conversation__events_refresh_time
        talk._Conversation__events_refresh_time = 0
        stt.say("Did you see the raiders by the bridge?")
        reply = gm.player_input(_player_input())
        assert reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS, reply
        talk._Conversation__events_refresh_time = usual                   # the next words come quickly
        gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))           # the game sends the words back
        assert any("raiders" in h for h in model.heard), model.heard
        stt.say("Wait, one more thing.")                                   # within a second of the transcript
        began = time.time()
        for _ in range(400):
            gm.continue_conversation(cont)
            if any("one more thing" in h for h in model.heard):
                break
        took = time.time() - began
        assert any("one more thing" in h for h in model.heard), model.heard
        assert took < gm_module.TRANSCRIPT_ECHO_WINDOW_SECONDS - 1.5, f"held for {took:.1f} s"


class TestTheBusyGuardDuringTheTakeOffHold:
    """After a take-off the mic wait is held open for a minute on purpose; every poll of the game met the busy
    guard and logged "already in progress" at INFO, which read like a fault in every flight's log."""

    def _busy_lines(self, gm, caplog):
        gm._player_input_in_progress = True
        gm._busy_logged_at = 0.0
        caplog.clear()
        with caplog.at_level(10):
            gm.player_input(_player_input())
        gm._player_input_in_progress = False
        return [r.levelno for r in caplog.records if "already in progress" in r.getMessage()]

    def test_quiet_while_the_hold_is_on(self, mic, caplog):
        gm, stt, model, cont = mic
        gm._GameStateManager__talk.hold_group_beat(60)
        assert self._busy_lines(gm, caplog) == [10]

    def test_still_said_otherwise(self, mic, caplog):
        gm, stt, model, cont = mic
        assert self._busy_lines(gm, caplog) == [20]


class TestASentenceSpokenAfterTheGoodbye:
    """The player said goodbye, then spoke again before the goodbye was dealt with (it had gone back to the game
    for fresh events first). The unread sentence was reported on every poll and never taken: the farewell and its
    end action were dropped, the request never returned, and every later request waited behind it."""

    def test_the_conversation_still_ends(self, mic):
        gm, stt, model, cont = mic
        gm._GameStateManager__talk._Conversation__events_refresh_time = 0      # every line goes back for events
        stt.say("Goodbye")
        reply = gm.player_input(_player_input())
        assert reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS
        stt.say("Hello?")                                                      # during that round trip
        gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))
        replies = []

        def poll():
            for _ in range(200):
                replies.append(gm.continue_conversation(cont).get(cc.KEY_REPLYTYPE))
                if replies[-1] == cc.KEY_REPLYTYPE_ENDCONVERSATION:
                    return

        polling = threading.Thread(target=poll, daemon=True)
        polling.start()
        polling.join(20)
        assert not polling.is_alive(), f"the request never returned (replies so far: {replies[-3:]})"
        assert replies and replies[-1] == cc.KEY_REPLYTYPE_ENDCONVERSATION, replies[-5:]

    def test_speech_nobody_takes_does_not_hold_the_request_for_ever(self, mic, monkeypatch):
        """The net under it: whatever reports speech that the input step will not take, the poll comes back."""
        gm, stt, model, cont = mic
        talk = gm._GameStateManager__talk
        monkeypatch.setattr(talk, "continue_conversation", lambda: (cc.KEY_REQUESTTYPE_TTS, None))
        monkeypatch.setattr(gm, "player_input", lambda request: {})
        monkeypatch.setattr(gm_module.GameStateManager, "MAX_ROUNDS_WITH_NOTHING_TAKEN", 5)
        replies = []
        polling = threading.Thread(target=lambda: replies.append(gm.continue_conversation(cont)), daemon=True)
        polling.start()
        polling.join(10)
        assert not polling.is_alive(), "the request never returned"
        assert replies[0].get(cc.KEY_REPLYTYPE) == cc.KEY_REPLYTYPE_PLAYERTALK


class TestALineThatIsOnlyAnActionWord:
    """A player line equal to an action's keyword was answered with an action-only reply. Fallout 4's scripts have
    no handler for it: nothing more was sent and the conversation sat silent until its timeout."""

    def _say_a_keyword(self, mic, game):
        from types import SimpleNamespace
        gm, stt, model, cont = mic
        config = gm._GameStateManager__config
        keyword = next(a.keyword for a in config.actions if a.keyword and " " not in a.keyword)
        base = type(config.game.base_game)
        config.game = SimpleNamespace(base_game=getattr(base, game), display_name=game)
        stt.say(keyword)
        reply = gm.player_input(_player_input())
        if reply.get(cc.KEY_REPLYTYPE) == cc.KEY_REQUESTTYPE_TTS:
            reply = gm.player_input(_player_input(reply[cc.KEY_TRANSCRIBE]))
        return reply.get(cc.KEY_REPLYTYPE)

    def test_fallout_gets_a_reply_its_scripts_can_take(self, mic):
        assert self._say_a_keyword(mic, "FALLOUT4") != cc.KEY_REPLYTYPE_NPCACTION

    def test_skyrim_keeps_the_action(self, mic):
        assert self._say_a_keyword(mic, "SKYRIM") == cc.KEY_REPLYTYPE_NPCACTION
