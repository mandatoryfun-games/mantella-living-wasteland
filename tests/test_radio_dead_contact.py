"""The switchboard does not put the player through to the dead.

A contact who had been killed could still be called, and chatted normally.
Nothing on either side asked. The rule: if dead, do not dial; mark the contact
unreachable rather than deleting it; a fixed line, no LLM; the operator
stops offering the name; hostile-to-player counts the same.

The dial is now a ring: "Connecting." goes out with the callee action, and
the game's next report on that reference (MantellaRepository.BuildCalleeState:
`|dead:1` / `|hostile:1` ahead of any whereabouts) decides whether the call
goes through. No report within RING_TIMEOUT_SECONDS connects anyway.
"""
import inspect
import pathlib
import time

import pytest

from src.callee_context import callee_unreachable
from src.radio_contacts import RadioContacts
from src.radio_operator import RadioOperator


@pytest.fixture
def book(tmp_path):
    contacts = RadioContacts(path=tmp_path / "c.json")
    contacts.observe(name="Cait", is_companion=True, is_pilot=False,
                     voice_model="Cait", gender=1, ref_id="0002F20",
                     in_game_voice="NPCFCait", csv_voice="npcfcait")
    contacts.observe(name="Porter Gage", is_companion=True, is_pilot=False,
                     voice_model="Gage", gender=0, ref_id="06EBC7")
    return contacts


class TestTheGamesReport:

    def test_dead_and_hostile_are_read(self):
        assert callee_unreachable("name:Porter Gage|dead:1") == "dead"
        assert callee_unreachable("name:Porter Gage|hostile:1") == "hostile"

    def test_anyone_else_is_reachable(self):
        assert callee_unreachable("name:Cait|at:Sanctuary|km:1.2") is None
        assert callee_unreachable("") is None
        assert callee_unreachable(None) is None

    def test_papyrus_reports_it_before_the_whereabouts(self):
        psc = (pathlib.Path(__file__).resolve().parent.parent
               / "papyrus" / "MantellaRepository.psc").read_text(encoding="utf-8", errors="replace")
        body = psc[psc.index("String Function BuildCalleeState"):]
        body = body[:body.index("EndFunction")]
        assert 'radioCallee.IsDead()' in body
        assert '"|dead:1"' in body
        assert 'IsHostileToActor(Game.GetPlayer())' in body
        assert '"|hostile:1"' in body
        assert body.index("IsDead()") < body.index("IsTravelling(radioCallee)")


class TestTheBookMarksRatherThanDeletes:

    def test_marked_contacts_are_not_offered(self, book):
        book.mark_unreachable("Porter Gage", "dead")
        assert book.names() == ["Cait"]
        assert book.names(reachable_only=False) == ["Cait", "Porter Gage"]
        assert book.unreachable("Porter Gage") == "dead"
        assert book.unreachable("Cait") is None

    def test_the_entry_keeps_its_voice_and_bio(self, book, tmp_path):
        book.mark_unreachable("Porter Gage", "dead")
        again = RadioContacts(path=tmp_path / "c.json")   # from disk
        entry = again.get("Porter Gage")
        assert entry["unreachable"] == "dead"
        assert entry["voice_model"] == "Gage"

    def test_a_face_to_face_sighting_clears_it(self, book):
        book.mark_unreachable("Cait", "hostile")
        book.observe(name="Cait", is_companion=True, is_pilot=False,
                     voice_model="Cait", gender=1, ref_id="0002F20",
                     in_game_voice="NPCFCait", csv_voice="npcfcait")
        assert book.unreachable("Cait") is None
        assert "Cait" in book.names()

    def test_unknown_names_are_ignored(self, book):
        book.mark_unreachable("Nobody", "dead")
        assert book.names(reachable_only=False) == ["Cait", "Porter Gage"]


class TestTheOperatorRefusesAMarkedContact:

    def test_fixed_line_and_hang_up_no_llm(self, book):
        book.mark_unreachable("Porter Gage", "dead")
        op = RadioOperator()
        result = op.hail("get me Porter Gage", book)
        assert result.line == RadioOperator.NO_ANSWER_ON_CHANNEL
        assert result.persona is None
        assert result.hang_up is True
        assert not op.is_connected and op.is_hung_up

    def test_the_retry_list_leaves_the_name_out(self, book):
        book.mark_unreachable("Porter Gage", "dead")
        result = RadioOperator().hail("put me through to Zebediah", book)
        assert "Cait" in result.line
        assert "Gage" not in result.line

    def test_a_reachable_contact_still_connects(self, book):
        result = RadioOperator().hail("call Cait", book)
        assert result.persona and result.persona["name"] == "Cait"


class _Talk:
    def __init__(self):
        self.spoken = []
        self.connected = 0

    def speak_switchboard_line(self, text, hang_up=False):
        self.spoken.append((text, hang_up))

    def connect_dialled_contact(self):
        self.connected += 1


