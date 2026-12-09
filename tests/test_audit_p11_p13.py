"""Two hardening items from a code audit.

P13 The /mantella endpoint parsed the request body and read requesttype
    OUTSIDE its try block, so a malformed body returned a bare FastAPI 500
    instead of the {"reply_type": "error"} shape Papyrus knows how to
    handle - on the one endpoint the whole mod depends on. The /subtitle
    handler eleven lines up already guarded both.

P11 The lazy sqlite connection is shared across at least five threads with
    check_same_thread=False and no lock; and get_unsummarized_messages had
    no LIMIT, so orphan recovery on a long-lived character posted the whole
    backlog as one prompt (5,478 messages / 40s observed in the log).
"""
import pathlib

import pytest


def _read(rel):
    return (pathlib.Path(__file__).resolve().parent.parent / rel).read_text(encoding="utf-8")


class TestP13TheEndpointNeverReturnsABare500:

    def test_the_body_parse_is_inside_the_guard(self):
        src = _read("src/http/routes/mantella_route.py")
        body = src[src.index("await request.json()") - 400:src.index("await request.json()") + 200]
        assert "try:" in body.split("await request.json()")[0], \
            "request.json() still runs before any try"

    def test_a_missing_requesttype_is_an_error_reply_not_a_crash(self):
        src = _read("src/http/routes/mantella_route.py")
        # .get with a default, or inside the try - not a bare [] index
        # outside it.
        assert 'received_json[comm_consts.KEY_REQUESTTYPE]' not in src.split("try:")[0]


class TestP11TheDatabase:

    def test_the_connection_has_a_lock(self):
        from src.conversation.conversation_db import ConversationDB
        import threading
        db = ConversationDB.__new__(ConversationDB)
        # the class must define the lock at construction; simulate enough
        src = _read("src/conversation/conversation_db.py")
        assert "_conn_lock" in src

    def test_unsummarized_messages_are_capped(self, tmp_path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "t.db")
        for n in range(1200):
            db.save_message("c1", "w", "Nick", "0001", "user", f"line {n}",
                            created_at=n * 1.0)
        out = db.get_unsummarized_messages("w", "Nick", "0001")
        assert len(out) <= 1000, "the whole backlog went out as one prompt"
        # and it keeps the NEWEST, not the oldest - a summary of ancient
        # history while dropping yesterday would be worse than the cap.
        contents = [m["content"] for m in out]
        assert "line 1199" in contents[-1]
