"""The player is told when the game's scripts seem to have stopped, before they save over it.

Scripts that lock each other never run again, and the lock is stored in every save made afterwards. Nothing in
the game says so. The server can tell: the VR plugin's picture of the game keeps arriving while the game runs, and
the scripts are heard from regularly - every request of a conversation, and a check for calls every few minutes
when nothing runs. A picture that keeps coming with no word from the scripts means they may have stopped. The
player is told aloud and in the log, with the time the scripts were last heard, and told when they answer again.
"""
import datetime
import logging
import threading

import pytest

import src.script_watch as watch_module
from src.script_watch import Announcer, ScriptWatch, recovery_words, warning_words

PIPER, NICK, CHILD, SINGER = "00002F1E", "00002F25", "0001A2B3", "FF014ADE"


class World:
    def __init__(self):
        self.t = 1_000_000.0
        self.warned: list[tuple[str, float | None, bool]] = []
        self.recovered = 0
        self.watch = ScriptWatch(on_warn=lambda why, since, sure: self.warned.append((why, since, sure)),
                                 on_recover=self._recover, now=lambda: self.t)

    def _recover(self):
        self.recovered += 1

    def play(self, seconds, in_menu=False, in_conversation=False):
        """The game runs this long: the plugin's picture arrives four times a second."""
        for _ in range(int(seconds * 4)):
            self.t += 0.25
            self.watch.picture(in_menu=in_menu, in_conversation=in_conversation)

    def paused(self, seconds):
        self.t += seconds                   # no picture arrives while the game is paused


@pytest.fixture
def w():
    world = World()
    world.watch.heard()                     # the game loaded and said so
    world.play(1)
    return world


class TestAFollowerSpokenToAndNothingStarts:
    """The sure sign, and the quickest: the game turns nobody of the player's own party down in silence."""

    def test_twice_with_nothing_started_is_a_warning(self, w):
        w.play(10)
        w.watch.order(PIPER, follower=True)
        w.play(25)
        w.watch.order(NICK, follower=True)
        w.play(25)
        assert len(w.warned) == 1
        why, _, sure = w.warned[0]
        assert "follower was spoken to" in why and sure is True

    def test_the_same_follower_twice_counts(self, w):
        w.watch.order(PIPER, follower=True)
        w.play(25)
        w.watch.order(PIPER, follower=True)
        w.play(25)
        assert len(w.warned) == 1

    def test_once_is_too_few(self, w):
        w.watch.order(PIPER, follower=True)
        w.play(120)
        assert w.warned == []

    def test_an_order_just_given_is_not_yet_unanswered(self, w):
        w.watch.order(PIPER, follower=True)
        w.play(25)
        w.watch.order(NICK, follower=True)
        w.play(5)
        assert w.warned == []

    def test_a_conversation_that_starts_clears_them(self, w):
        w.watch.order(PIPER, follower=True)
        w.play(3)
        w.watch.heard()                     # the game starts the conversation with her
        w.play(25)
        w.watch.order(NICK, follower=True)
        w.play(25)
        assert w.warned == []

    def test_those_the_game_turns_down_in_silence_are_no_sign(self, w):
        # children, singers on stage, anyone it does not start with: spoken to again and again, nothing follows
        for who in (CHILD, SINGER, CHILD, SINGER, CHILD, SINGER):
            w.watch.order(who)
            w.play(30)
        assert w.warned == []


