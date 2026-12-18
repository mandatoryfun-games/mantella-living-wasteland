"""Notes, books, terminals: what the player reads reaches the NPCs, and can
be read aloud on request.

SubtitleHook v15 captures the page text when the book menu opens and the
entry text when a terminal shows it, as records of type "book" / "terminal"
(title in "title", long text in consecutive parts). Mantella tells the
conversation the player read it - as something looked at, not said - and
"read this out" hands the NPC the text to read aloud a page at a time.
"""
import inspect

from src.reading import (ReadingLog, wants_read_aloud, wants_next_page, wants_stop_reading,
                         read_event, Reading, PAGE_CHARS)

NOTE = {"t": 100.0, "type": "book", "speaker": "0x0001ABCD", "title": "Raider's Note",
        "text": "Boss says hit the caravan at dawn. Bring the good rifles."}


class TestCapturedReads:

    def test_a_note_becomes_a_read_event_not_speech(self):
        log = ReadingLog(now=lambda: 100.5)
        assert log.record(NOTE)
        events = log.take_events()
        assert len(events) == 1
        e = events[0]
        assert 'read a note titled "Raider\'s Note"' in e
        assert "Boss says hit the caravan" in e
        assert "do not answer it" in e
        assert " said:" not in e
        assert log.take_events() == []            # once

    def test_a_terminal_entry_waits_for_its_parts_then_is_one_event(self):
        clock = {"t": 100.0}
        log = ReadingLog(now=lambda: clock["t"])
        log.record({"t": 100.0, "type": "terminal", "speaker": "0x0", "text": "ENTRY 1: reactor status nominal."})
        log.record({"t": 101.0, "type": "terminal", "speaker": "0x0", "text": "ENTRY 2: coolant low."})
        assert log.take_events() == []             # still within the join window
        clock["t"] = 110.0
        events = log.take_events()
        assert len(events) == 1
        assert "reactor status nominal" in events[0] and "coolant low" in events[0]
        assert "terminal entry" in events[0]

    def test_a_long_book_is_excerpted(self):
        log = ReadingLog(now=lambda: 100.0)
        log.record({**NOTE, "text": "word " * 500})
        e = log.take_events()[0]
        assert "only the start of it" in e
        assert len(e) < 900

    def test_other_record_types_are_ignored(self):
        log = ReadingLog()
        assert not log.record({"type": "npc", "text": "Hello", "speaker": "0x1"})
        assert log.last() is None


class TestReadingAloud:

    def test_the_triggers(self):
        for t in ("read this out", "Cait, read it to me", "what does it say?", "read the note please"):
            assert wants_read_aloud(t), t
        assert not wants_read_aloud("I read this note yesterday and it was boring, honestly")
        for t in ("go on", "keep reading", "next page"):
            assert wants_next_page(t), t
        assert wants_stop_reading("that's enough")

    def test_pages_in_order_then_the_end(self):
        log = ReadingLog(now=lambda: 100.0)
        long_text = " ".join(f"Sentence number {i} of the diary." for i in range(120))
        log.record({**NOTE, "text": long_text})
        first = log.start_reading_aloud()
        assert "read a note titled" in first and "word for word" in first
        assert "page 1 of" in first and "Sentence number 0" in first
        assert log.reading_aloud
        seen = first
        pages = 1
        while True:
            nxt = log.next_page()
            if "end of it" in nxt:
                break
            pages += 1
            seen += nxt
        assert pages >= 3
        assert "Sentence number 119" in seen
        assert not log.reading_aloud

    def test_a_short_note_is_one_page_marked_last(self):
        log = ReadingLog(now=lambda: 100.0)
        log.record(NOTE)
        first = log.start_reading_aloud()
        assert "last of it" in first
        assert "end of it" in log.next_page()

    def test_nothing_read_yet(self):
        assert ReadingLog().start_reading_aloud() is None

    def test_pages_respect_the_size(self):
        from src.reading import _paginate
        for p in _paginate("abc. " * 2000):
            assert len(p) <= PAGE_CHARS + 2


