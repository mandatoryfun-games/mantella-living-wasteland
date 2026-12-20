"""The open mic starts nothing in the pre-war prologue: like Mantella's own tutorial and items, it begins when the
player is out of the vault.

On a new game it ran from the first second: the player chatted with the vault's guard before the war, the pre-war
Codsworth became a person of his own, and the model was asked whom the player's words were for in every scripted
scene. The game says whether the prologue is over with each load check (at a new game and every load) and each
incoming-call check (every few minutes, and at once on leaving the vault). The server holds the open mic while it
is not: no order, and nobody asked whom a line was for. A server that has heard nothing yet (restarted mid-game)
does not hold it.
"""
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

import src.live_link as live
from src.config.definitions.game_definitions import GameEnum
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as comm_consts

PIPER = "00002F1F"
KEY_WORLD = comm_consts.KEY_STARTCONVERSATION_WORLDID
PROLOGUE_OVER = "mantella_prologue_over"


def _picture():
    return {"v": 13, "look": PIPER, "menus": [], "open_mic_start": True, "convo": {"player_in": False, "ids": []},
            "npcs": [{"ref": PIPER, "name": "Piper", "distance": 2.0, "degrees": 5.0, "in_cone": True, "hears": True,
                      "follower": False, "in_convo": False, "dead": False, "speaker": True}]}


class Game:
    def __init__(self, tmp_path, monkeypatch):
        self.t = datetime(2026, 12, 9, 14, 0, 0)
        self.link = live.LiveLink(now=lambda: self.t)
        monkeypatch.setattr(live, "live_link", self.link)
        config = MagicMock()
        config.game.base_game = GameEnum.FALLOUT4
        config.save_folder = str(tmp_path)
        self.server = GameStateManager(MagicMock(), MagicMock(), config,
                                       {"alpha2": "en", "language": "English", "hello": "Hello"},
                                       MagicMock(), "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
        self.asked = []
        self.link.addressed_check = lambda text, name, *rest: self.asked.append(text) or True

    def speak_to_piper(self, text="Got a minute?"):
        for _ in range(4):
            self.link.take(_picture())
            self.t += timedelta(seconds=0.25)
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=True)
        return self.link.take_order()


@pytest.fixture
def game(tmp_path, monkeypatch):
    return Game(tmp_path, monkeypatch)


def test_a_new_game_holds_the_open_mic(game):
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 0.4, PROLOGUE_OVER: False})
    assert game.speak_to_piper() is None
    assert game.asked == []


def test_leaving_the_vault_opens_it(game):
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 0.4, PROLOGUE_OVER: False})
    game.server.incoming_check({KEY_WORLD: "aaaa", PROLOGUE_OVER: True})
    assert game.speak_to_piper()["ref"] == PIPER


def test_loading_a_save_from_after_the_vault_opens_it(game):
    game.server.incoming_check({KEY_WORLD: "aaaa", PROLOGUE_OVER: False})
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 3.0, PROLOGUE_OVER: True})
    assert game.speak_to_piper()["ref"] == PIPER


def test_loading_a_pre_war_save_holds_it_again(game):
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 3.0, PROLOGUE_OVER: True})
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 0.4, PROLOGUE_OVER: False})
    assert game.speak_to_piper() is None


def test_a_server_that_heard_nothing_yet_does_not_hold_it(game):
    assert game.speak_to_piper()["ref"] == PIPER


def test_a_check_that_does_not_say_changes_nothing(game):
    game.server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 0.4, PROLOGUE_OVER: False})
    game.server.incoming_check({KEY_WORLD: "aaaa"})
    assert game.speak_to_piper() is None


# The game's side. These read the scripts: Papyrus has no harness here, and the compiled build is checked by
# tools/mantella_scripts/build.py.
from pathlib import Path  # noqa: E402

PAPYRUS = Path(__file__).resolve().parents[1] / "papyrus"


def _script(name):
    return (PAPYRUS / f"{name}.psc").read_text(encoding="utf-8", errors="replace")


def _function(source, name):
    body = source[source.lower().index(f"function {name.lower()}("):]
    return "\n".join(line.split(";")[0] for line in body[:body.lower().index("endfunction")].splitlines())


class TestTheGameSaysIt:
    def test_both_checks_carry_it(self):
        conversation = _script("MantellaConversation")
        for name in ("SendLoadCheck", "SendIncomingCheck"):
            assert f'"{PROLOGUE_OVER}", repository.prologueOver)' in _function(conversation, name), name

    def test_it_is_set_before_the_load_check_goes(self):
        events = _function(_script("MantellaListenerScript"), "LoadMantellaEvents")
        assert events.index("repository.prologueOver = itemsGiven") < events.index("conversation.SendLoadCheck()")

    def test_the_watch_waits_for_the_vault(self):
        watch = _function(_script("MantellaListenerScript"), "StartOpenMicWatch")
        assert watch.index("if !itemsGiven") < watch.index("StartTimer(OPEN_MIC_SECONDS")

    def test_leaving_the_vault_starts_the_watch_and_tells_the_server_soon(self):
        give = _function(_script("MantellaListenerScript"), "TryToGiveItems")
        after = give[give.index("itemsGiven=true"):]
        assert "repository.prologueOver = true" in after
        assert "StartOpenMicWatch()" in after
        assert "_prologueToTell = true" in after and "IncomingCheckTimerID)" in after
