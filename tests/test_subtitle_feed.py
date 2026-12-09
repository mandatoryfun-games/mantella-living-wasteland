import json
import logging
from pathlib import Path
from unittest import mock

import pytest

from src.subtitle_feed import PLAYER_REF_ID, EchoFilter, SubtitleFeed, is_skippable_line


def write_records(path: Path, records: list[dict]):
    with open(path, "a", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record) + "\n")


def record(speaker: str, text: str, t: int = 1000) -> dict:
    return {"t": t, "type": "SUBTITLE", "speaker": speaker, "text": text}


class TestTailing:
    def test_poll_returns_lines_written_after_open(self, tmp_path: Path):
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        write_records(path, [record("0x00002F25", "I'm listening.")])

        assert [r["text"] for r in feed.poll()] == ["I'm listening."]

    def test_partial_line_is_not_consumed_until_complete(self, tmp_path: Path):
        """The plugin writes from the game thread; a poll can land mid-line."""
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        with open(path, "a", encoding="utf-8") as f:
            f.write('{"t":1,"speaker":"0x00002F25","text":"Half a li')

        assert feed.poll() == []

        with open(path, "a", encoding="utf-8") as f:
            f.write('ne."}\n')

        assert [r["text"] for r in feed.poll()] == ["Half a line."]

    def test_truncation_restarts_from_the_beginning(self, tmp_path: Path):
        """The capture file is routinely deleted between sessions."""
        path = tmp_path / "subtitles.jsonl"
        write_records(path, [record("0x00002F25", "Before the wipe.")])
        feed = SubtitleFeed(path)

        path.unlink()
        write_records(path, [record("0x00002F25", "After the wipe.")])

        assert [r["text"] for r in feed.poll()] == ["After the wipe."]

    def test_unreadable_file_is_reported_not_swallowed(self, tmp_path: Path, caplog):
        """A poll that cannot open the file must say so.

        The game holds this file open while it plays. When that stopped the
        reader from opening it, every poll returned an empty list in silence and
        the capture looked like it was simply finding nothing to read — the
        failure was invisible for days. Whatever the reason, it has to be said
        out loud once.
        """
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        def refuse(*args, **kwargs):
            raise PermissionError(13, "The process cannot access the file")

        with mock.patch("builtins.open", refuse):
            with caplog.at_level(logging.WARNING):
                assert feed.poll() == []

        assert "cannot access the file" in caplog.text.lower()

    def test_repeated_read_failures_are_only_reported_once(self, tmp_path: Path, caplog):
        """Polling is every few seconds — the same failure must not fill the log."""
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        def refuse(*args, **kwargs):
            raise PermissionError(13, "The process cannot access the file")

        with mock.patch("builtins.open", refuse):
            with caplog.at_level(logging.WARNING):
                for _ in range(5):
                    feed.poll()

        assert caplog.text.lower().count("cannot access the file") == 1

    def test_read_recovering_is_reported(self, tmp_path: Path, caplog):
        """Knowing when it started working again is what dates the outage."""
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        def refuse(*args, **kwargs):
            raise PermissionError(13, "denied")

        with mock.patch("builtins.open", refuse):
            feed.poll()

        write_records(path, [record("0x00002F25", "Back again.")])
        with caplog.at_level(logging.WARNING):
            assert [r["text"] for r in feed.poll()] == ["Back again."]

        assert "readable again" in caplog.text.lower()

    def test_malformed_line_is_skipped_not_fatal(self, tmp_path: Path):
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        feed = SubtitleFeed(path)

        with open(path, "a", encoding="utf-8") as f:
            f.write("not json at all\n")
        write_records(path, [record("0x00002F25", "Still fine.")])

        assert [r["text"] for r in feed.poll()] == ["Still fine."]


