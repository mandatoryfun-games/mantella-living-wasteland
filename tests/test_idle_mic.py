"""Open mic, phase 2: the mic listens while no conversation runs, and what it hears is only logged.

With no conversation the microphone was closed: an always-open mic could only be judged on speech inside
conversations. The idle listener keeps the same microphone open between conversations, while the game's picture is
arriving (the MantellaGazeVR plugin's live link); each thing heard is logged with who an open mic would send it to
(src/live_link.py). Nothing acts on it. A conversation takes the microphone back at once, and a line just spoken in
the game is an echo, not the player.
"""
import logging
from datetime import datetime, timedelta

import pytest

from src.idle_mic import IdleMic
from src.live_link import LiveLink


class FakeMic:
    def __init__(self, hears=()):
        self.hears = list(hears)
        self.listening = False
        self.calls = []

    @property
    def is_listening(self):
        return self.listening

    def start_listening(self, prompt=""):
        self.calls.append(("start", prompt))
        self.listening = True

    def stop_listening(self, between_turns=False):
        self.calls.append(("stop",))
        self.listening = False

    def set_prompt(self, prompt, force=False, in_conversation=True):
        self.calls.append(("hint", prompt))

    def get_latest_transcription(self, silence_timeout=0, quiet=False):
        self.calls.append(("wait", silence_timeout))
        return self.hears.pop(0) if self.hears else None

    def wake(self):
        self.calls.append(("wake",))
        return True


class World:
    def __init__(self, mic):
        self.mic = mic
        self.talking = False
        self.fresh = True
        self.clock = 1000.0

    def idle(self) -> IdleMic:
        return IdleMic(get_stt=lambda: self.mic, in_conversation=lambda: self.talking,
                       link_fresh=lambda: self.fresh, now=lambda: self.clock)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records]


class TestListeningBetweenConversations:

    def test_it_opens_the_mic_and_logs_what_it_hears(self, lines):
        w = World(FakeMic(["Nice weather"]))
        assert w.idle().step() == "Nice weather"
        assert ("start", "") in w.mic.calls                       # opened bare: the names nearby come as a hint
        assert any(l == 'IDLE mic: heard "Nice weather"' for l in lines())

    def test_silence_is_nothing(self):
        w = World(FakeMic())
        idle = w.idle()
        assert idle.step() is None and w.mic.listening

    def test_not_before_the_game_has_set_the_mic_up(self):
        w = World(None)
        assert w.idle().step() is None

    def test_asleep_while_no_picture_arrives(self):
        w = World(FakeMic(["Hello"]))
        idle = w.idle()
        idle.step()
        w.fresh = False                                           # paused, at the menu, headset off
        assert idle.step() is None
        assert w.mic.calls[-1] == ("stop",) and not w.mic.listening


class TestAConversationTakesTheMicBack:

    def test_a_conversation_that_began_without_asking_keeps_the_open_mic(self):
        # the microphone is the conversation's now: closing it here would leave the conversation deaf
        w = World(FakeMic())
        idle = w.idle()
        idle.step()
        w.talking = True
        assert idle.step() is None
        assert ("stop",) not in w.mic.calls and w.mic.listening
        w.talking = False
        w.fresh = False
        idle.step()
        assert ("stop",) not in w.mic.calls                       # and it is no longer this one's to close

    def test_it_never_closes_a_mic_the_conversation_opened(self):
        w = World(FakeMic())
        w.talking = True
        w.mic.listening = True                                    # the conversation's own listening
        w.idle().step()
        assert ("stop",) not in w.mic.calls

    def test_asked_to_yield_it_wakes_its_wait_and_stays_off_for_the_start(self):
        w = World(FakeMic(["before", "after the conversation"]))
        idle = w.idle()
        idle.step()
        idle.yield_for_conversation()
        assert ("wake",) in w.mic.calls and not w.mic.listening
        assert idle.step() is None                                # the start is still building: not taken back
        w.clock += IdleMic.YIELD_SECONDS + 1
        assert idle.step() is not None

    def test_what_arrives_as_a_conversation_begins_is_not_the_idle_mics(self, lines):
        w = World(FakeMic(["Hey Piper"]))
        idle = w.idle()
        real_wait = w.mic.get_latest_transcription

        def wait(silence_timeout=0, quiet=False):
            text = real_wait(silence_timeout)
            w.talking = True                                      # the grip, while it was waiting
            return text
        w.mic.get_latest_transcription = wait
        assert idle.step() is None
        assert not any("IDLE mic: heard" in l for l in lines())


T0 = datetime(2026, 12, 3, 12, 0, 0)


def picture(*npcs, look=None):
    return {"v": 11, "look": look, "menus": [], "convo": {"player_in": False, "ids": []}, "npcs": list(npcs)}


def npc(ref, name):
    return {"ref": ref, "name": name, "distance": 2.0, "degrees": 5.0, "in_cone": True, "hears": True,
            "follower": False, "in_convo": False, "dead": False, "speaker": True}


