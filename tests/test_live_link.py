"""The live link (open mic, phase 1): the MantellaGazeVR plugin posts the game as it sees it to /live four times a
second, and the server logs what an always-open mic would do with it. Nothing acts on it: the LIVE lines sit beside
what Mantella really did, in the same log.

Driven here as the game drives it: pictures in the plugin's format posted to the real route, then what the player
said, as speech-to-text hands it over. The rules are the dry-run tool's (src/open_mic_rules.py), so the last class
holds the live link to the dry run's own answers for the same moments.
"""
import logging
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.live_link import LiveLink
from src.open_mic_rules import Conversation, Look, Npc, Replay, Rules, Snapshot, Timeline, Utterance, simulate

PIPER, NICK, BOB, DOG = "00002F1E", "00002F25", "000028F6", "0001D162"
T0 = datetime(2026, 12, 3, 10, 0, 0)


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t

    def tick(self, seconds: float = 0.25):
        self.t += timedelta(seconds=seconds)


def npc(ref, name, distance=2.0, degrees=40.0, hears=True, follower=False, in_convo=False, in_cone=False,
        speaker=True, dead=False):
    return {"ref": ref, "name": name, "distance": distance, "degrees": degrees, "in_cone": in_cone, "hears": hears,
            "follower": follower, "in_convo": in_convo, "dead": dead, "speaker": speaker}


def picture(*npcs, look=None, menus=(), ids=(), player_in=False):
    """One tick of the plugin's picture, as MantellaGazeVR v10 posts it."""
    return {"v": 10, "cell": "0000DD3E", "look": look, "menus": list(menus),
            "convo": {"player_in": player_in, "ids": list(ids)}, "npcs": list(npcs)}


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def link(clock):
    return LiveLink(now=clock)


@pytest.fixture
def live_lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith("LIVE")]


def hold(link, clock, pic, seconds=1.0):
    """The same picture for a while, at the plugin's four a second."""
    for _ in range(int(seconds / 0.25)):
        link.take(pic)
        clock.tick()


def said_line(lines, text):
    return next(l for l in lines() if l.startswith(f'LIVE open mic: "{text}"'))


class TestTheRoute:

    @pytest.fixture
    def client(self, default_mantella_route):
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        return TestClient(app)

    def test_a_picture_is_taken(self, client):
        r = client.post("/live", json=picture(npc(PIPER, "Piper"), look=PIPER))
        assert r.status_code == 200 and r.json() == {"ok": True}

    def test_a_malformed_body_is_refused_not_a_fault(self, client):
        r = client.post("/live", content=b"{not json")
        assert r.status_code == 200 and r.json()["ok"] is False

    def test_something_that_is_not_a_picture_is_refused(self, client):
        assert client.post("/live", json=[1, 2]).json()["ok"] is False
        assert client.post("/live", json={"npcs": "Piper"}).json()["ok"] is False