class TestScriptsThatWentQuiet:
    """Not sure: the check for calls is skipped in a fight, a scene, asleep and in menus the plugin does not name."""

    def test_twenty_minutes_in_the_world_with_no_word(self, w):
        w.play(19 * 60)
        assert w.warned == []
        w.play(2 * 60)
        assert len(w.warned) == 1
        why, _, sure = w.warned[0]
        assert "20 minutes" in why and sure is False

    def test_it_is_said_once(self, w):
        w.play(60 * 60)
        assert len(w.warned) == 1

    def test_scripts_that_check_in_every_few_minutes_are_fine(self, w):
        for _ in range(10):
            w.play(3 * 60)
            w.watch.heard()
        assert w.warned == []

    def test_a_fight_that_skips_three_checks_in_a_row_is_no_warning(self, w):
        w.play(12 * 60)
        assert w.warned == []

    def test_the_warning_says_when_they_were_last_heard(self, w):
        last = w.t - 1                      # the fixture's word, a second of play ago
        w.play(21 * 60)
        assert w.warned[0][1] == pytest.approx(last, abs=0.5)

    def test_scripts_never_heard_at_all_are_warned_of_too(self):
        world = World()                     # a save loaded with its scripts already stopped
        world.play(21 * 60)
        assert len(world.warned) == 1 and world.warned[0][1] is None

    def test_a_conversation_five_minutes_without_a_request(self, w):
        w.play(4 * 60, in_conversation=True)
        assert w.warned == []
        w.play(90, in_conversation=True)
        assert len(w.warned) == 1 and "conversation" in w.warned[0][0] and w.warned[0][2] is False

    def test_a_conversation_that_starts_after_a_long_fight_is_given_its_own_five_minutes(self, w):
        """A fight skips the call checks, so minutes pass with no word; a conversation that then starts has not yet
        had time to ask anything. Played back: seven quiet minutes at Concord, then a radiant conversation, and the
        warning came at its first picture, four seconds before its first request."""
        w.play(7 * 60)
        w.play(4, in_conversation=True)
        assert w.warned == []
        w.play(4 * 60, in_conversation=True)
        assert w.warned == []
        w.play(90, in_conversation=True)
        assert len(w.warned) == 1 and "conversation" in w.warned[0][0]

    def test_the_conversation_time_starts_again_with_each_conversation(self, w):
        w.play(4 * 60, in_conversation=True)
        w.play(10)                          # it ended without a request; another starts
        w.play(4 * 60, in_conversation=True)
        assert w.warned == []

    def test_a_request_now_and_then_is_a_conversation(self, w):
        for _ in range(20):
            w.play(100, in_conversation=True)
            w.watch.heard()
        assert w.warned == []


class TestTimeThatDoesNotCount:

    def test_a_paused_game(self, w):
        w.play(10 * 60)
        w.paused(3 * 60 * 60)
        w.play(9 * 60)
        assert w.warned == []

    def test_time_in_a_menu(self, w):
        w.play(10 * 60)
        w.play(60 * 60, in_menu=True)       # the workshop, the Pip-Boy: the scripts ask nothing meanwhile
        w.play(9 * 60)
        assert w.warned == []


class TestTheyAnswerAgain:

    def test_the_player_is_told_and_it_can_warn_anew(self, w):
        w.play(21 * 60)
        assert w.watch.warned
        w.watch.heard()
        assert w.recovered == 1 and not w.watch.warned
        w.watch.heard()
        assert w.recovered == 1
        w.play(21 * 60)
        assert len(w.warned) == 2

    def test_nothing_is_said_of_scripts_that_never_went_quiet(self, w):
        w.play(60)
        w.watch.heard()
        assert w.recovered == 0


class TestWhatThePlayerIsTold:
    AT = datetime.datetime(2026, 1, 5, 6, 48, 23).timestamp()

    def test_sure_of_it_they_are_told_not_to_save_and_what_to_load(self):
        words = warning_words("a follower was spoken to 2 times and the game started no conversation", self.AT, True)
        assert "6:48" in words and "Do not save" in words and "Quit the game and load" in words

    def test_not_sure_they_are_asked_to_try_someone_first(self):
        words = warning_words("no word from the game's scripts for 20 minutes", self.AT, False)
        assert "Speak to someone who always answers" in words and "If they do not answer" in words
        assert "do not save" in words and "6:48" in words

    def test_with_the_scripts_never_heard_it_is_an_earlier_save(self):
        assert "an earlier save" in warning_words("no word from the game's scripts for 20 minutes", None, False)

    def test_the_all_clear(self):
        assert "again" in recovery_words()


class Said:
    """An announcer with its voice, its speaker and the microphone's notice stood in for."""

    def __init__(self, watch, tmp_path, voice=None):
        self.played: list[str] = []
        self.told: list[tuple[str, float]] = []
        self.voice = voice or (lambda words: b"RIFF")
        config = type("Config", (), {"save_folder": str(tmp_path), "omnivoice_url": "http://voice.invalid"})()
        self.announcer = Announcer(config, watch=lambda: watch, synth=lambda words: self.voice(words),
                                   play=lambda path, volume: self.played.append(path.replace("\\", "/").rsplit("/", 1)[-1]),
                                   told=lambda words, seconds: self.told.append((words, seconds)))