class TestAnEchoIsNotThePlayer:
    """The guide's voice from the speakers was transcribed as the player, twice in one session."""

    @pytest.fixture
    def link(self):
        self.t = T0
        link = LiveLink(now=lambda: self.t)
        link.take(picture(npc("00002F1F", "Piper"), look="00002F1F"))
        return link

    def test_a_line_just_spoken_in_the_game_is_not_sent(self, link, lines):
        link.heard_in_game("Step two. Look away from everyone and ask someone a question by name.")
        self.t += timedelta(seconds=1)
        link.said("Look away from everyone and ask", end=self.t)
        [line] = [l for l in lines() if "Look away from everyone and ask" in l and l.startswith("LIVE open mic")]
        assert "not sent (an echo of a line just spoken in the game)" in line

    def test_the_players_own_words_are_theirs(self, link, lines):
        link.heard_in_game("Morning. Beautiful day for it, isn't it?")
        self.t += timedelta(seconds=1)
        link.said("What do you think about the day?", end=self.t)
        assert any("-> to Piper (looked at)" in l for l in lines())

    def test_an_old_line_is_no_echo(self, link, lines):
        link.heard_in_game("Look away from everyone and ask someone")
        self.t += timedelta(seconds=60)
        link.said("Look away from everyone and ask", end=self.t)
        assert not any("echo" in l for l in lines())

    def test_one_shared_word_is_no_echo(self, link, lines):
        link.heard_in_game("Morning.")
        self.t += timedelta(seconds=1)
        link.said("Morning, Piper", end=self.t)
        assert not any("echo" in l for l in lines())


class TestWiredIntoTheServer:

    def test_lines_captured_from_the_game_reach_the_echo_filter(self, default_game_manager, monkeypatch):
        import src.live_link as live_module
        heard = []
        monkeypatch.setattr(live_module.live_link, "heard_in_game", heard.append)
        default_game_manager.ingest_subtitles([{"text": "War never changes, they say."}, {"speaker": "x"}])
        assert heard == ["War never changes, they say."]

    def test_a_starting_conversation_asks_for_the_mic_first(self, default_game_manager, monkeypatch):
        asked = []
        idle = default_game_manager.idle_mic
        monkeypatch.setattr(idle, "yield_for_conversation", lambda: asked.append(True))
        try:
            default_game_manager.start_conversation({})
        except Exception:
            pass
        assert asked == [True]

    def test_the_listener_starts_with_the_first_picture_not_before(self, default_game_manager, monkeypatch):
        import src.live_link as live_module
        started = []
        monkeypatch.setattr(default_game_manager.idle_mic, "start", lambda: started.append(True))
        link = live_module.LiveLink()
        link.when_up(default_game_manager.idle_mic.start)
        assert started == []
        link.take({"v": 11, "npcs": []})
        link.take({"v": 11, "npcs": []})
        assert started == [True]


class TestThePictureCameFirst:
    """In game the plugin's first picture arrived nine seconds before the first conversation built the server's game
    manager: the start was signalled with nobody yet there to hear it, and the microphone never opened."""

    def test_asked_after_the_first_picture_it_starts_at_once(self):
        from src.live_link import LiveLink
        link = LiveLink()
        link.take({"v": 11, "npcs": []})
        started = []
        link.when_up(lambda: started.append(True))
        assert started == [True]

    def test_asked_before_it_starts_with_the_first_picture_once(self):
        from src.live_link import LiveLink
        link = LiveLink()
        started = []
        link.when_up(lambda: started.append(True))
        assert started == []
        link.take({"v": 11, "npcs": []})
        link.take({"v": 11, "npcs": []})
        assert started == [True]


class TestStartedWhileTheServerIsStillBeingBuilt:
    """In game the listener's first round ran before the game manager had finished setting itself up, and failed
    on a field that was not there yet."""

    def test_the_listener_is_wired_after_the_conversation_field_exists(self):
        import inspect
        from src.game_manager import GameStateManager
        src = inspect.getsource(GameStateManager.__init__)
        assert src.index("self.__talk: Conversation") < src.index("when_up(")
        assert src.index("self.__stt: Transcriber") < src.index("when_up(")


class TestItSaysWhenTheMicIsItsOwn:
    """What the idle microphone hears may start a conversation; what a conversation's own microphone hears is
    that conversation's line. The live link is told which is which."""

    def test_holding_is_announced_and_withdrawn(self):
        w = World(FakeMic())
        said = []
        idle = IdleMic(get_stt=lambda: w.mic, in_conversation=lambda: w.talking, link_fresh=lambda: w.fresh,
                       now=lambda: w.clock, on_holding=said.append)
        idle.step()
        idle.yield_for_conversation()
        assert said == [True, False]