class TestWhoItWouldGoTo:

    def test_to_the_one_looked_at(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), npc(NICK, "Nick Valentine", distance=1.5), look=PIPER))
        link.said("What do you think?", start=clock() - timedelta(seconds=1), end=clock())
        assert "-> to Piper (looked at)" in said_line(live_lines, "What do you think?")

    def test_a_name_beats_a_look(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), npc(NICK, "Nick Valentine"), look=PIPER))
        link.said("Nick, what do you make of it?", start=clock() - timedelta(seconds=1), end=clock())
        assert "-> to Nick Valentine (named)" in said_line(live_lines, "Nick, what do you make of it?")

    def test_nobody_in_earshot_nothing_is_sent(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper", distance=30.0, hears=False)))
        link.said("Hello?", end=clock())
        assert "not sent (nobody in earshot)" in said_line(live_lines, "Hello?")

    def test_in_the_workshop_only_a_name_reaches_anyone(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=None, menus=["WorkshopMenu"]))
        link.said("This wall goes here", end=clock())
        assert "not sent (in the WorkshopMenu, nobody named)" in said_line(live_lines, "This wall goes here")

    def test_what_mantella_really_has_is_set_beside_it(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper", in_convo=True), look=PIPER, ids=[PIPER], player_in=True))
        link.said("Ready?", end=clock())
        assert "Mantella has: Piper + player" in said_line(live_lines, "Ready?")

    def test_an_animal_is_never_spoken_to(self, link, clock, live_lines):
        hold(link, clock, picture(npc(DOG, "Dogmeat", speaker=False), look=None))
        link.said("Good boy", end=clock())
        assert "not sent (nobody in earshot)" in said_line(live_lines, "Good boy")


class TestTheConversationOverTime:

    def test_a_follower_in_earshot_is_in_it(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("Morning", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper"), npc(NICK, "Nick Valentine", follower=True), look=PIPER), 2)
        assert any("Nick Valentine joins (follower in earshot)" in l for l in live_lines())

    def test_walking_away_ends_it(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("Wait here", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper", distance=40.0, hears=False)), Rules().end_seconds + 3)
        assert any(l.startswith("LIVE open mic: END (walked away): Piper") for l in live_lines())

    def test_who_is_in_earshot_and_mantellas_conversation_are_logged_when_they_change(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper")))
        hold(link, clock, picture(npc(PIPER, "Piper", in_convo=True), ids=[PIPER], player_in=True))
        lines = live_lines()
        assert "LIVE: in earshot: Piper" in lines
        assert "LIVE: Mantella's conversation: Piper + player" in lines
        assert sum(l == "LIVE: in earshot: Piper" for l in lines) == 1        # not four times a second

    def test_the_first_picture_says_the_link_is_up(self, link, clock, live_lines):
        link.take(picture())
        assert any("arrives from the MantellaGazeVR plugin (v10)" in l for l in live_lines())

    def test_speech_before_any_picture_is_not_judged(self, link, clock, live_lines):
        link.said("Anyone?", end=clock())
        assert not any("Anyone?" in l for l in live_lines())

    def test_old_pictures_are_let_go(self, link, clock):
        hold(link, clock, picture(npc(PIPER, "Piper")), 7 * 60)
        assert len(link._replay.t.snapshots) <= 6 * 60 * 4


@pytest.mark.private_files
class TestTheSameAnswersAsTheDryRun:
    """The same moments, through the dry run's replay of a finished session and through the live link as they
    arrive: who each line goes to and why must match."""

    SCRIPT = [  # (seconds from the start, the picture held from then)
        (0, picture(npc(PIPER, "Piper", distance=2.5), npc(NICK, "Nick Valentine", distance=3.0, follower=True),
                    look=PIPER)),
        (6, picture(npc(PIPER, "Piper", distance=2.5), npc(NICK, "Nick Valentine", distance=3.0, follower=True),
                    look=NICK)),
        (12, picture(npc(PIPER, "Piper", distance=2.5), npc(NICK, "Nick Valentine", distance=3.0, follower=True),
                     npc(BOB, "Bob", distance=4.0), look=None, menus=["WorkshopMenu"])),
        (20, picture(npc(BOB, "Bob", distance=4.0), look=None)),
    ]
    SPEECH = [(3, 4, "Piper, how are you?"), (8, 9, "What about you?"), (14, 15, "This goes here"),
              (17, 18, "Bob, need anything?"), (22, 23, "Anyone else?")]

    @staticmethod
    def _held(at: float):
        return [p for s, p in TestTheSameAnswersAsTheDryRun.SCRIPT if s <= at][-1]

    def _timeline(self):
        tl = Timeline(start=T0, end=T0 + timedelta(seconds=30))
        last_look, menus = "unset", set()
        for i in range(int(30 / 0.25)):
            at = i * 0.25
            t = T0 + timedelta(seconds=at)
            p = self._held(at)
            npcs = {n["ref"]: Npc(n["ref"], n["name"], n["distance"], n["degrees"], n["in_cone"], n["hears"],
                                  n["follower"], n["in_convo"], n["dead"], n["speaker"]) for n in p["npcs"]}
            tl.snapshots.append(Snapshot(t, npcs))
            for ref, n in npcs.items():
                tl.names.setdefault(ref, n.name)
            if p["look"] != last_look:
                tl.looks.append(Look(t, p["look"], None))
                last_look = p["look"]
            for m in set(p["menus"]) - menus:
                tl.menus.append((t, m, True))
            for m in menus - set(p["menus"]):
                tl.menus.append((t, m, False))
            menus = set(p["menus"])
        tl.conversations.append(Conversation(T0, (), False))
        return tl

    def test_each_line_goes_to_the_same_one(self, clock, live_lines):
        expected = simulate(self._timeline(), [Utterance(T0 + timedelta(seconds=a), T0 + timedelta(seconds=b), text)
                                               for a, b, text in self.SPEECH])
        dry = {e.text: (e.addressee, e.reason) for e in expected.events if e.kind == "said"}

        link = LiveLink(now=clock)
        speech = list(self.SPEECH)
        for i in range(int(30 / 0.25)):
            at = i * 0.25
            link.take(self._held(at))
            while speech and speech[0][1] <= at:
                a, b, text = speech.pop(0)
                link.said(text, start=T0 + timedelta(seconds=a), end=T0 + timedelta(seconds=b))
            clock.tick()
        names = {PIPER: "Piper", NICK: "Nick Valentine", BOB: "Bob"}
        for _, _, text in self.SPEECH:
            to, reason = dry[text]
            want = f"-> to {names[to]} ({reason})" if to else f"-> not sent ({reason})"
            assert want in said_line(live_lines, text), (text, want, said_line(live_lines, text))

    def test_the_dry_run_tool_still_uses_these_rules(self):
        import importlib.util
        import sys
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            "open_mic_dryrun_check", Path(__file__).resolve().parents[1] / "tools" / "open_mic_dryrun.py")
        tool = importlib.util.module_from_spec(spec)
        sys.modules["open_mic_dryrun_check"] = tool
        spec.loader.exec_module(tool)
        assert tool.simulate is simulate and tool._Replay is Replay


class TestWhatWasSaidReachesIt:
    """Speech-to-text hands each transcription to the live link, timed from when the speech started."""

    def test_the_transcription_is_passed_on_with_its_start(self, monkeypatch):
        import time as _time
        import src.live_link as live_module
        from src.stt import Transcriber
        got = []
        monkeypatch.setattr(live_module.live_link, "said", lambda text, start=None, end=None: got.append((text, start, end)))
        stub = type("Stub", (), {"_speech_start_time": _time.time() - 2.0})()
        Transcriber._tell_live_link(stub, "Piper, over here")
        assert got and got[0][0] == "Piper, over here"
        assert got[0][1] is not None and (got[0][2] - got[0][1]).total_seconds() >= 1.5

    def test_a_fault_there_never_reaches_the_transcription(self, monkeypatch):
        import src.live_link as live_module
        from src.stt import Transcriber

        def broken(*a, **k):
            raise RuntimeError("live link down")
        monkeypatch.setattr(live_module.live_link, "said", broken)
        stub = type("Stub", (), {"_speech_start_time": 0.0})()
        Transcriber._tell_live_link(stub, "Hello")          # no exception


SETTLER, RELAY = "FF001A65", "FF0E6B38"


class TestWhatTheFirstLiveSessionShowed:

    def test_people_shuffling_about_is_not_a_change_of_who_hears(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper", distance=2.0), npc(NICK, "Nick Valentine", distance=3.0)))
        hold(link, clock, picture(npc(PIPER, "Piper", distance=3.5), npc(NICK, "Nick Valentine", distance=3.0)))
        assert sum(l.startswith("LIVE: in earshot:") for l in live_lines()) == 1

    def test_a_radio_call_is_known_by_its_relay_though_it_stands_nowhere_near(self, link, clock, live_lines):
        call = picture(npc(NICK, "Nick Valentine"), ids=[RELAY], player_in=True)
        call["convo"]["names"] = {RELAY: "Mantella Radio"}
        hold(link, clock, call)
        link.said("See you later, Curie", end=clock())
        assert "(on the radio)" in said_line(live_lines, "See you later, Curie")

    def test_a_settler_is_known_by_the_name_mantella_gave_them(self, link, clock, live_lines):
        link.alias_for = lambda ref: "Deacon Nye" if ref == SETTLER else None
        hold(link, clock, picture(npc(SETTLER, "Settler", distance=4.0), npc(PIPER, "Piper", distance=2.0), look=PIPER))
        link.said("Deacon, got a minute?", end=clock())
        assert '-> to Settler "Deacon Nye" (named)' in said_line(live_lines, "Deacon, got a minute?")

    def test_a_goodbye_ends_it(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("How are things?", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("See you later", end=clock())
        assert any(l.startswith("LIVE open mic: END (goodbye): Piper") for l in live_lines())

    def test_a_goodbye_inside_a_sentence_is_not_one(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("He said goodbye to his family before the war and never saw them again", end=clock())
        assert not any("END (goodbye)" in l for l in live_lines())


class TestTheNameMantellaGave:
    """Mantella keeps a settler's given name under its own short id: the last six digits of the form id, without
    leading zeros, or the last three for a light plugin's."""

    class Registry:
        def __init__(self, names):
            self.names = names

        def lookup(self, ref_id):
            name = self.names.get(ref_id)
            return type("Identity", (), {"assigned_name": name})() if name else None

    def test_found_by_the_short_id(self):
        from src.live_link import registry_alias
        reg = self.Registry({"133512": "Harrison Tripp", "1A65": "Deacon Nye"})
        assert registry_alias(reg, "00133512") == "Harrison Tripp"
        assert registry_alias(reg, "FF001A65") == "Deacon Nye"

    def test_nobody_by_that_id_is_none(self):
        from src.live_link import registry_alias
        assert registry_alias(self.Registry({}), "00002F1F") is None
        assert registry_alias(None, "00002F1F") is None


class TestTheLookCountsWhileSpeaking:
    """The first live session: "Hello?" ended at 00:25:00.3, its transcription came a second later, and the look in
    that second (someone else by then) decided who it was for. What was said ends when the speech ended."""

    def test_the_end_is_when_the_speech_ended_not_when_it_was_transcribed(self, monkeypatch):
        import time as _time
        import src.live_link as live_module
        from src.stt import Transcriber
        got = []
        monkeypatch.setattr(live_module.live_link, "said", lambda text, start=None, end=None: got.append((start, end)))
        now = _time.time()
        stub = type("Stub", (), {"_speech_start_time": now - 3.0, "_speech_end_time": now - 1.0})()
        Transcriber._tell_live_link(stub, "Hello?")
        start, end = got[0]
        assert 1.9 <= (end - start).total_seconds() <= 2.1


class TestWhoPassesAsASpeaker:
    """Two caravan brahmin were listed as hearing the player: the plugin (v11) sends each NPC's race, and each one
    is logged once with it, so the creatures to rule out can be read from a session's log."""

    def test_each_npc_is_logged_once_with_its_race(self, link, clock, live_lines):
        cow = npc("0013351D", "Spot")
        cow["race"] = "000A1B2C"
        hold(link, clock, picture(cow), 2)
        seen = [l for l in live_lines() if l.startswith("LIVE: first seen")]
        assert seen == ["LIVE: first seen Spot (0013351D), race 000A1B2C, counted as a speaker"]


class TestTheWholeOfWhatWasSaidCounts:
    """In game "Hello, what's your name?" was said looking at the one spoken to for its middle and away at its end,
    and went to nobody: by the time the transcription was handed on, the microphone had already cleared when the
    speech began, so only its last half second was looked at. The start and end are kept as the speech ends."""

    def test_the_start_survives_the_reset_after_the_sentence(self, monkeypatch):
        import time as _time
        import src.live_link as live_module
        from src.stt import Transcriber
        got = []
        monkeypatch.setattr(live_module.live_link, "said", lambda text, start=None, end=None: got.append((start, end)))
        now = _time.time()
        # as it is when the transcription is read: the state was reset, the utterance's own times were kept
        stub = type("Stub", (), {"_speech_start_time": 0.0, "_speech_end_time": now - 0.4,
                                 "_last_utterance": (now - 2.4, now - 0.4)})()
        Transcriber._tell_live_link(stub, "Hello, what's your name?")
        start, end = got[0]
        assert start is not None and 1.9 <= (end - start).total_seconds() <= 2.1

    def test_the_microphone_keeps_the_utterances_times_as_the_speech_ends(self):
        import inspect
        from src.stt import Transcriber
        src = inspect.getsource(Transcriber._process_audio)
        ended = src.index("'Speech ended'")
        assert "_last_utterance" in src[ended:src.index("self._reset_state()", ended)]

    def test_a_goodbye_with_no_conversation_open_starts_none(self, link, clock, live_lines):
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("Bye", end=clock())
        line = said_line(live_lines, "Bye")
        assert "not sent (a goodbye with nobody in a conversation)" in line
        assert not any("END (goodbye)" in l for l in live_lines())


class TestOneListOfGoodbyes:
    """The words that end a conversation are the ones set on the settings page, for the open mic as for Mantella's
    own conversations - matched the same way, so the two never disagree about whether something was a goodbye."""

    WORDS = ["goodbye", "bye", "see ya", "see you later", "cool story"]

    def test_the_open_mic_ends_on_the_configured_words(self, link, clock, live_lines):
        link.set_goodbyes(self.WORDS)
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("How are things?", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("Cool story", end=clock())
        assert any(l.startswith("LIVE open mic: END (goodbye): Piper") for l in live_lines())

    def test_words_not_on_the_list_end_nothing(self, link, clock, live_lines):
        link.set_goodbyes(self.WORDS)
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("How are things?", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("So long", end=clock())
        assert not any("END (goodbye)" in l for l in live_lines())

    def test_matched_as_mantellas_own_conversations_match_them(self):
        # the rule both use (src/goodbye.said_goodbye): said as a goodbye, not its words inside a sentence
        from src.goodbye import said_goodbye
        from src.open_mic_rules import keyword_goodbye
        ours = keyword_goodbye(self.WORDS)
        for text, ends in (("Bye!", True), ("See you later, Piper.", True), ("Goodbye", True),
                           ("That's a cool story, tell me more", False), ("So long", False),
                           ("Maybe by the river", False), ("I said good day", False), ("", False)):
            assert ours(text) == said_goodbye(text, self.WORDS) == ends, text


class TestAReplyStaysWithTheOneBeingSpokenWith:
    """In game, four lines said to the one the player was talking with went to someone else their head was turned
    to ("Just taking a look in the shop here", to Piper, head on the shopkeeper). The same was seen in another
    game with the same mic, and cured there by holding to the partner. A look brings someone new in only when the
    partner is not just spoken with, or by name."""

    def _talking_to_piper(self, link, clock):
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=5.0), npc(NICK, "Nick Valentine", degrees=70.0),
                                  look=PIPER))
        link.said("Hey Piper", end=clock())

    def test_a_look_at_someone_new_moments_later_is_still_for_the_partner(self, link, clock, live_lines):
        self._talking_to_piper(link, clock)
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=70.0), npc(NICK, "Nick Valentine", degrees=5.0),
                                  look=NICK), 6)
        link.said("Just taking a look in the shop here", end=clock())
        assert "-> to Piper (still with them)" in said_line(live_lines, "Just taking a look in the shop here")

    def test_a_name_still_brings_the_other_in(self, link, clock, live_lines):
        self._talking_to_piper(link, clock)
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=70.0), npc(NICK, "Nick Valentine", degrees=5.0),
                                  look=NICK), 6)
        link.said("Nick, got a minute?", end=clock())
        assert "-> to Nick Valentine (named)" in said_line(live_lines, "Nick, got a minute?")

    def test_long_after_a_look_at_someone_new_is_for_them(self, link, clock, live_lines):
        self._talking_to_piper(link, clock)
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=70.0), npc(NICK, "Nick Valentine", degrees=5.0),
                                  look=NICK), 30)
        link.said("What do you make of this?", end=clock())
        assert "-> to Nick Valentine (looked at)" in said_line(live_lines, "What do you make of this?")

    def test_long_after_but_the_partner_is_right_beside_the_look_it_is_theirs(self, link, clock, live_lines):
        self._talking_to_piper(link, clock)
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=14.0), npc(NICK, "Nick Valentine", degrees=5.0),
                                  look=NICK), 30)
        link.said("What do you make of this?", end=clock())
        assert "-> to Piper (still with them)" in said_line(live_lines, "What do you make of this?")

    def test_someone_already_in_it_can_be_turned_to_at_once(self, link, clock, live_lines):
        self._talking_to_piper(link, clock)
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=70.0), npc(NICK, "Nick Valentine", degrees=5.0),
                                  look=NICK), 2)
        link.said("Nick, you too", end=clock())                     # by name: Nick is in it now
        hold(link, clock, picture(npc(PIPER, "Piper", degrees=5.0), npc(NICK, "Nick Valentine", degrees=70.0),
                                  look=PIPER), 2)
        link.said("And what about you?", end=clock())
        assert "-> to Piper (looked at)" in said_line(live_lines, "And what about you?")