class TestEchoFilter:
    """Mantella's own spoken lines are displayed as subtitles too, so they come
    back through the capture file. Without suppression they would be stored a
    second time as if the NPC had said them twice."""

    def test_suppresses_a_line_mantella_just_spoke(self):
        echo = EchoFilter()
        echo.mark_spoken("Well, I've got my gun, my drink, an' my wits.")

        assert echo.is_echo("Well, I've got my gun, my drink, an' my wits.")

    def test_allows_a_line_mantella_did_not_speak(self):
        echo = EchoFilter()
        echo.mark_spoken("Something else entirely.")

        assert not echo.is_echo("Time to hit the road again?")

    def test_suppression_is_one_shot(self):
        """A generated line echoes once. If the entry stayed, a genuine later
        utterance of the same words would be discarded for the rest of the
        session — and short lines like "Hey." recur constantly."""
        echo = EchoFilter()
        echo.mark_spoken("Hey.")

        assert echo.is_echo("Hey.")
        assert not echo.is_echo("Hey.")

    def test_suppresses_a_sentence_of_a_longer_generated_line(self):
        """Taken from a real leak: the reply was generated as one block, and the
        game displayed it as separate subtitles, so an exact match found nothing
        and every sentence was recorded as if the character had said it in
        vanilla dialogue."""
        echo = EchoFilter()
        echo.mark_spoken("Nick. You're back. And — is that him, "
                         "the one you brought with you before?")

        assert echo.is_echo("Nick. You're back.")
        assert echo.is_echo("And — is that him, the one you brought with you before?")

    def test_a_short_fragment_does_not_suppress_unrelated_speech(self):
        """Containment has to be earned — a couple of common words appearing
        inside something generated must not silence real dialogue."""
        echo = EchoFilter()
        echo.mark_spoken("Well now, that is a fine idea and I agree with it.")

        assert not echo.is_echo("Well now.")

    def test_learns_which_topic_carries_generated_speech(self):
        """Generated dialogue is delivered through Mantella's own dialogue topics,
        so once one is recognised by its text the topic identifies the rest -
        exactly, regardless of how the game chunks or renders it."""
        echo = EchoFilter()
        echo.mark_spoken("Sit down a minute before you fall down.")

        # Recognised by text, which reveals the topic carrying our speech.
        assert echo.is_echo("Sit down a minute before you fall down.", topic="0x3405E7AC")

        # A later line on that topic needs no text match at all.
        assert echo.is_echo("Something never generated in this session.",
                            topic="0x3405E7AC")

    def test_a_short_common_line_does_not_condemn_the_topic_carrying_it(self):
        """Observed in the wild: a vanilla greeting topic was silenced permanently.

        Both Mantella and the base game say "Hey." Matching it consumed the entry
        and marked the VANILLA topic carrying it as one that carries generated
        speech, after which every line on that topic was dropped for the rest of
        the session. A line has to be distinctive enough to identify a topic
        before it is allowed to condemn one.
        """
        echo = EchoFilter()
        echo.mark_spoken("Hey.")

        # Suppressing this one occurrence is right — we did just say it.
        assert echo.is_echo("Hey.", topic="0x001E83F6")

        # But the topic must not have been learned off the back of it.
        assert not echo.is_echo("Sorry, I've got nothing for you today.",
                                topic="0x001E83F6")

    def test_vanilla_topics_are_never_suppressed(self):
        echo = EchoFilter()
        echo.mark_spoken("Sit down a minute before you fall down.")
        echo.is_echo("Sit down a minute before you fall down.", topic="0x3405E7AC")

        assert not echo.is_echo("We headin' out?", topic="0x0301544E")

    def test_survives_being_used_from_two_threads(self):
        """Lines are announced on the thread that generates speech and recognised
        on the thread that reads captures.

        A canary, not a proof: the window is narrow enough that this did not fail
        even at twenty thousand iterations before the store was guarded. It is kept
        so that a future change widening that window is noticed.
        """
        import threading
        echo = EchoFilter()
        errors = []

        def speak():
            try:
                for i in range(400):
                    echo.mark_spoken(f"Generated line number {i} of some length.")
            except Exception as e:  # pragma: no cover - only on failure
                errors.append(e)

        def listen():
            try:
                for i in range(400):
                    echo.is_echo(f"Something else entirely, number {i}.")
            except Exception as e:  # pragma: no cover - only on failure
                errors.append(e)

        threads = [threading.Thread(target=speak), threading.Thread(target=listen)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"concurrent use raised {errors[:1]}"

    def test_ignores_surrounding_whitespace_and_case(self):
        echo = EchoFilter()
        echo.mark_spoken("Well alright.")

        assert echo.is_echo("  well ALRIGHT.  ")


class TestSkippableLines:
    """Only emotes and blanks are discarded. Everything else is speech and gets
    recorded as said — including short lines, which are still real dialogue."""

    @pytest.mark.parametrize("text", [
        "*short cough*",
        "*sighs*",
        "  ",
        "",
    ])
    def test_emotes_and_blanks_are_skipped(self, text: str):
        assert is_skippable_line(text)

    @pytest.mark.parametrize("text", [
        "Hey.",
        "We headin' out?",
        "After you, then.",
        "The Children of Atom are dangerous. Don't trust them.",
    ])
    def test_everything_spoken_is_kept(self, text: str):
        assert not is_skippable_line(text)


class TestConversationWriter:
    """Lines are written as they arrive. Nothing is held back waiting to find
    out whether a conversation has finished — a gap only decides where one
    conversation ends and the next begins."""

    @pytest.fixture
    def db(self, tmp_path: Path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "test.db")
        db.upsert_character("world1", "Nick Valentine", "002F25")
        db.upsert_character("world1", "Old Longfellow", "014602")
        yield db
        db.close()

    def writer(self, db, gap_seconds: int = 30):
        from src.subtitle_feed import ConversationWriter
        return ConversationWriter(db, "world1", gap_seconds=gap_seconds)

    def contents(self, db):
        return [r[0] for r in db.conn.execute(
            "SELECT content FROM messages ORDER BY id").fetchall()]

    def test_lines_are_written_as_soon_as_the_pair_is_known(self, db):
        w = self.writer(db)
        w.add(record(PLAYER_REF_ID, "Are you still hunting Eddie Winter?", t=100))
        w.add(record("0x00002F25", "Every lead goes cold.", t=101))

        # No further calls, no waiting, no silence — already stored.
        assert self.contents(db) == ["Are you still hunting Eddie Winter?",
                                     "Every lead goes cold."]

    def test_banter_never_opens_a_conversation(self, db):
        w = self.writer(db)
        w.add(record("0x00002F25", "You sure you two are gonna be all right?", t=100))
        w.add(record("0x03014602", "Quit your worryin', metal man.", t=103))

        assert self.contents(db) == []

    def test_a_silence_starts_a_new_conversation(self, db):
        w = self.writer(db, gap_seconds=30)
        w.add(record(PLAYER_REF_ID, "Hey.", t=100))
        w.add(record("0x00002F25", "I'm listening.", t=101))
        w.add(record(PLAYER_REF_ID, "Back again.", t=900))
        w.add(record("0x00002F25", "So you are.", t=901))

        ids = [r[0] for r in db.conn.execute(
            "SELECT DISTINCT conversation_id FROM messages").fetchall()]
        assert len(ids) == 2

    def test_a_third_voice_closes_the_conversation(self, db):
        w = self.writer(db)
        w.add(record(PLAYER_REF_ID, "Got everything you need?", t=100))
        w.add(record("0x03014602", "Got my gun and my wits.", t=101))
        w.add(record("0x00002F25", "You two be careful.", t=104))

        rows = db.conn.execute(
            "SELECT ended_at FROM conversations").fetchall()
        assert all(r[0] is not None for r in rows)

    def test_the_menu_closing_does_not_end_the_conversation(self, db):
        """Measured in game: the menu closes when the player picks a line, and the
        reply plays afterwards. Ending on it split every conversation into a stub
        per topic and orphaned the replies."""
        w = self.writer(db, gap_seconds=99999)
        w.add(record(PLAYER_REF_ID, "How do you feel about us?", t=100))
        w.add({"t": 101, "type": "DIALOGUE_END"})
        w.add(record("0x03014602", "Ain't figured you out yet.", t=101))
        w.add(record(PLAYER_REF_ID, "Oh, nothing.", t=108))
        w.add(record("0x03014602", "Suit yourself.", t=109))

        ids = [r[0] for r in db.conn.execute(
            "SELECT DISTINCT conversation_id FROM messages").fetchall()]
        assert len(ids) == 1, "this is one conversation, not three"

    def test_a_line_keeps_the_time_it_was_spoken(self, db):
        """Captured dialogue is stored some time after it was said - sometimes much
        later, if a backlog builds. Stamping it with the moment it was written puts
        an hour of conversation at one instant and scrambles the order everything
        downstream reads it in."""
        w = self.writer(db)
        w.add(record(PLAYER_REF_ID, "Hey.", t=1786000000))
        w.add(record("0x00002F25", "I'm listening.", t=1786000005))

        stamps = [r[0] for r in db.conn.execute(
            "SELECT created_at FROM messages ORDER BY id").fetchall()]
        assert stamps == [1786000000, 1786000005]

    def test_a_conversation_records_the_in_game_day(self, db):
        """Captured conversations had no in-game date, so they never placed on the
        timeline the diary is built from. The game reports it with every context
        update, so the capture only has to be told."""
        w = self.writer(db)
        w.set_game_days(361.5)
        w.add(record(PLAYER_REF_ID, "Hey.", t=100))
        w.add(record("0x00002F25", "I'm listening.", t=101))
        w.close()

        game_days = db.conn.execute(
            "SELECT game_days FROM conversations").fetchone()[0]
        assert game_days == 361.5

    def test_emotes_are_not_written(self, db):
        w = self.writer(db)
        w.add(record(PLAYER_REF_ID, "*short cough*", t=100))
        w.add(record(PLAYER_REF_ID, "Hey.", t=101))
        w.add(record("0x00002F25", "I'm listening.", t=102))

        assert self.contents(db) == ["Hey.", "I'm listening."]


class TestCapture:
    @pytest.fixture
    def db(self, tmp_path: Path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "test.db")
        db.upsert_character("world1", "Nick Valentine", "002F25")
        yield db
        db.close()

    def make(self, tmp_path: Path, db, dry_run: bool = False):
        from src.subtitle_feed import SubtitleCapture
        path = tmp_path / "subtitles.jsonl"
        path.touch()
        return path, SubtitleCapture(path, db, "world1", dry_run=dry_run)

    def test_an_npc_never_spoken_to_is_still_captured(self, tmp_path: Path, db):
        """Only NPCs already in the runtime characters table were being captured.

        That table holds whoever has had a Mantella conversation, so dialogue with
        anyone else was silently dropped — the first NPC tested worked and the
        second did not, for no visible reason. The game's own character list knows
        them all, so fall back to it.
        """
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1",
                                  resolve_name=lambda ref: "Captain Avery"
                                  if ref == "005C82" else None)

        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID,
             "text": "What happened to the last crew?"},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x03005C82",
             "text": "They went into the Fog. That is all anyone knows."},
        ])

        assert capture.take_events() == [
            'The player said: "What happened to the last crew?"',
            'Captain Avery said: "They went into the Fog. That is all anyone knows."']
        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 2

    def test_a_speaker_nobody_can_name_talking_with_the_player_is_kept(self, tmp_path: Path, db):
        """A mod's NPCs are in no character list: their side of the talk must not be dropped while
        the player's comes through. In an exchange with the player it is kept."""
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: None)

        capture.ingest([
            {"t": 98, "type": "SUBTITLE", "speaker": "0x2A0123AB", "text": "Well hello there, sugar."},
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Who owns this place?"},
            {"t": 103, "type": "SUBTITLE", "speaker": "0x2A0123AB", "text": "Madam Rose. Do not make trouble."},
        ])

        assert capture.take_events(now=103) == [
            'The person the player is talking to said: "Well hello there, sugar."',
            'The player said: "Who owns this place?"',
            'The person the player is talking to said: "Madam Rose. Do not make trouble."']
        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 0

    def test_the_name_the_game_sends_names_a_mod_npc(self, tmp_path: Path, db):
        """(SubtitleHook v18) the line carries the speaker's name from the game itself."""
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: None)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Who owns this place?"},
            {"t": 102, "type": "SUBTITLE", "speaker": "0x2A0123AB", "name": "Madam Rose",
             "text": "I do, sugar. Do not make trouble."},
        ])
        assert capture.take_events(now=102) == [
            'The player said: "Who owns this place?"',
            'Madam Rose said: "I do, sugar. Do not make trouble."']
        # (review) not stored under the game's name: a base record's name ("Settler") merges strangers
        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 0

    def test_a_generic_bark_with_the_games_name_is_still_skipped(self, tmp_path: Path, db):
        """(review) v18 names every speaker by the base record: "Raider said" for every bark in a fight."""
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: None)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": "0xFF0123AB", "name": "Raider", "text": "Die, wastelander!"},
            {"t": 300, "type": "SUBTITLE", "speaker": "0xFF0456CD", "name": "Settler", "text": "Nice day."},
        ])
        assert capture.take_events(now=400) == []

    def test_a_named_speaker_ends_a_held_bark(self, tmp_path: Path, db):
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: "Piper" if ref == "002F1F" else None)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": "0xFF0123AB", "text": "Move along."},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F1F", "text": "Charming."},
            {"t": 103, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Ignore him."},
        ])
        assert not any("Move along" in e for e in capture.take_events(now=103))

    def test_a_known_name_still_wins_over_the_games(self, tmp_path: Path, db):
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: "Piper" if ref == "002F1F" else None)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Hey."},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F1F", "name": "Piper Wright", "text": "Hey yourself."},
        ])
        assert capture.take_events(now=101)[-1] == 'Piper said: "Hey yourself."'

    def test_an_unnamed_bark_with_no_player_line_near_is_still_skipped(self, tmp_path: Path, db):
        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", resolve_name=lambda ref: None)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": "0xFF0123AB", "text": "Move along."},
            {"t": 200, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Hello?"},
            {"t": 260, "type": "SUBTITLE", "speaker": "0xFF0456CD", "text": "Nothing to see here."},
        ])
        events = capture.take_events(now=400)
        assert not any("Move along" in e or "Nothing to see" in e for e in events), events

    def test_records_can_be_handed_in_directly(self, tmp_path: Path, db):
        """The game pushes lines to us as they are spoken.

        Tailing a file the game holds open meant nothing was read until the game
        let go of it, so a whole session arrived at once, after the fact. Records
        arrive over the same HTTP interface the rest of the game already uses.
        """
        _, capture = self.make(tmp_path, db)

        taken = capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID,
             "text": "Are you still hunting Eddie Winter?"},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F25",
             "text": "Every lead goes cold, but I keep at it."},
        ])
        capture.close_idle(now=500)

        assert taken == 2
        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 2

    def test_pushed_records_are_offered_to_the_live_conversation(self, tmp_path: Path, db):
        """The point of pushing: a line is available to react to straight away."""
        _, capture = self.make(tmp_path, db)

        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID,
             "text": "What do you make of the Institute?"},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F25",
             "text": "Nothing good, that's for certain."},
        ])

        assert capture.take_events() == [
            'The player said: "What do you make of the Institute?"',
            'Nick Valentine said: "Nothing good, that\'s for certain."']

    def test_pushed_records_still_drop_our_own_generated_dialogue(self, tmp_path: Path, db):
        """Echo suppression is a property of the pipeline, not of the transport."""
        _, capture = self.make(tmp_path, db)
        capture.mark_spoken("Every lead goes cold, but I keep at it.")

        capture.ingest([
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F25",
             "text": "Every lead goes cold, but I keep at it."},
        ])

        assert capture.take_events() == []

    def test_captured_conversation_is_recorded(self, tmp_path: Path, db):
        path, capture = self.make(tmp_path, db)
        write_records(path, [
            record(PLAYER_REF_ID, "Are you still hunting Eddie Winter?", t=100),
            record("0x00002F25", "Every lead goes cold, but I keep at it.", t=101),
        ])

        capture.poll(now=101)
        capture.poll(now=500)

        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 2

    def test_overheard_lines_are_offered_to_the_live_conversation(self, tmp_path: Path, db):
        """Storing a line only tells a character about it tomorrow. To react now,
        the conversation in progress has to be told what was just said."""
        path, capture = self.make(tmp_path, db)
        write_records(path, [
            record(PLAYER_REF_ID, "What do you make of the Institute?", t=100),
            record("0x00002F25", "Nothing good, that's for certain.", t=101),
        ])
        capture.poll(now=102)

        events = capture.take_events()

        assert events == ['The player said: "What do you make of the Institute?"',
                          'Nick Valentine said: "Nothing good, that\'s for certain."']

    def test_events_are_handed_over_only_once(self, tmp_path: Path, db):
        path, capture = self.make(tmp_path, db)
        write_records(path, [record(PLAYER_REF_ID, "Hey.", t=100),
                             record("0x00002F25", "I'm listening.", t=101)])
        capture.poll(now=102)

        assert capture.take_events()
        assert capture.take_events() == []

    def test_generated_speech_is_not_offered_back_as_something_overheard(
            self, tmp_path: Path, db):
        path, capture = self.make(tmp_path, db)
        capture.mark_spoken("Nothing good, that's for certain.")
        write_records(path, [
            record(PLAYER_REF_ID, "What do you make of the Institute?", t=100),
            record("0x00002F25", "Nothing good, that's for certain.", t=101),
        ])
        capture.poll(now=102)

        assert capture.take_events() == [
            'The player said: "What do you make of the Institute?"']

    def test_dry_run_logs_the_statements_it_would_run(self, tmp_path: Path, db, caplog):
        """Piped-together text says nothing about what would actually land in the
        database — the statements do."""
        import logging
        path, capture = self.make(tmp_path, db, dry_run=True)
        write_records(path, [
            record(PLAYER_REF_ID, "Are you still hunting Eddie Winter?", t=100),
            record("0x00002F25", "Every lead goes cold.", t=101),
        ])

        with caplog.at_level(logging.DEBUG):
            capture.poll(now=500)

        logged = "\n".join(r.message for r in caplog.records)
        assert "INSERT INTO messages" in logged
        assert "'Nick Valentine'" in logged
        assert "'002F25'" in logged
        assert "'user'" in logged
        assert "Are you still hunting Eddie Winter?" in logged

    def test_dry_run_writes_nothing(self, tmp_path: Path, db):
        path, capture = self.make(tmp_path, db, dry_run=True)
        write_records(path, [
            record(PLAYER_REF_ID, "Are you still hunting Eddie Winter?", t=100),
            record("0x00002F25", "Every lead goes cold, but I keep at it.", t=101),
        ])

        capture.poll(now=500)

        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 0

    def test_generated_speech_is_not_recorded_as_the_npc_speaking(self, tmp_path: Path, db):
        """The critical one: without suppression every generated line would be
        stored a second time, permanently.

        Nothing at all is stored here — with the reply suppressed there is no
        character left in the exchange, and keeping the player's line alone would
        duplicate the player's half of a conversation Mantella already recorded.
        """
        path, capture = self.make(tmp_path, db)
        capture.mark_spoken("Every lead goes cold, but I keep at it.")
        write_records(path, [
            record(PLAYER_REF_ID, "Are you still hunting Eddie Winter?", t=100),
            record("0x00002F25", "Every lead goes cold, but I keep at it.", t=101),
        ])

        capture.poll(now=500)

        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 0


