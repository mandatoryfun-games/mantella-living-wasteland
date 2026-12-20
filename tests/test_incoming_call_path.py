"""Incoming calls through the game manager: the idle check, and an answered
call skipping the switchboard so the caller speaks first with their reason."""
import time
from types import SimpleNamespace

import pytest

from src.http.communication_constants import communication_constants as cc
from src.incoming_calls import IncomingCalls
from src.radio_operator import RadioOperator

PIPER = {"name": "Piper", "is_companion": True, "is_pilot": False, "dial_ref_id": "00002F1F",
         "ref_id": "002F1F", "last_seen": "Sanctuary", "voice_model": "piper", "bio": "A reporter.", "gender": 1}


class _Book:
    def snapshot(self):
        return {"Piper": dict(PIPER)}


class _Context:
    def __init__(self):
        self.events = []

    def add_ingame_event(self, text):
        self.events.append(text)


class _Talk:
    def __init__(self):
        self.context = _Context()
        self.connected = 0

    def connect_dialled_contact(self):
        self.connected += 1


def _manager(tmp_path, talk=None):
    from src.game_manager import GameStateManager
    gm = GameStateManager.__new__(GameStateManager)
    gm._GameStateManager__incoming_calls = IncomingCalls(str(tmp_path))
    gm._GameStateManager__incoming_calls._rng = SimpleNamespace(random=lambda: 0.0)
    gm._GameStateManager__radio_contacts = _Book()
    gm._GameStateManager__talk = talk
    gm._GameStateManager__last_world_id = "default"
    gm._GameStateManager__config = SimpleNamespace(save_folder=str(tmp_path))
    gm.rings = []
    gm._GameStateManager__game = SimpleNamespace(play_audio_async=lambda path, volume=1.0: gm.rings.append(path),
                                                 _generic_npc_registry=None)
    gm._reset_radio_call_state()
    gm._locate = lambda persona: persona
    gm.applied = []
    gm.applied_bios = []
    gm._apply_dial = lambda persona, queue_callee=True: (gm.applied.append((persona["name"], queue_callee)),
                                                         gm.applied_bios.append(persona.get("bio", "")))
    return gm


def _check(day, skk=""):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_INCOMINGCHECK, "mantella_game_days": day,
            "mantella_skk_attack": skk, "mantella_followers": "", "mantella_pilot_status": ""}