class TestSayingIt:

    @pytest.fixture
    def lines(self, caplog):
        caplog.set_level(logging.INFO, logger="Mantella")
        return lambda: [r.getMessage() for r in caplog.records]

    def _warned_watch(self):
        watch = ScriptWatch()
        watch._warned = True
        return watch

    def test_the_warning_is_logged_and_spoken(self, tmp_path, lines):
        said = Said(self._warned_watch(), tmp_path)
        said.announcer.warn("no word from the game's scripts for 20 minutes", None, False).join(5)
        assert said.played == ["mantella_warning.wav"]
        assert any("SCRIPTS" in l and "do not save" in l for l in lines())

    def test_the_microphone_is_told_what_it_will_hear_and_for_how_long(self, tmp_path):
        said = Said(self._warned_watch(), tmp_path)
        said.announcer.warn("no word from the game's scripts for 20 minutes", None, False).join(5)
        words, seconds = said.told[0]
        assert "Speak to someone" in words and seconds >= Announcer.WAIT_ALLOWANCE

    def test_a_warning_overtaken_by_the_scripts_answering_is_not_spoken(self, tmp_path):
        watch = self._warned_watch()
        making = threading.Event()

        def slow_voice(words):
            making.set()
            watch.heard()                   # they answer while the voice is being made
            return b"RIFF"
        said = Said(watch, tmp_path, voice=slow_voice)
        said.announcer.warn("no word from the game's scripts for 20 minutes", None, False).join(5)
        assert making.is_set() and said.played == []

    def test_without_a_voice_the_warning_is_three_beeps_and_the_all_clear_one(self, tmp_path, lines):
        def no_voice(words):
            raise RuntimeError("no voice server")
        watch = self._warned_watch()
        said = Said(watch, tmp_path, voice=no_voice)
        said.announcer.warn("no word from the game's scripts for 20 minutes", None, False).join(10)
        assert len(said.played) == 3
        watch.heard()
        said.announcer.recovered().join(10)
        assert len(said.played) == 4
        assert any("could not be spoken" in l for l in lines())

    def test_the_two_are_different_files(self, tmp_path):
        watch = self._warned_watch()
        said = Said(watch, tmp_path)
        said.announcer.warn("x", None, True).join(5)
        watch.heard()
        said.announcer.recovered().join(5)
        assert said.played == ["mantella_warning.wav", "mantella_all_clear.wav"]


class TestWiredIntoTheServer:

    @pytest.fixture
    def seen(self, monkeypatch):
        calls = []
        watch = watch_module.watch
        monkeypatch.setattr(watch, "picture", lambda in_menu=False, in_conversation=False: calls.append(("picture", in_menu, in_conversation)))
        monkeypatch.setattr(watch, "order", lambda ref, follower=False: calls.append(("order", ref, follower)))
        monkeypatch.setattr(watch, "heard", lambda: calls.append(("heard",)))
        return calls

    def _npc(self, ref, follower):
        return {"ref": ref, "name": "Someone", "distance": 2.0, "degrees": 5.0, "in_cone": True, "hears": True,
                "follower": follower, "in_convo": False, "dead": False, "speaker": True}

    def test_every_picture_reaches_the_watch_with_no_game_manager_built(self, seen):
        from src.live_link import LiveLink
        link = LiveLink()
        link.take({"v": 12, "npcs": [], "menus": []})
        link.take({"v": 12, "npcs": [], "menus": ["WorkshopMenu"]})
        link.take({"v": 12, "npcs": [], "menus": [], "convo": {"player_in": True, "ids": [PIPER]}})
        assert seen == [("picture", False, False), ("picture", True, False), ("picture", False, True)]

    def test_an_order_the_plugin_takes_reaches_the_watch_with_whether_they_follow(self, seen):
        from src.live_link import LiveLink
        link = LiveLink()
        link.take({"v": 12, "menus": [], "npcs": [self._npc(PIPER, True), self._npc(CHILD, False)]})
        del seen[:]
        link._order = ({"ref": PIPER, "said": "Hey Piper"}, link._now())
        link.take_order()
        link._order = ({"ref": CHILD, "said": "Hey kid"}, link._now())
        link.take_order()
        assert seen == [("order", PIPER, True), ("order", CHILD, False)]

    def test_the_route_tells_of_every_request(self, default_mantella_route, seen):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.http.communication_constants import communication_constants as cc
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        TestClient(app).post("/mantella", json={cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_INIT})
        assert ("heard",) in seen

    def test_the_server_gives_the_watch_its_voice_when_it_starts(self, default_config):
        announcer = watch_module.real_announce_with(default_config)     # the suite silences the one the server calls
        assert watch_module.watch.on_warn == announcer.warn and watch_module.watch.on_recover == announcer.recovered

    def test_the_route_asks_for_that_voice_as_it_is_made(self, default_config, monkeypatch):
        from src.http.routes.mantella_route import mantella_route
        asked = []
        monkeypatch.setattr(watch_module, "announce_with", lambda config: asked.append(config))
        mantella_route(config=default_config, stt_secret_key_file="STT_SECRET_KEY.txt",
                       image_secret_key_file="IMAGE_SECRET_KEY.txt",
                       function_llm_secret_key_file="FUNCTION_GPT_SECRET_KEY.txt",
                       secret_key_file="GPT_SECRET_KEY.txt", language_info={}, show_debug_messages=False)
        assert asked == [default_config]