class TestBackgroundPolling:
    """Conversations are only polled while one is running, but vanilla dialogue
    happens when Mantella is idle — and an exchange is only released once enough
    silence has passed, which needs a poll after it ends."""

    @pytest.fixture
    def db(self, tmp_path: Path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "test.db")
        db.upsert_character("world1", "Nick Valentine", "002F25")
        yield db
        db.close()

    def test_a_finished_conversation_is_closed_without_anyone_asking(self, tmp_path: Path, db):
        """Silence ends a conversation, and silence is the absence of an event.

        `add` only notices the gap when the next line arrives, so the last
        conversation of a session would stay open until shutdown — and an open
        conversation looks abandoned to the recovery that hunts for interrupted
        ones. The background tick is what closes it.
        """
        import time as real_time

        from src.subtitle_feed import SubtitleCapture
        capture = SubtitleCapture(None, db, "world1", gap_seconds=5)
        capture.ingest([
            {"t": 100, "type": "SUBTITLE", "speaker": PLAYER_REF_ID,
             "text": "Are you still hunting Eddie Winter?"},
            {"t": 101, "type": "SUBTITLE", "speaker": "0x00002F25",
             "text": "Every lead goes cold, but I keep at it."},
        ])
        assert db.conn.execute(
            "SELECT count(*) FROM conversations WHERE ended_at IS NULL").fetchone()[0] == 1

        capture.start(interval_seconds=0.02)
        try:
            deadline = real_time.time() + 3
            while real_time.time() < deadline:
                if db.conn.execute(
                        "SELECT count(*) FROM conversations "
                        "WHERE ended_at IS NOT NULL").fetchone()[0] == 1:
                    break
                real_time.sleep(0.02)

            assert db.conn.execute(
                "SELECT count(*) FROM conversations "
                "WHERE ended_at IS NOT NULL").fetchone()[0] == 1
        finally:
            capture.stop()


