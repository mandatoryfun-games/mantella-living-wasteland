"""Between conversations the open mic gives the speech-to-text the names of those in earshot.

A conversation hands the recogniser its people's names, the place and the game's words, and with them an unusual
name comes back spelt right. The open mic, listening between conversations, handed it nothing - and that is where a
conversation is begun, by calling someone over. "Codsworth, we're under attack" came back "Coachworth, ..." and
"Hey Codsworth" as "Hey Cotterworth", while every line said inside a conversation had his name right.

The names go to the recogniser only. Those in earshot are not in a conversation, and the sound-alike correction
keeps treating them as bystanders: a word set off by a comma is not turned into one of their names.
"""
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink
from tests.test_stt_capture import mic  # noqa: F401  (the real transcriber, driven without hardware)
from tests.test_idle_mic_silence_is_not_logged import listening

CODSWORTH, PIPER, DOGMEAT, FAR = "0001CA7D", "00002F1E", "0001D162", "FF00C3D4"
T0 = datetime(2026, 12, 18, 3, 30, 0)


def npc(ref, name, distance, hears=True):
    return {"ref": ref, "name": name, "distance": distance, "degrees": 30.0, "in_cone": False, "hears": hears,
            "follower": False, "in_convo": False, "dead": False, "speaker": True}


class Picture:
    """The game's picture as the VR plugin sends it, four times a second."""

    def __init__(self, monkeypatch):
        import src.live_link as live_module
        self.now = [T0]
        self.link = LiveLink(now=lambda: self.now[0])
        monkeypatch.setattr(live_module, "live_link", self.link)

    def show(self, *npcs):
        for _ in range(4):
            self.link.take({"v": 12, "look": None, "menus": [], "npcs": list(npcs)})
            self.now[0] += timedelta(seconds=0.25)


@pytest.fixture
def picture(monkeypatch):
    return Picture(monkeypatch)


@pytest.fixture
def idle(skyrim, default_chat_manager, default_config, english_language_info, llm_client, mic):  # noqa: F811
    """The server's own open mic, listening through the real transcriber."""
    from src.game_manager import GameStateManager
    manager = GameStateManager(skyrim, default_chat_manager, default_config, english_language_info, llm_client,
                               "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    listener = manager.idle_mic
    mic.set_prompt("", force=True)          # opened as the open mic opens it
    listener._get_stt = lambda: listening(mic)
    listener._link_fresh = lambda: True
    listener.WAIT_SECONDS = 0.05
    return listener


class TestTheOpenMicHintsTheNamesNearby:

    def test_those_in_earshot_nearest_first(self, picture, idle, mic):  # noqa: F811
        picture.show(npc(PIPER, "Piper", 6.0), npc(CODSWORTH, "Codsworth", 2.0),
                     npc(FAR, "Deirdre", 40.0, hears=False))
        idle.step()
        assert mic.prompt.startswith("Codsworth, Piper.")
        assert "Deirdre" not in mic.prompt                       # too far off to hear the player

    def test_one_who_walks_up_is_hinted_the_next_round(self, picture, idle, mic):  # noqa: F811
        picture.show(npc(CODSWORTH, "Codsworth", 2.0))
        idle.step()
        picture.show(npc(CODSWORTH, "Codsworth", 2.0), npc(DOGMEAT, "Dogmeat", 1.0))
        idle.step()
        assert mic.prompt.startswith("Dogmeat, Codsworth.")

    def test_nobody_in_earshot_no_hint(self, picture, idle, mic):  # noqa: F811
        picture.show(npc(FAR, "Deirdre", 40.0, hears=False))
        idle.step()
        assert mic.prompt == ""


class TestThoseNearbyAreNotInAConversation:

    def test_a_word_before_a_comma_is_not_made_into_their_name(self, picture, idle, mic):  # noqa: F811
        """Inside a conversation "Kerry, ..." is taken for Curie, who is in it. Someone only standing near is
        called over by a greeting, never by a word set off with a comma."""
        picture.show(npc("00102249", "Curie", 2.0), npc(PIPER, "Piper", 5.0))
        idle.step()
        assert mic._fix_addressed_names("Kerry, get down") == "Kerry, get down"
        assert mic._fix_addressed_names("Hey Kerry") == "Hey Curie"