class TestTheListenerCanBeStopped:
    """Under the test suite every game manager's listener, once started, went round for the rest of the run
    (another test that replaces time.sleep recorded 80,000 of its naps, and failed)."""

    def test_stopped_it_ends_within_a_round(self):
        import threading
        import time as _time
        from src.idle_mic import IdleMic
        mic = IdleMic(get_stt=lambda: None, in_conversation=lambda: False, link_fresh=lambda: False)
        mic.REST_SECONDS = 0.01
        mic.start()
        thread = mic._thread
        assert thread is not None and thread.is_alive()
        mic.stop()
        thread.join(2)
        assert not thread.is_alive()

    def test_every_listener_started_in_a_test_is_stopped_after_it(self):
        from src.idle_mic import IdleMic
        still_going = [m for m in IdleMic.started() if m._thread is not None and m._thread.is_alive()]
        assert still_going == [], "a listener from an earlier test is still going round"


class TestEveryTestGetsItsOwnLiveLink:
    """The live link is one object for the whole server; every game manager writes its callbacks onto it, and a
    picture posted in one test started the listener of a manager built in another."""

    def test_a_picture_is_posted_in_this_one(self):
        import src.live_link as live_module
        live_module.live_link.take({"v": 12, "npcs": [], "convo": {"player_in": False, "ids": []}})
        assert live_module.live_link.received == 1

    def test_and_this_one_starts_with_none(self):
        import src.live_link as live_module
        assert live_module.live_link.received == 0 and live_module.live_link.on_up is None


class TestTheFirstWordsAfterTheServerStarts:
    """In game, after a fresh start of the server nothing said was heard until a conversation had been started
    with the controller: the game names its input type only with a conversation's first request, and the listener
    waited for that. A picture arriving from the VR plugin is a headset with a microphone - it opens on that."""

    @pytest.fixture
    def server(self, default_game_manager, monkeypatch):
        import src.game_manager as manager_module
        import src.live_link as live_module
        made = []

        def make(*_args, **_kwargs):
            made.append(FakeMic(["Hey Piper"]))
            return made[-1]

        monkeypatch.setattr(manager_module, "Transcriber", make)
        live_module.live_link.on_up = None      # the listener's own thread stays out of it: rounds are stepped here
        default_game_manager.made = made
        default_game_manager.picture = lambda: live_module.live_link.take({"v": 11, "npcs": []})
        return default_game_manager

    def test_the_mic_opens_with_the_plugins_picture_before_any_conversation(self, server, lines):
        server.picture()
        assert server.idle_mic.step() == "Hey Piper"
        assert len(server.made) == 1 and server.made[0].listening
        assert any("IDLE mic: listening between conversations" in l for l in lines())

    def test_not_without_a_picture(self, server):
        assert server.idle_mic.step() is None
        assert server.made == []

    def test_not_once_the_game_has_said_it_takes_typed_text(self, server):
        from src.http.communication_constants import communication_constants as cc
        server.process_stt_setup({cc.KEY_INPUTTYPE: cc.KEY_INPUTTYPE_TEXT})
        server.picture()
        assert server.idle_mic.step() is None
        assert server.made == []

    def test_the_first_conversation_uses_the_same_microphone(self, server):
        from src.http.communication_constants import communication_constants as cc
        server.picture()
        server.idle_mic.step()
        server.process_stt_setup({cc.KEY_INPUTTYPE: cc.KEY_INPUTTYPE_MIC})
        assert len(server.made) == 1

    def test_a_microphone_that_cannot_be_made_is_not_tried_every_round(self, server, monkeypatch, lines):
        import src.game_manager as manager_module
        tries = []

        def broken(*_args, **_kwargs):
            tries.append(True)
            raise RuntimeError("no speech-to-text here")

        monkeypatch.setattr(manager_module, "Transcriber", broken)
        server.picture()
        assert server.idle_mic.step() is None
        assert server.idle_mic.step() is None
        assert len(tries) == 1
        assert sum("could not be set up" in l for l in lines()) == 1

    def test_typed_input_named_while_the_microphone_is_being_made_still_closes_it(self, server, monkeypatch):
        """Found by a review of the change: making the microphone takes seconds (the recogniser loads), and a
        conversation naming typed input in that time saw none to close - then the new one was kept, and listened."""
        import threading
        import src.game_manager as manager_module
        from src.http.communication_constants import communication_constants as cc
        made, naming = [], []

        def slow(*_args, **_kwargs):
            # while this one is being made, the game starts a conversation and names typed input
            thread = threading.Thread(target=lambda: server.process_stt_setup({cc.KEY_INPUTTYPE: cc.KEY_INPUTTYPE_TEXT}),
                                      daemon=True)
            thread.start()
            naming.append(thread)
            thread.join(0.3)
            made.append(FakeMic(["Hey Piper"]))
            return made[-1]

        monkeypatch.setattr(manager_module, "Transcriber", slow)
        server.picture()
        server.idle_mic.step()
        naming[0].join(2)
        assert not naming[0].is_alive()
        server.picture()
        assert server.idle_mic.step() is None, "the microphone listens although the game takes typed text"
        assert server._open_mic_stt() is None