class TestTheTradeMenuIsNotTalk:
    """Opening a settler's pack has the player's character say the game's stock line and the
    settler answer; overheard, that read as "the player is trading" whatever was done (even
    handing a settler better armour), and filled settlers' diaries with repeated trading."""

    @pytest.fixture
    def db(self, tmp_path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "test.db")
        yield db
        db.close()

    def make(self, tmp_path, db):
        from src.subtitle_feed import SubtitleCapture
        return SubtitleCapture(None, db, "world1",
                               resolve_name=lambda ref: "Carey Bray" if ref == "0041AB" else None)

    @pytest.mark.parametrize("opener, answer", [
        ("I just want to trade a few things.", "Go ahead."),
        ("I want to trade a few things.", "Got it."),
        ("Let's trade some things.", "Okay."),
        ("Can we trade a few things?", "Sure thing."),
        ("Just lookin' to trade a little.", "Sure."),
        ("Just wanted to trade a few things.", "Of course."),
    ])
    def test_the_stock_exchange_is_neither_overheard_nor_stored(self, tmp_path, db, opener, answer):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": opener},
            {"t": 102.5, "type": "SUBTITLE", "speaker": "0x000041AB", "text": answer},
        ])
        capture.close_idle(now=500)
        assert capture.take_events(now=500) == []
        assert db.conn.execute("SELECT count(*) FROM messages").fetchone()[0] == 0

    def test_a_companion_answering_the_trade_command_in_her_own_words(self, tmp_path, db):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "I just want to trade a few things."},
            {"t": 101.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Time to trade a few things."},
        ])
        assert capture.take_events(now=500) == []

    def test_what_is_said_after_the_menu_is_still_heard(self, tmp_path, db):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Let's trade some things."},
            {"t": 101.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Go ahead."},
            {"t": 120.0, "type": "SUBTITLE", "speaker": "0x000041AB",
             "text": "That generator's been acting up again. I'll take a look at it tomorrow."},
        ])
        assert capture.take_events(now=500) == [
            'Carey Bray said: "That generator\'s been acting up again. I\'ll take a look at it tomorrow."']

    def test_a_short_answer_long_after_the_menu_is_not_the_menus(self, tmp_path, db):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Let's trade some things."},
            {"t": 130.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Did you get the water pumps fixed?"},
            {"t": 131.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Sure."},
        ])
        assert capture.take_events(now=500) == [
            'The player said: "Did you get the water pumps fixed?"',
            'Carey Bray said: "Sure."']

    def test_the_answer_does_not_keep_the_window_open(self, tmp_path, db):
        """(review) each answer rolled the window on: every short line within 8 s of the last
        was lost after one opener - "Hostiles!", "I've got your back."."""
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID, "text": "Let's trade some things."},
            {"t": 102.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Go ahead."},
            {"t": 108.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Hostiles!"},
            {"t": 114.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "I've got your back."},
        ])
        assert capture.take_events(now=500) == [
            'Carey Bray said: "Hostiles!"', 'Carey Bray said: "I\'ve got your back."']

    def test_an_npc_talking_about_trade_is_not_an_opener(self, tmp_path, db):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "We should trade with them."},
            {"t": 103.0, "type": "SUBTITLE", "speaker": "0x000041AB", "text": "Agreed."},
        ])
        assert len(capture.take_events(now=500)) == 2

    def test_a_real_conversation_about_trade_is_kept(self, tmp_path, db):
        capture = self.make(tmp_path, db)
        capture.ingest([
            {"t": 100.0, "type": "SUBTITLE", "speaker": PLAYER_REF_ID,
             "text": "Is there anyone around here who would trade purified water for the crops we grow?"},
            {"t": 103.0, "type": "SUBTITLE", "speaker": "0x000041AB",
             "text": "Trashcan Carla comes through every few days. She'll trade for most anything."},
        ])
        assert len(capture.take_events(now=500)) == 2

