"""When the plugin that puts each line's words on the game's dialogue fails, the player is told to restart the game.

Once it fails it keeps failing - every line after it, until the game is restarted - and the game plays old audio in
new mouths and, in the end, crashes. A blank line set it off once; whatever sets it off next, the player should
hear of it before the crash. The game's script counts the failures and sends the count with its next request; the
server says once, in the player's ear: save, then restart the game (the failure is in the running game, not in the
save).
"""
import pathlib
import re

import pytest

import src.script_watch as watch_module
from src.http.communication_constants import communication_constants as cc
from tests.test_conversation_flows import _dump
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (fixture)
from tests.test_game_manager import setup_conversation

KEY = "mantella_patcher_failures"


class TestThePlayerIsTold:

    @pytest.fixture
    def told(self, monkeypatch):
        said = []
        monkeypatch.setattr(watch_module, "announce", lambda words: said.append(words))
        return said

    @pytest.fixture
    def talking(self, scripted_game_manager, example_start_conversation_request, example_continue_conversation_request):
        setup_conversation(scripted_game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        return scripted_game_manager, _dump(example_continue_conversation_request)

    def test_a_failure_sent_by_the_game_is_said_once(self, talking, told):
        gm, cont = talking
        cont[KEY] = 1
        gm.continue_conversation(dict(cont))
        cont[KEY] = 4
        gm.continue_conversation(dict(cont))
        assert len(told) == 1
        words = told[0].lower()
        assert "restart the game" in words and "save" in words

    def test_nothing_is_said_without_one(self, talking, told):
        gm, cont = talking
        gm.continue_conversation(dict(cont))
        assert told == []


class TestTheAnnouncerCanSayIt:

    def test_announce_goes_to_the_servers_announcer(self, monkeypatch):
        said = []

        class Stub:
            def say(self, words):
                said.append(words)
        monkeypatch.setattr(watch_module, "_announcer", Stub(), raising=False)
        watch_module.real_announce("Restart the game.")
        assert said == ["Restart the game."]

    def test_with_no_announcer_it_is_only_logged(self, monkeypatch):
        monkeypatch.setattr(watch_module, "_announcer", None, raising=False)
        watch_module.real_announce("Restart the game.")         # no fault


class TestTheGameCountsThem:
    PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
    CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())

    def _body(self, name):
        m = re.search(r"(?im)^\s*function\s+" + name + r"\b.*?^\s*endfunction", self.CODE, re.S)
        assert m, name
        return m.group(0)

    def test_every_failure_is_counted(self):
        f = self._body("NpcSpeak")
        after = f[f.index("TopicInfoPatcher.PatchTopicInfo("):]
        assert re.search(r"if\s+ret\s*!=\s*0.*?_patcherFailures\s*\+=\s*1", after, re.S)

    def test_the_count_goes_with_the_request_for_the_next_line(self):
        f = self._body("RequestContinueConversation")
        assert re.search(r'if\s+_patcherFailures\s*>\s*0\s+F4SE_HTTP\.setInt\(handle,\s*"' + KEY + r'",\s*_patcherFailures\)', f)
