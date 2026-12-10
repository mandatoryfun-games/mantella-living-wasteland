"""A spoken command for the game is not somebody's name.

A command an add-on pack takes from the player's words, capitalised by speech-to-text, was looked up like a name:
a companion was handed an old line about an artillery strike "on their position" as a memory, and the summary then
recorded the command itself.
"""
from types import SimpleNamespace

import pytest

from src import addons
from src.conversation.conversation_db import ConversationDB
from src.remember import recollect


@pytest.fixture(autouse=True)
def a_pack_with_a_command():
    addons.use(SimpleNamespace(__name__="fake_pack", is_game_command=lambda text: "hold position" in (text or "").lower()))
    yield
    addons.use(addons.UNSET)

WORLD = "w1"


def _db(tmp_path):
    db = ConversationDB(tmp_path / "conv.db")
    c = db.start_conversation(WORLD)
    db.end_conversation(c, game_days=730.0)
    db.save_message(c, WORLD, "Cait", "079305", "user", "I'm going to call an artillery strike on their position",
                    created_at=1.0)
    db.save_message(c, WORLD, "Cait", "079305", "assistant", "Lorenzo was mad.", created_at=2.0)
    return db


def test_a_command_brings_back_nothing(tmp_path):
    db = _db(tmp_path)
    for said in ("Hold Position", "Hold position.", "hold position"):
        assert recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", said) == "", said
    db.close()


def test_a_name_still_does(tmp_path):
    db = _db(tmp_path)
    assert "mention Lorenzo 1 time" in recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Lorenzo")
    db.close()


def test_the_memory_graph_is_given_no_terms_for_it_either():
    assert recollect.candidate_terms("Hold Position", set()) == []
    assert recollect.candidate_terms("Ask Lorenzo Cabot", set()) != []


def test_a_sentence_that_only_holds_the_words_is_still_read():
    assert recollect.candidate_terms("I got a new position at the Castle with Preston Garvey", set()) != []