def _manager(book, ringing: dict | None, started: float | None = None):
    from src.game_manager import GameStateManager
    gm = GameStateManager.__new__(GameStateManager)
    gm._GameStateManager__radio_call_active = True
    gm._GameStateManager__radio_operator = RadioOperator()
    gm._GameStateManager__radio_contacts = book
    gm._GameStateManager__radio_dial_target = None
    gm._GameStateManager__talk = _Talk()
    gm._GameStateManager__radio_ringing = ringing
    gm._GameStateManager__radio_ring_started = time.time() if started is None else started
    gm.applied = []
    gm._apply_dial = lambda persona, queue_callee=True: gm.applied.append((persona["name"], queue_callee))
    return gm


def _poll(raw: str | None) -> dict:
    from src.http.communication_constants import communication_constants as cc
    return {cc.KEY_CONTEXT: {cc.KEY_CONTEXT_CUSTOMVALUES: {cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: raw}}}


class TestTheRing:

    def test_a_match_rings_instead_of_connecting_outright(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, None)
        gm._locate = lambda persona: persona
        queued = []
        import src.game_manager as gm_module
        original = gm_module.queue_action
        gm_module.queue_action = lambda a: queued.append(a)
        try:
            directive = GameStateManager._radio_dial(gm, "call Cait")
            assert directive["line"] == RadioOperator.CONNECTING
            assert "generate_after" not in directive and "rebuild_after" not in directive
            directive["then"]()
        finally:
            gm_module.queue_action = original
        assert gm._GameStateManager__radio_ringing["name"] == "Cait"
        # their name, then their id: an id whose plugin has moved is looked for again only under this name
        assert queued == ["mantella_radio_calleename_Cait", queued[1]] and queued[1].endswith(str(int("0002F20", 16)))
        assert gm.applied == [], "the persona must not swap before the game answers"

    def test_while_ringing_the_player_is_not_handed_to_the_llm(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Cait"})
        gm._GameStateManager__radio_operator._RadioOperator__connected = True
        assert GameStateManager._radio_dial(gm, "hello?") == {"silent": True}
        assert GameStateManager._radio_awaiting_name(gm) is False

    def test_no_report_yet_keeps_ringing(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Cait"})
        GameStateManager._resolve_ring(gm, _poll(""))
        assert gm._GameStateManager__radio_ringing is not None
        assert gm.applied == [] and gm._GameStateManager__talk.spoken == []

    def test_alive_connects_and_the_contact_speaks_first(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Cait", "dial_ref_id": "0002F20"})
        GameStateManager._resolve_ring(gm, _poll("name:Cait|at:Sanctuary|km:1.2"))
        assert gm._GameStateManager__radio_ringing is None
        assert gm.applied == [("Cait", False)]   # callee already queued by the ring
        assert gm._GameStateManager__talk.connected == 1
        assert gm._GameStateManager__talk.spoken == []

    def test_dead_gets_the_fixed_line_and_the_mark(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Porter Gage"})
        GameStateManager._resolve_ring(gm, _poll("name:Porter Gage|dead:1"))
        assert gm.applied == []
        assert gm._GameStateManager__talk.connected == 0
        assert gm._GameStateManager__talk.spoken == [(RadioOperator.NO_ANSWER_ON_CHANNEL, True)]
        assert book.unreachable("Porter Gage") == "dead"
        assert gm._GameStateManager__radio_operator.is_hung_up

    def test_hostile_counts_the_same(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Cait"})
        GameStateManager._resolve_ring(gm, _poll("name:Cait|hostile:1"))
        assert book.unreachable("Cait") == "hostile"
        assert gm._GameStateManager__talk.spoken == [(RadioOperator.NO_ANSWER_ON_CHANNEL, True)]

    def test_silence_from_the_game_connects_after_the_timeout(self, book):
        from src.game_manager import GameStateManager
        gm = _manager(book, {"name": "Cait"}, started=time.time() - GameStateManager.RING_TIMEOUT_SECONDS - 1)
        GameStateManager._resolve_ring(gm, _poll(""))
        assert gm.applied == [("Cait", False)]
        assert gm._GameStateManager__talk.connected == 1

    def test_the_poll_path_resolves_the_ring(self):
        from src.game_manager import GameStateManager
        src = inspect.getsource(GameStateManager.continue_conversation)
        assert "self._resolve_ring(input_json)" in src

    def test_reset_forgets_the_ring(self):
        from src.game_manager import GameStateManager
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__radio_ringing = {"name": "Cait"}
        GameStateManager._reset_radio_call_state(gm)
        assert gm._GameStateManager__radio_ringing is None


class TestThePageShowsIt:

    def test_unreachable_is_shown_not_hidden(self):
        from src.ui.radio_contacts_page import build_contacts_html
        html = build_contacts_html({
            "Cait": {"name": "Cait", "is_companion": True},
            "Porter Gage": {"name": "Porter Gage", "is_companion": True, "unreachable": "dead"},
        })
        assert "Porter Gage" in html
        assert "unreachable (dead)" in html
        assert html.count("reachable") >= 2