class TestWiring:

    def test_the_capture_routes_read_records_to_the_log(self):
        from src import subtitle_feed
        src = inspect.getsource(subtitle_feed.SubtitleCapture.ingest)
        assert "READ_TYPES" in src or "reading" in src

    def test_game_manager_delivers_read_events_and_handles_read_aloud(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "take_read_events()" in src
        assert "wants_read_aloud(text)" in src
        assert "wants_next_page(text)" in src
        assert "start_reading_aloud()" in src and "next_page()" in src


class TestHackingScreenAndMarkup:
    """The hacking minigame's status lines were announced as a terminal entry the player
    read, and notes went to the model with the game's markup in them."""

    def test_hacking_status_lines_are_recognised(self):
        from src.reading import ReadingLog, is_hacking_output
        for text in ("Entry denied. Likeness=0 Entry denied. Likeness=1 Entry denied. Likeness=1 Init Lockout",
                     "Entry denied. Likeness=1 Error Entry denied. Likeness=0", "Error", "Password Accepted.",
                     "Dud Removed. Tries Reset. Exact match! Please wait", "4 attempt(s) left"):
            assert is_hacking_output(text), text
        assert not is_hacking_output("Shipment log: 40 crates left. Error on the second run.")

    def test_the_hacking_board_is_the_hacking_screen_too(self):
        """v16 delivered the board of addresses and symbols as a terminal entry and a companion answered
        it as if it were text to read. It is the hack, not a read - and a lockout buried in it still counts."""
        from src.reading import ReadingLog, is_hacking_output
        board = ("0x4330 #,*|.+'[^-,; 0x43F0 %$?_(-/.-'_: 0x433C {_%+>\\;$'%:\" 0x43FC \\*|^;$?|.%TO 0x4348 *,{\"=??\"'\"$\\ "
                 "0x4408 LL\":\\!=\\%__! 0x4378 +_<-)<WIND{] 0x4438 ,,*|\\*$_=`^= 0x4384 %*||$|#+$:@@ >SALT >FIND")
        assert is_hacking_output(board)
        assert not is_hacking_output("Shipment 0x4330 arrived; the second crate was short.")
        log = ReadingLog(now=lambda: 100.0)
        assert log.record({"type": "terminal", "text": board, "t": 100.0})
        assert log.last() is None and log.take_events() == []
        assert log.record({"type": "terminal", "text": board + " Entry denied. Likeness=1 Init Lockout", "t": 120.0})
        events = log.take_events()
        assert len(events) == 1 and "locked them out" in events[0] and log.last() is None

    def test_a_hack_is_one_event_at_its_end(self):
        # one result line: "the player failed to hack the terminal", or "hacked into a terminal"
        from src.reading import ReadingLog, HACK_FAIL_EVENT, HACK_WIN_EVENT
        log = ReadingLog(now=lambda: 200.0)
        for text, t in (("Entry denied.", 100.0), ("Likeness=1", 100.5), ("Entry denied.", 103.0), ("Likeness=0", 103.5)):
            assert log.record({"type": "terminal", "text": text, "speaker": "0", "t": t})
        assert log.take_events() == [] and log.last() is None          # quiet while it runs, nothing "read"
        log.record({"type": "terminal", "text": "Init Lockout", "speaker": "0", "t": 110.0})
        assert log.take_events() == [HACK_FAIL_EVENT]
        assert log.take_events() == []                                   # once
        log.record({"type": "terminal", "text": "Exact match!", "speaker": "0", "t": 400.0})
        log.record({"type": "terminal", "text": "Please wait", "speaker": "0", "t": 401.0})
        log.record({"type": "terminal", "text": "Password Accepted.", "speaker": "0", "t": 403.0})
        assert log.take_events() == [HACK_WIN_EVENT]                    # not twice for match + accepted
        # a real entry after getting in is still a reading
        assert log.record({"type": "terminal", "text": "Shipment log: 40 crates left for Lexington.", "speaker": "0", "t": 410.0})
        assert log.last() is not None

    def test_markup_is_stripped_from_notes(self):
        from src.reading import ReadingLog, clean_text
        raw = ('<p align="center"> The Boogeyman Banished? By Piper Wright </p>[pagebreak]<p align="left"> '
               "We've all succumbed to it.</p><font face='$HandwrittenFont'> Fear not. </font>")
        cleaned = clean_text(raw)
        assert "<" not in cleaned and "pagebreak" not in cleaned and "$HandwrittenFont" not in cleaned
        assert "The Boogeyman Banished? By Piper Wright" in cleaned and "Fear not." in cleaned
        log = ReadingLog(now=lambda: 100.0)
        assert log.record({"type": "book", "title": "Fear Not", "text": raw, "speaker": "F1", "t": 100.0})
        event = log.take_events()[0]
        assert "<font" not in event and "Fear not." in event
