"""What a tool on this PC says through the speakers is not the player.

A spoken test guide ("Say bye or see you later to end it") was heard by the open microphone and taken for the
player: it ended one conversation and started another. The game's own lines are filtered already; this is for
everything else that speaks on this PC and knows its words - it tells the server what it is about to say
(POST /live/spoken), and for half a minute anything the microphone makes of those words is dropped, between
conversations and inside one. Speech-to-text does not hand the words back clean, so most of them in order is
enough.
"""
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.live_link import LiveLink
from tests.test_stt_capture import go_quiet, mic, speak  # noqa: F401  (the capture harness)

PIPER = "00002F1E"
T0 = datetime(2026, 12, 3, 9, 0, 0)
GUIDE = "Good evening. Words ended your chat. Carry on with the stranger test: say bye or see you later to end it."


def picture(look=PIPER, ids=(), player_in=False):
    return {"v": 12, "look": look, "menus": [], "open_mic_start": True,
            "convo": {"player_in": player_in, "ids": list(ids)},
            "npcs": [{"ref": PIPER, "name": "Piper", "distance": 2.0, "degrees": 5.0, "in_cone": True, "hears": True,
                      "follower": False, "in_convo": bool(ids), "dead": False, "speaker": True}]}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)
        for _ in range(4):
            self.link.take(picture())
            self.t += timedelta(seconds=0.25)

    def hear(self, text):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=True)


@pytest.fixture
def w():
    return World()


class TestWhatWasSpokenAloud:

    def test_the_words_themselves(self, w):
        w.link.spoken_aloud(GUIDE)
        assert w.link.is_spoken_aloud("say bye or see you later to end it")

    def test_as_speech_to_text_made_of_them(self, w):
        w.link.spoken_aloud(GUIDE)
        assert w.link.is_spoken_aloud("Good evening words ended your chat carry on The Stranger Test")
        assert w.link.is_spoken_aloud("Say by or see you later to and it")

    def test_two_lines_heard_as_one(self, w):
        w.link.spoken_aloud("Volume check.")
        w.link.spoken_aloud("I am quieter now, can you still hear me?")
        assert w.link.is_spoken_aloud("Volume check I'm quieter now can you still hear me")

    def test_the_players_own_words_are_theirs(self, w):
        w.link.spoken_aloud(GUIDE)
        assert not w.link.is_spoken_aloud("Piper, what do you make of the stranger?")
        assert not w.link.is_spoken_aloud("Good evening Piper, got a minute for me?")

    def test_a_word_or_two_is_never_judged(self, w):
        w.link.spoken_aloud(GUIDE)
        assert not w.link.is_spoken_aloud("Good evening")

    def test_only_for_half_a_minute(self, w):
        w.link.spoken_aloud(GUIDE)
        w.t += timedelta(seconds=LiveLink.SPOKEN_ALOUD_SECONDS + 1)
        assert not w.link.is_spoken_aloud("say bye or see you later to end it")

    def test_nothing_told_nothing_dropped(self, w):
        assert not w.link.is_spoken_aloud("say bye or see you later to end it")


class TestBetweenConversations:

    def test_it_starts_no_conversation(self, w):
        w.link.spoken_aloud(GUIDE)
        w.hear("Good evening words ended your chat carry on The Stranger Test")
        assert w.link.take_order() is None

    def test_the_players_line_right_after_still_does(self, w):
        w.link.spoken_aloud(GUIDE)
        w.hear("Piper, got a minute?")
        assert w.link.take_order() == {"ref": PIPER, "said": "Piper, got a minute?"}


class TestATellsTheServer:

    @pytest.fixture
    def client(self, default_mantella_route, monkeypatch):
        import src.live_link as live_module
        self.link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", self.link)
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        return TestClient(app)

    def test_what_it_is_about_to_say(self, client):
        assert client.post("/live/spoken", json={"text": GUIDE}).json() == {"ok": True}
        assert self.link.is_spoken_aloud("say bye or see you later to end it")

    def test_a_body_that_is_not_that_is_refused_not_a_fault(self, client):
        assert client.post("/live/spoken", content=b"{not json").json()["ok"] is False
        assert client.post("/live/spoken", json={"words": "x"}).json()["ok"] is False


class TestInsideAConversation:
    """The conversation's own microphone: the guide's "say bye or see you later" ended the conversation as the
    player's goodbye."""

    def test_the_line_is_dropped_and_the_wait_goes_on(self, mic, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", link)
        link.spoken_aloud(GUIDE)
        mic.heard = ["Say bye or see you later to end it"]
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) is None

    def test_the_players_own_line_after_it_is_heard(self, mic, monkeypatch):
        import src.live_link as live_module
        link = LiveLink()
        monkeypatch.setattr(live_module, "live_link", link)
        link.spoken_aloud(GUIDE)
        mic.heard = ["Say bye or see you later to end it", "Where did he go"]
        speak(mic)
        go_quiet(mic)
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Where did he go"

    def test_with_nothing_told_every_line_is_the_players(self, mic, monkeypatch):
        import src.live_link as live_module
        monkeypatch.setattr(live_module, "live_link", LiveLink())
        mic.heard = ["Say bye or see you later to end it"]
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Say bye or see you later to end it"
