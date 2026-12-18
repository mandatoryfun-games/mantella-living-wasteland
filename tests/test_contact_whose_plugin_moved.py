"""A contact from a mod whose place in the load order changed.

The stored id starts with the plugin's place; a plugin removed above it moved the place down by one and the id
named nothing. The game now looks for the same record under the other places, and tells the server what it found.
"""
from types import SimpleNamespace

from src.http.communication_constants import communication_constants as cc
from src.radio_contacts import RadioContacts
from tests.test_incoming_call_path import _check, _manager


def _book(tmp_path):
    book = RadioContacts(path=tmp_path / "radio_contacts.json")
    book.observe(name="Companion", is_companion=True, is_pilot=False, voice_model="v", gender=1,
                 ref_id="00D157", dial_ref_id="5600D157")
    return book


def test_the_book_takes_the_id_the_game_found(tmp_path):
    book = _book(tmp_path)
    assert book.set_dial_ref("Companion", 0x5500D157) is True
    assert book.snapshot()["Companion"]["dial_ref_id"] == "5500D157"
    assert RadioContacts(path=tmp_path / "radio_contacts.json").snapshot()["Companion"]["dial_ref_id"] == "5500D157"


def test_a_form_id_the_game_sends_as_a_negative_number(tmp_path):
    book = _book(tmp_path)
    assert book.set_dial_ref("Companion", 0x9000D157 - (1 << 32)) is True
    assert book.snapshot()["Companion"]["dial_ref_id"] == "9000D157"


def test_another_record_is_never_taken_for_theirs(tmp_path):
    book = _book(tmp_path)
    assert book.set_dial_ref("Companion", 0x5500D158) is False
    assert book.set_dial_ref("Somebody Else", 0x5500D157) is False
    assert book.snapshot()["Companion"]["dial_ref_id"] == "5600D157"


def test_the_games_next_check_carries_it(tmp_path):
    gm = _manager(tmp_path)
    book = _book(tmp_path)
    gm._GameStateManager__radio_contacts = book
    check = _check(610)
    check["mantella_ref_fix"] = "Companion|" + str(0x5500D157)
    assert gm.incoming_check(check)[cc.KEY_REPLYTYPE] in (cc.KEY_REPLYTYPE_INCOMINGNONE, cc.KEY_REPLYTYPE_INCOMINGCALL)
    assert book.snapshot()["Companion"]["dial_ref_id"] == "5500D157"


def test_a_garbled_report_changes_nothing(tmp_path):
    gm = _manager(tmp_path)
    book = _book(tmp_path)
    gm._GameStateManager__radio_contacts = book
    for bad in ("Companion|", "|123", "Companion|abc", "Companion"):
        check = _check(610)
        check["mantella_ref_fix"] = bad
        gm.incoming_check(check)
    assert book.snapshot()["Companion"]["dial_ref_id"] == "5600D157"