class TestTheCheck:

    def test_never_during_a_conversation(self, tmp_path):
        gm = _manager(tmp_path, talk=_Talk())
        reply = gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGNONE and gm.rings == []

    def test_a_call_rings_and_names_the_caller(self, tmp_path):
        gm = _manager(tmp_path)
        reply = gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGCALL
        assert reply[cc.KEY_INCOMING_CALLER_NAME] == "Piper"
        assert reply[cc.KEY_INCOMING_CALLER_REF] == str(0x2F1F)
        assert len(gm.rings) == 1 and gm.rings[0].endswith("incoming_ring.wav")

    def test_nothing_to_say(self, tmp_path):
        gm = _manager(tmp_path)
        assert gm.incoming_check(_check(610))[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGNONE


class TestAnswering:

    def test_answered_call_skips_the_switchboard_and_the_caller_speaks_first(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        talk = _Talk()
        gm._GameStateManager__talk = talk
        gm._GameStateManager__radio_call_active = True
        GameStateManager._begin_radio_call(gm, str(0x2F1F))
        op = gm._GameStateManager__radio_operator
        assert op.is_connected and gm._GameStateManager__radio_greeted
        assert gm._GameStateManager__radio_ringing["name"] == "Piper"
        assert not gm._radio_awaiting_name()                    # no "say the name after the tone"
        # the game's first report on the caller puts them through, with why they called
        poll = {cc.KEY_CONTEXT: {cc.KEY_CONTEXT_CUSTOMVALUES: {
            cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:Piper|at:Sanctuary"}}}
        GameStateManager._resolve_ring(gm, poll)
        assert gm.applied == [("Piper", False)] and talk.connected == 1
        # the reason is in the caller's description, so their FIRST line is about it -
        # as a queued event it arrived a turn late, after a first line that ignored it
        assert "You are radioing the player urgently" in gm.applied_bios[0]
        assert not any("You are radioing" in e for e in (talk.context.events or []))

    def test_a_stale_answer_opens_the_switchboard(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        gm._GameStateManager__radio_call_active = True
        GameStateManager._begin_radio_call(gm, str(0x2F1F))      # nothing was ringing
        assert not gm._GameStateManager__radio_operator.is_connected
        assert gm._GameStateManager__radio_ringing is None
        assert len(gm.rings) == 1 and gm.rings[0].endswith("dial_tone.wav")


class TestWhereTheyAre:
    """A caller must not be told they are at their last sighting when the game reports where they
    are now: the game's report replaces the last sighting."""

    def test_the_games_place_replaces_the_last_sighting(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        persona = dict(PIPER, bio="A pilot. You are currently at Spectacle Island.")
        out = GameStateManager._relocate(gm, persona, {"name": "My Pilot", "at": "Somerville Place"})
        assert out["bio"] == "A pilot. You are currently at Somerville Place."
        near = GameStateManager._relocate(gm, persona, {"name": "My Pilot", "near": "Somerville Place"})
        assert "Somerville Place" in near["bio"] and "Spectacle" not in near["bio"]

    def test_no_report_or_travelling_keeps_the_sighting(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        persona = dict(PIPER, bio="A pilot. You are currently at Spectacle Island.")
        assert GameStateManager._relocate(gm, persona, {"name": "My Pilot"}) == persona
        assert GameStateManager._relocate(gm, persona, {"name": "x", "travel": "1", "near": "Road"}) == persona


class TestNoDeadAir:
    """No long silence between answering and the caller's first word: the voice is warmed while it
    rings and the call connects without waiting for the game's report."""

    def test_the_callers_voice_is_warmed_while_it_rings(self, tmp_path):
        gm = _manager(tmp_path)
        warmed = []
        gm._GameStateManager__chat_manager = SimpleNamespace(tts=SimpleNamespace(warm_voice=warmed.append))
        gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        assert warmed == ["piper"]

    def test_answering_opens_the_channel_with_a_squelch(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        gm._GameStateManager__talk = _Talk()
        gm._GameStateManager__radio_call_active = True
        GameStateManager._begin_radio_call(gm, str(0x2F1F))
        assert gm.rings[-1].endswith("radio_static.wav")

    def test_outgoing_connect_plays_the_squelch_too(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path, talk=_Talk())
        gm._GameStateManager__radio_ringing = dict(PIPER)
        gm._GameStateManager__radio_ring_started = time.time()
        poll = {cc.KEY_CONTEXT: {cc.KEY_CONTEXT_CUSTOMVALUES: {
            cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:Piper|at:Sanctuary"}}}
        GameStateManager._resolve_ring(gm, poll)
        assert gm.rings and gm.rings[-1].endswith("radio_static.wav")

    def test_start_conversation_connects_an_incoming_call_without_waiting(self):
        import inspect
        from src.game_manager import GameStateManager
        src = inspect.getsource(GameStateManager.start_conversation)
        tail = src.split("self.__talk.start_conversation()")[1]
        assert "self.__radio_ring_started = 0.0" in tail and "self._resolve_ring(input_json)" in tail


def test_the_static_is_short():
    from src.dial_tone import STATIC_SECONDS, STATIC_SQUELCH_SECONDS
    assert STATIC_SECONDS + STATIC_SQUELCH_SECONDS <= 1.2      # the first line waits behind it


class TestMidCallPlace:
    """A call can connect before the game's report has a place; the place reported mid-call must
    replace the stale "You are currently at ..." line."""

    def _gm_with_relay(self, tmp_path, bio):
        gm = _manager(tmp_path)
        relay = SimpleNamespace(game_name="Mantella Radio", name="Pilot Kessler", bio=bio, ref_id="06EBC7")
        npcs = SimpleNamespace(get_all_characters=lambda: [relay])
        talk = SimpleNamespace(context=SimpleNamespace(npcs_in_conversation=npcs))
        gm._GameStateManager__radio_call_active = True
        gm._GameStateManager__radio_ringing = None
        gm._GameStateManager__radio_dial_target = {"name": "Pilot Kessler"}
        return gm, talk, relay

    def test_the_report_replaces_the_stale_place(self, tmp_path):
        gm, talk, relay = self._gm_with_relay(tmp_path, "A pilot. You are currently at Spectacle Island.")
        gm._refresh_callee_place(talk, {cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:My Pilot|at:Somerville Place"})
        assert relay.bio == "A pilot. You are currently at Somerville Place."

    def test_no_place_or_still_ringing_changes_nothing(self, tmp_path):
        gm, talk, relay = self._gm_with_relay(tmp_path, "A pilot. You are currently at Spectacle Island.")
        gm._refresh_callee_place(talk, {cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:My Pilot"})
        assert "Spectacle Island" in relay.bio
        gm._GameStateManager__radio_ringing = {"name": "Pilot Kessler"}
        gm._refresh_callee_place(talk, {cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:My Pilot|at:Somerville Place"})
        assert "Spectacle Island" in relay.bio


def test_a_region_is_no_place_the_nearest_marker_is():
    """A location that is only the region name is no place; the nearest marker is used instead."""
    from src.callee_context import parse_callee_state, describe_callee, callee_location
    raw = "name:My Pilot|at:Commonwealth|near:Somerville Place|ws:Commonwealth|km:12.3"
    assert "at" not in parse_callee_state(raw)
    assert callee_location(raw) == "Somerville Place"
    assert describe_callee(raw).startswith("You are near Somerville Place.")
    assert parse_callee_state("name:Cait|at:Sanctuary|ws:Commonwealth")["at"] == "Sanctuary"


class _MarkingBook(_Book):
    def __init__(self):
        self.marks = {}

    def snapshot(self):
        entry = dict(PIPER)
        if "Piper" in self.marks:
            entry["unreachable"] = self.marks["Piper"]
        return {"Piper": entry}

    def mark_unreachable(self, name, reason):
        self.marks[name] = reason


class TestADeadCaller:
    """With FPV's pilot mortality the game drops a call from a dead caller; the server must stop
    offering them (and playing the ring) so a living caller can get through."""

    def test_the_game_says_so_and_they_are_not_offered_or_rung_again(self, tmp_path):
        gm = _manager(tmp_path)
        gm._GameStateManager__radio_contacts = _MarkingBook()
        check = _check(610, skk="attack|Sanctuary|Raider|5")
        check["mantella_dead_caller"] = "Piper"
        reply = gm.incoming_check(check)
        assert gm._GameStateManager__radio_contacts.marks == {"Piper": "dead"}
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGNONE
        assert gm.rings == []


class TestAnUnresolvedCallerAfterALoad:
    """The game's "no actor for this caller" report rides on the first check after the player loaded
    another save: it belongs to the world that check names, not the one before it."""

    def test_the_report_is_filed_under_the_checks_world(self, tmp_path):
        gm = _manager(tmp_path)
        check = _check(610)
        check[cc.KEY_STARTCONVERSATION_WORLDID] = "WorldB"
        check["mantella_unresolved_caller"] = "Felicia Bright"
        gm.incoming_check(check)
        calls = gm._GameStateManager__incoming_calls
        assert "Felicia Bright" in calls._world("worldb").get("unresolved", [])
        assert "Felicia Bright" not in calls._world("default").get("unresolved", [])


class TestTheAnswerArrivingTwice:
    """One handset answer reaches the server in two batches (the context flag and the actor batch, or
    two requests together). The second must not open the switchboard over the caller who was just put
    through - the player had to dial them again through the operator."""

    def _answered(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        gm.incoming_check(_check(610, skk="attack|Sanctuary|Raider|5"))
        gm._GameStateManager__talk = _Talk()
        gm._GameStateManager__radio_call_active = True
        GameStateManager._begin_radio_call(gm, str(0x2F1F))
        return gm

    def test_a_second_open_while_the_call_runs_changes_nothing(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = self._answered(tmp_path)
        op = gm._GameStateManager__radio_operator
        GameStateManager._begin_radio_call(gm, str(0x2F1F))
        assert gm._GameStateManager__radio_operator is op and op.is_connected
        assert gm._GameStateManager__radio_ringing["name"] == "Piper"
        assert not any(r.endswith("dial_tone.wav") for r in gm.rings), gm.rings

    def test_the_same_answer_after_a_reset_is_still_that_call(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = self._answered(tmp_path)
        gm._reset_radio_call_state()                 # a batch in between said no call
        gm._GameStateManager__radio_call_active = True
        GameStateManager._begin_radio_call(gm, str(0xFF002F1F))
        assert gm._GameStateManager__radio_operator.is_connected
        assert gm._GameStateManager__radio_ringing["name"] == "Piper"
        assert not any(r.endswith("dial_tone.wav") for r in gm.rings), gm.rings

    def test_an_old_answer_still_opens_the_switchboard(self, tmp_path, monkeypatch):
        from src.game_manager import GameStateManager
        gm = self._answered(tmp_path)
        gm._reset_radio_call_state()
        gm._GameStateManager__radio_call_active = True
        real = time.time
        monkeypatch.setattr("src.game_manager.time.time", lambda: real() + 120)
        GameStateManager._begin_radio_call(gm, str(0x2F1F))
        assert not gm._GameStateManager__radio_operator.is_connected
        assert any(r.endswith("dial_tone.wav") for r in gm.rings)

    def test_a_light_plugin_settlers_second_answer_is_still_that_call(self, tmp_path):
        """A registry settler from a light plugin: the six-digit ref_id is not the low bits of their form id.
        The first answer matched them by their full id; the second used the ref_id and opened the
        switchboard - the dial tone over the caller."""
        from src.incoming_calls import Offer, papyrus_form_id
        gm = _manager(tmp_path)
        settler = Offer("Zelda Locke", "", "checkin", "", 610.0,
                        persona={"name": "Zelda Locke", "ref_id": "000A12", "settler_full": "FE012A12"})
        gm._last_answered = (settler, time.time())
        assert gm._answered_again(papyrus_form_id("FE012A12")) is settler


class TestAPlaceReportedOnACallIsFiledUnderItsSave:
    """A contact's place reported during a call was recorded without the save: last_seen_world stayed on
    the save they were last met in face to face, and incoming calls in this one left them out."""

    def _book(self, tmp_path):
        from src.radio_contacts import RadioContacts
        book = RadioContacts(tmp_path / "contacts.json")
        book.observe("Piper", True, False, "piper", 1, "002F1F")
        book.record_location("002F1F", "Sanctuary", world_id="worlda")
        return book

    def test_the_answered_callers_place(self, tmp_path):
        from src.game_manager import GameStateManager
        gm = _manager(tmp_path)
        book = gm._GameStateManager__radio_contacts = self._book(tmp_path)
        gm._GameStateManager__last_world_id = "worldb"
        GameStateManager._relocate(gm, dict(PIPER), {"name": "Piper", "at": "Diamond City"})
        assert book.snapshot()["Piper"]["last_seen_world"] == "worldb"

    def test_the_place_reported_mid_call(self, tmp_path):
        gm = _manager(tmp_path)
        book = gm._GameStateManager__radio_contacts = self._book(tmp_path)
        relay = SimpleNamespace(game_name="Mantella Radio", name="Piper", bio="A reporter.", ref_id="002F1F")
        npcs = SimpleNamespace(get_all_characters=lambda: [relay])
        talk = SimpleNamespace(context=SimpleNamespace(npcs_in_conversation=npcs, world_id="worldb"))
        gm._GameStateManager__radio_call_active = True
        gm._GameStateManager__radio_ringing = None
        gm._GameStateManager__radio_dial_target = {"name": "Piper"}
        gm._refresh_callee_place(talk, {cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:Piper|at:Diamond City"})
        assert book.snapshot()["Piper"]["last_seen_world"] == "worldb"
