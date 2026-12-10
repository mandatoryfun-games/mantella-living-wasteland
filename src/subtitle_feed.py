"""Reads vanilla in-game dialogue captured by the SubtitleHook F4SEVR plugin.

The plugin writes one JSON object per subtitle to subtitles.jsonl in Mantella's
data folder. This module tails that file so captured dialogue can be fed into
conversations.
"""
import json
import re
from collections import OrderedDict
import os
import threading
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

# The player's reference is a fixed engine constant.
PLAYER_REF_ID = "0x00000014"


def frame_overheard(lines) -> str:
    """Present captured vanilla dialogue as BACKGROUND, never as an address.

    Bare "Overheard nearby: <line>" read as someone butting in: one companion
    told another's ambient chatter to shut it mid-conversation, and that
    reaction then persisted through their summaries. The lines still go
    in - reacting to what was genuinely said nearby is the point - but the
    speaker must know it is not aimed at them and needs no answer.
    """
    if not lines:
        return ""
    return ("Background chatter you can hear from other people nearby - none "
            "of it is spoken to you and none of it needs an answer, so do NOT "
            "reply to it or tell anyone to be quiet. Mention it only if it is "
            "genuinely worth remarking on: " + " ".join(lines))

# Longest silence still considered part of the same exchange.
DEFAULT_EXCHANGE_GAP_SECONDS = 30

# Marks conversations this module wrote, so they can be found - and removed - later.
CAPTURE_SOURCE = "vanilla_capture"

# Record type the plugin writes when the dialogue menu closes.
DIALOGUE_END = "DIALOGUE_END"

# Holotapes, terminals and public-address audio carry the PLAYER's reference
# id, because no actor is speaking them. The player also has real voiced
# dialogue, so the id alone cannot separate the two - what separates them is
# company. A dialogue-wheel line lands within seconds of an NPC speaking; a
# holotape plays into silence. Longer than a natural reply gap, short enough
# that a tape played after a chat is not mistaken for one.
RECORDING_WINDOW_SECONDS = 20.0

# Silence alone is not enough to call something a recording: the player can
# perfectly well say "Hello?" with nobody answering. A holotape is also
# LONG - continuous narration rather than a conversational turn. Both signals
# are needed, which keeps short unanswered lines attributed to the player as
# they always were. A heuristic, deliberately biased towards leaving things
# alone.
RECORDING_MIN_CHARS = 80

# Shortest fragment of a generated line that may be recognised inside it. Below
# this, common phrasing would start silencing genuine dialogue.
MIN_ECHO_FRAGMENT_CHARS = 15

# a speaker no list can name, in an exchange with the player
UNNAMED_PARTNER = 'The person the player is talking to said: "{text}"'

# Most overheard lines held for the conversation in progress. Older ones are
# dropped rather than delivered late, when they no longer relate to anything.
MAX_PENDING_EVENTS = 20

# Overheard lines older than this are not handed over: the next conversation may start an hour later somewhere
# else, and was told an old fight's barks as background chatter it could hear.
OVERHEARD_MAX_AGE_SECONDS = 180


def normalise_ref_id(form_id: str) -> str:
    """Captured FormIDs carry a plugin index the database's ref ids do not.

    A base-game NPC is captured as 0x00002F25 and stored as 002F25; a DLC one as
    0x03014602 and stored as 014602. The low six hex digits are the join key.
    """
    digits = form_id[2:] if form_id.lower().startswith("0x") else form_id
    return digits.upper().rjust(6, "0")[-6:]


def name_for_ref_id(conversation_db, world_id: str, ref_id: str, resolve_name=None, game_name: str = ""):
    """Who this ref id belongs to, or None if nobody can name them.

    The runtime characters table only knows NPCs who have had a Mantella
    conversation. Consulting only that silently dropped every other NPC's
    dialogue, which looked like capture working for one character and not the
    next. `resolve_name` falls back to the game's own character list.
    """
    character = conversation_db.get_character(world_id, ref_id)
    if character and character.get("npc_name"):
        return character["npc_name"]
    if resolve_name:
        found = resolve_name(ref_id)
        if found:
            return found
    # (SubtitleHook v18) the game's own name for the speaker, sent with the line: a mod's
    # NPCs are in no list a form id can be looked up in
    return (game_name or "").strip() or None


def is_skippable_line(text: str) -> bool:
    """True only for subtitles that are not speech: emotes and blanks.

    Everything actually said is recorded. An earlier version also discounted
    anything under twenty characters as filler, but measured against a real
    conversation that discarded three lines in four — "We headin' out?" and
    "After you, then." are short and are still things a character said.
    """
    stripped = text.strip()
    if not stripped:
        return True
    # Emotes are described rather than spoken: *short cough*, *sighs*
    return stripped.startswith("*") and stripped.endswith("*")


class TradeMenu:
    """The trade menu's stock exchange, which is not a conversation.

    Opening a companion's or settler's pack has the player's character say one of the game's
    canned lines - "I just want to trade a few things.", "Let's trade some things.", "Can we
    trade a few things?" - and the other answer "Go ahead." / "Sure." / "Okay.". Overheard, that
    read as the player trading, whatever was actually done (handing a settler better armour
    had a companion calling the player a shopkeeper), and settlers' diaries filled with "they wanted
    to trade a few things, several times". The exchange is the menu opening: nothing was said.
    The hand-over itself reaches the conversation as the game's own event.
    """
    OPENER_WORDS = 8          # the longest stock opener is eight words
    ACK_SECONDS = 8.0         # the answer lands within a few seconds of the opener
    ACK_CHARS = 32            # "Sure thing." / "Of course." / "Go ahead."
    TRADE = re.compile(r"\btrad(?:e|ing)\b", re.I)

    def __init__(self) -> None:
        self._opened_at: float | None = None

    def is_menu_line(self, rec: dict) -> bool:
        text = str(rec.get("text", "") or "").strip()
        t = float(rec.get("t") or 0.0)
        is_player = normalise_ref_id(rec.get("speaker", "")) == normalise_ref_id(PLAYER_REF_ID)
        short_trade = bool(self.TRADE.search(text)) and len(text.split()) <= self.OPENER_WORDS
        if is_player and short_trade:
            # the player's lines in this feed are the game's voiced ones: a short one about
            # trading is the menu's opener
            self._opened_at = t
            return True
        if not is_player and self._opened_at is not None and 0 <= t - self._opened_at <= self.ACK_SECONDS \
                and (len(text) <= self.ACK_CHARS or short_trade):
            # one answer per opener (review: the window must not roll on from answer to
            # answer, or every short line after it is lost); a companion answers the trade
            # command in her own words, "Time to trade a few things."
            self._opened_at = None
            return True
        return False


def _sql(value) -> str:
    """Renders a value the way it would appear in a statement, for dry-run output."""
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"


class ConversationWriter:
    """Writes captured dialogue to the database as it arrives.

    Nothing is held back waiting to discover whether a conversation has ended.
    Each line is stored the moment its conversation is known, so a crash or a
    quit loses nothing. A silence only decides where one conversation ends and
    the next begins — get that wrong and two conversations merge, rather than
    speech going unrecorded.

    The one thing that must be buffered is a leading player line: until a
    character replies there is nobody to attribute the conversation to.
    """

    def __init__(self, conversation_db, world_id: str, resolve_name=None,
                 gap_seconds: int = DEFAULT_EXCHANGE_GAP_SECONDS,
                 dry_run: bool = False):
        self.__db = conversation_db
        self.__world_id = world_id
        # The runtime characters table only holds NPCs who have had a Mantella
        # conversation, so on its own it silently drops everyone else. This falls
        # back to the game's own character list, which knows them all.
        self.__resolve_name = resolve_name
        self.__gap_seconds = gap_seconds
        self.__dry_run = dry_run
        self.__player = normalise_ref_id(PLAYER_REF_ID)

        self.__conversation_id: str | None = None
        self.__npc_ref_id: str | None = None
        self.__npc_name: str | None = None
        self.__last_ts: float = 0
        self.__unattributed: list[dict] = []
        # In-game date, as last reported by the game. Captured dialogue has no
        # notion of it, so without this a conversation never places on the
        # timeline the diary is built from.
        self.__game_days: float | None = None

    def set_game_days(self, game_days: float | None):
        if game_days is not None:
            self.__game_days = game_days

    def add(self, rec: dict):
        # The menu-close record marks the end of the PLAYER'S TURN, not the end of
        # the conversation: the reply plays after the menu has gone, and selecting
        # each topic closes the menu again. Treating it as a terminator split one
        # conversation into a stub per topic and orphaned every reply. Silence
        # remains the signal for a conversation having ended.
        if rec.get("type") == DIALOGUE_END:
            return

        text = rec.get("text", "")
        if is_skippable_line(text):
            return

        speaker = normalise_ref_id(rec.get("speaker", ""))
        timestamp = rec.get("t", 0)

        if self.__conversation_id and (timestamp - self.__last_ts) > self.__gap_seconds:
            self.close()

        if speaker == self.__player:
            if self.__conversation_id:
                self.__write(rec, is_player=True)
            else:
                # Nobody has replied yet, so there is no one to attribute it to.
                self.__unattributed.append(rec)
            self.__last_ts = timestamp
            return

        # A different character means this is no longer a conversation between
        # two parties, so the previous one is over.
        if self.__conversation_id and speaker != self.__npc_ref_id:
            self.close()

        if not self.__conversation_id:
            if not self.__unattributed:
                # Nothing said to them: overheard speech, not a conversation.
                return
            if not self.__open(speaker, self.__first_line_time()):
                self.__unattributed.clear()
                return
            for pending in self.__unattributed:
                self.__write(pending, is_player=True)
            self.__unattributed.clear()

        self.__write(rec, is_player=False)
        self.__last_ts = timestamp

    def close_if_idle(self, now: float):
        """Ends a conversation nothing has been added to for the gap.

        `add` only notices the gap when the next line turns up, so without this
        the last conversation of a session stays open until shutdown.
        """
        if self.__conversation_id and (now - self.__last_ts) > self.__gap_seconds:
            self.close()

    def __first_line_time(self) -> float:
        """When the conversation began — the first thing said in it, which may be a
        player line held back until someone replied."""
        if self.__unattributed:
            return self.__unattributed[0].get("t", 0)
        return 0

    def __open(self, npc_ref_id: str, started_at: float = 0, game_name: str = "") -> bool:
        name = name_for_ref_id(self.__db, self.__world_id, npc_ref_id,
                               self.__resolve_name, game_name)
        if not name:
            logger.debug(f"Not recording dialogue with unknown ref id {npc_ref_id}")
            return False
        self.__npc_ref_id = npc_ref_id
        self.__npc_name = name

        if self.__dry_run:
            self.__conversation_id = "<dry-run>"
            self.__report(
                "INSERT INTO conversations (id, world_id, started_at, source) "
                f"VALUES ({_sql(self.__conversation_id)}, {_sql(self.__world_id)}, "
                f"<now>, {_sql(CAPTURE_SOURCE)});")
            return True

        self.__conversation_id = self.__db.start_conversation(
            self.__world_id, source=CAPTURE_SOURCE, started_at=started_at or None)
        return True

    def __write(self, rec: dict, is_player: bool):
        role = "user" if is_player else "assistant"
        text = rec.get("text", "")

        if self.__dry_run:
            self.__report(
                "INSERT INTO messages (conversation_id, world_id, npc_name, npc_ref_id, "
                f"role, content) VALUES ({_sql(self.__conversation_id)}, "
                f"{_sql(self.__world_id)}, {_sql(self.__npc_name)}, "
                f"{_sql(self.__npc_ref_id)}, {_sql(role)}, {_sql(text)});")
            return

        # Stamped with when it was said, not when it reached here — a backlog can
        # be an hour old, and everything downstream reads these in order.
        self.__db.save_message(
            self.__conversation_id, self.__world_id, self.__npc_name, self.__npc_ref_id,
            role, text, created_at=rec.get("t") or None,
        )

    def __report(self, statement: str):
        logger.log(23, f"[dry run] {statement}")

    def close(self):
        """Ends the conversation in progress, if any."""
        if not self.__conversation_id:
            return
        if self.__dry_run:
            self.__report("UPDATE conversations SET ended_at = <now> WHERE id = "
                          f"{_sql(self.__conversation_id)};")
        else:
            self.__db.end_conversation(self.__conversation_id,
                                       game_days=self.__game_days,
                                       ended_at=self.__last_ts or None)
            logger.log(23, f"Recorded dialogue with {self.__npc_name}")
        self.__conversation_id = None
        self.__npc_ref_id = None
        self.__npc_name = None
        self.__unattributed.clear()


class SubtitleCapture:
    """Turns captured vanilla dialogue into stored conversations.

    Owns the reading, the echo suppression, the assembly across polls and the
    writing, so callers only have to poll it and tell it what has been spoken.
    """

    # the age of overheard lines (set again in __init__; here for a capture made without it)
    __clock = time.monotonic
    __latest_t: float = 0.0
    __latest_at: float = 0.0

    def __init__(self, path, conversation_db, world_id: str,
                 dry_run: bool = False,
                 gap_seconds: int = DEFAULT_EXCHANGE_GAP_SECONDS,
                 resolve_name=None, clock=None):
        # Only set when tailing a file, which nothing does in normal use any more —
        # the game posts lines as they are spoken. Kept so a capture file can still
        # be replayed by hand when working out what the game actually emitted.
        self.__feed = SubtitleFeed(path) if path else None
        self.__echo = EchoFilter()
        self.__trade_menu = TradeMenu()
        self.__resolve_name = resolve_name
        self.__writer = ConversationWriter(conversation_db, world_id,
                                           resolve_name=resolve_name,
                                           gap_seconds=gap_seconds,
                                           dry_run=dry_run)
        self.__db = conversation_db
        self.__world_id = world_id
        # Lines overheard since the conversation in progress last looked. Storing a
        # line only tells a character about it in some later conversation; to react
        # to it now, the one already running has to be told.
        self.__events: list[tuple[float, str]] = []          # (when the line was said, the line)
        # How old a line is, on the game PC's wall clock (the line's "t"): the newest line's time, carried on by
        # this clock since it arrived, without assuming the two clocks agree. Menus and loading screens count.
        self.__clock = clock or time.monotonic
        self.__latest_t: float = 0.0
        self.__latest_at: float = 0.0
        # When anyone other than the player last spoke - see
        # RECORDING_WINDOW_SECONDS.
        self.__last_other_speaker_t: float = 0.0
        # Player lines held until something answers them - see
        # __resolve_pending.
        self.__pending_player: list[tuple[float, str]] = []
        # a mod's NPC no list can name: kept when it is talking with the
        # player - within the window of a player line - and held briefly when it speaks first
        self.__last_player_t: float = 0.0
        self.__held_unnamed: list[tuple[float, str]] = []
        # Two locks, deliberately. Reading and storing can take a while — a backlog
        # means many writes — and the request path must never wait on that, so what
        # it touches is guarded separately and only ever briefly.
        self.__poll_lock = threading.Lock()
        self.__events_lock = threading.Lock()
        self.__stop = threading.Event()
        self.__thread: threading.Thread | None = None
        # What the player READS (SubtitleHook v15: notes, books, terminals).
        # Not dialogue: never stored as a conversation, never "X said".
        from src.reading import ReadingLog
        self.__reading = ReadingLog()

    @property
    def reading(self):
        return self.__reading

    def take_read_events(self) -> list[str]:
        """The 'player just read X' lines not yet delivered, once each."""
        return self.__reading.take_events()

    def start(self, interval_seconds: float = 15.0):
        """Ticks on its own from here on.

        Lines arrive by HTTP as they are spoken, so nothing here reads them. What
        this is for is the end of a conversation: `add` only notices the silence
        when the next line turns up, so without a tick the last conversation of a
        session would sit open until shutdown — and an open conversation looks
        abandoned to the recovery that hunts for interrupted ones.
        """
        if self.__thread:
            return

        def loop():
            while not self.__stop.wait(interval_seconds):
                try:
                    self.close_idle(time.time())
                except Exception as e:
                    logger.warning(f"Vanilla dialogue capture tick failed: {e}")

        self.__thread = threading.Thread(target=loop, name="subtitle-capture", daemon=True)
        self.__thread.start()

    def stop(self):
        self.__stop.set()
        if self.__thread:
            self.__thread.join(timeout=2)
            self.__thread = None
        with self.__poll_lock:
            self.__writer.close()

    def mark_spoken(self, text: str):
        """Tells the capture a line is about to be spoken in game on our behalf."""
        self.__echo.mark_spoken(text)

    def set_game_days(self, game_days: float | None):
        """Tells the capture the in-game date the game last reported."""
        self.__writer.set_game_days(game_days)

    def __remember_event(self, rec: dict):
        """Notes an overheard line for the conversation currently in progress."""
        text = rec.get("text", "")
        if is_skippable_line(text) or rec.get("type") == DIALOGUE_END:
            return

        ref_id = normalise_ref_id(rec.get("speaker", ""))
        timestamp = rec.get("t") or 0.0
        if timestamp and timestamp >= self.__latest_t:
            self.__latest_t, self.__latest_at = timestamp, self.__clock()
        if ref_id == normalise_ref_id(PLAYER_REF_ID):
            # an unnamed NPC that spoke first ("Hey there.") was talking to the player
            for when, said, game_name in self.__held_unnamed:
                if 0 <= timestamp - when <= RECORDING_WINDOW_SECONDS:
                    self.__append_event(self.__partner_line(game_name, said), when)
            self.__held_unnamed = []
            self.__last_player_t = timestamp
            # Someone was already talking, so this is the player answering.
            since = timestamp - self.__last_other_speaker_t
            if self.__last_other_speaker_t and 0 <= since <= RECORDING_WINDOW_SECONDS:
                self.__append_event(f'The player said: "{text}"', timestamp)
            else:
                # Nothing said before it. It may still be the player OPENING a
                # conversation, so it waits: an NPC answering shortly after
                # settles it. Left unanswered, it was a tape playing to itself.
                self.__pending_player.append((timestamp, text))
            return

        # Somebody answered, even if we cannot put a name to them - so
        # whatever the player just said was addressed to a person.
        self.__resolve_pending(answered_at=timestamp)
        # (review) not with the game's name (SubtitleHook v18+): that is the base record's - "Raider",
        # "Settler" - and let every generic bark through as "Raider said"
        speaker = name_for_ref_id(self.__db, self.__world_id, ref_id, self.__resolve_name)
        game_name = (rec.get("name") or "").strip()
        if not speaker:
            # A mod's NPCs (in no character list) were
            # dropped here while the player's side of the talk came through. In an exchange with the
            # player the line is kept, unnamed; a stranger's bark with no player line near is not.
            self.__last_other_speaker_t = timestamp
            in_exchange = bool(self.__pending_player) or (
                self.__last_player_t and 0 <= timestamp - self.__last_player_t <= RECORDING_WINDOW_SECONDS)
            if in_exchange:
                self.__append_event(self.__partner_line(game_name, text), timestamp)
            else:
                self.__held_unnamed = [h for h in self.__held_unnamed
                                       if 0 <= timestamp - h[0] <= RECORDING_WINDOW_SECONDS][-2:] + [(timestamp, text, game_name)]
            return
        # (review) someone named spoke: a held unnamed bark was not the player's partner
        self.__held_unnamed = []
        self.__last_other_speaker_t = timestamp
        self.__append_event(f'{speaker} said: "{text}"', timestamp)

    @staticmethod
    def __partner_line(game_name: str, text: str) -> str:
        """In an exchange with the player: by the game's name for them when it sent one (v18+)."""
        if game_name:
            return f'{game_name} said: "{text}"'
        return UNNAMED_PARTNER.format(text=text)

    def __append_event(self, line: str, when: float = 0.0):
        with self.__events_lock:
            self.__events.append((when or self.__latest_t, line))
            del self.__events[:-MAX_PENDING_EVENTS]

    @staticmethod
    def describe_recording(text: str) -> str:
        """A holotape, terminal or broadcast, said plainly.

        Spelled out because a character asked about "the holotape" afterwards
        needs to know one was playing - attributed to the player, it read as
        the player reciting a stranger's words.
        """
        return (f'A recording is playing aloud nearby: "{text}" '
                f'(nobody present spoke these words - it is a holotape, '
                f'terminal or broadcast)')

    def __resolve_pending(self, answered_at: float | None = None,
                          only_older_than: float | None = None):
        """Decide what the held player lines actually were.

        Answered within the window -> the player was talking to somebody.
        Otherwise -> nothing was listening, so it was a recording.

        `only_older_than` holds back lines too recent to have been answered
        yet, so a poll arriving milliseconds later does not settle them.

        Caller must hold __poll_lock: both fields this touches are written
        by the /subtitle thread under that lock.
        """
        if not self.__pending_player:
            return
        if only_older_than is not None:
            ripe = [(w, t) for w, t in self.__pending_player
                    if (only_older_than - w) >= RECORDING_WINDOW_SECONDS]
            if not ripe:
                return
            self.__pending_player = [(w, t) for w, t in self.__pending_player
                                     if (only_older_than - w) < RECORDING_WINDOW_SECONDS]
            held = ripe
        else:
            held, self.__pending_player = self.__pending_player, []
        for when, text in held:
            answered = (answered_at is not None
                        and 0 <= (answered_at - when) <= RECORDING_WINDOW_SECONDS)
            if not answered and len(text) >= RECORDING_MIN_CHARS:
                self.__append_event(self.describe_recording(text), when)
            else:
                self.__append_event(f'The player said: "{text}"', when)

    def take_events(self, now: float | None = None) -> list[str]:
        """Hands over what has been overheard, once.

        A held player line is only settled once the window has passed with
        nothing answering it. This is called on EVERY context poll - several
        times a second - so resolving unconditionally decided the question
        before anyone could possibly have replied, and any long player line
        was labelled a recording.
        """
        import time as _time
        # Under the poll lock: __pending_player is appended by the /subtitle
        # thread while this runs on the request thread, and the unlocked
        # read-modify-swap could drop a player line that landed mid-poll or
        # deliver a consumed one twice.
        with self.__poll_lock:
            self.__resolve_pending(answered_at=None,
                                   only_older_than=(now if now is not None else _time.time()))
            # the game PC's time now: the newest line's, carried on by the time since it came (`now` is the
            # window's test hook above, not this)
            game_now = self.__latest_t + (self.__clock() - self.__latest_at)
        with self.__events_lock:
            events, self.__events = self.__events, []
        if not self.__latest_t:
            return [line for _, line in events]          # no line carried a time: nothing to age them by
        fresh = [line for when, line in events if game_now - when <= OVERHEARD_MAX_AGE_SECONDS]
        if len(fresh) < len(events):
            logger.log(23, f"Overheard: {len(events) - len(fresh)} line(s) older than "
                           f"{OVERHEARD_MAX_AGE_SECONDS} s not handed over")
        return fresh

    def poll(self, now: float | None = None) -> int:
        """Reads newly captured dialogue and stores it.

        Returns the number of lines taken in.
        """
        if not self.__feed:
            return 0
        return self.ingest(self.__feed.poll())

    def ingest(self, records: list[dict]) -> int:
        """Takes in captured lines however they reached us.

        The game pushes these over HTTP as they are spoken. Tailing a file the
        game held open meant nothing could be read until it let go, so an entire
        session arrived at once after the fact and nothing could be reacted to
        while playing.

        Returns the number of lines taken in.
        """
        # Storing a backlog can take a while, and nothing serving the game may
        # wait on it.
        with self.__poll_lock:
            taken = 0
            suppressed = []
            menu = []
            for rec in records:
                text = rec.get("text", "")
                # Something read, not something said: it goes to the reading
                # log and nowhere near the dialogue writer (READ_TYPES).
                if self.__reading.record(rec):
                    taken += 1
                    continue
                if self.__echo.is_echo(text, rec.get("topic")):
                    suppressed.append(text)
                    continue
                if self.__trade_menu.is_menu_line(rec):
                    menu.append(text)
                    continue
                self.__writer.add(rec)
                self.__remember_event(rec)
                taken += 1

        # Reported explicitly: whether our own dialogue is being recognised on the
        # way back cannot otherwise be told apart from it being dropped for some
        # unrelated reason, and the difference decides whether this is safe to
        # let write.
        # Logged in full, one per line. Abbreviating these defeats the point:
        # they exist to be checked against what was actually generated.
        for line in suppressed:
            logger.log(23, f"Skipped (already recorded, generated by Mantella): {line}")
        for line in menu:
            logger.log(23, f"Skipped (the trade menu opening, not talk): {line}")
        return taken

    def close_idle(self, now: float):
        """Closes a conversation that nothing has been added to for long enough.

        A conversation is otherwise only closed when the next line arrives, so
        the last one of a session would sit open until shutdown.
        """
        with self.__poll_lock:
            self.__writer.close_if_idle(now)


class EchoFilter:
    """Suppresses Mantella's own dialogue coming back through the capture file.

    Generated lines are spoken by the game and therefore displayed as subtitles
    like any other, so they reappear in the capture. Storing those would record
    every generated line a second time as though the NPC had repeated itself.
    """

    def __init__(self, max_pending: int = 64):
        # Counted rather than a set: the same line can legitimately be generated
        # twice, and each occurrence echoes exactly once.
        self.__pending: OrderedDict[str, int] = OrderedDict()
        self.__max_pending = max_pending
        # Announced on the thread generating speech, recognised on the thread
        # reading captures — the two must not touch this at the same time.
        self.__lock = threading.Lock()
        # Dialogue topics discovered to carry generated speech.
        self.__generated_topics: set[str] = set()

    @staticmethod
    def _normalise(text: str) -> str:
        return " ".join(text.split()).strip().lower()

    def mark_spoken(self, text: str):
        """Records a line Mantella is about to have spoken in game."""
        if not text or not text.strip():
            return
        key = self._normalise(text)
        with self.__lock:
            self.__pending[key] = self.__pending.get(key, 0) + 1
            self.__pending.move_to_end(key)
            while len(self.__pending) > self.__max_pending:
                self.__pending.popitem(last=False)

    def is_echo(self, text: str, topic: str | None = None) -> bool:
        """Consumes the match. A generated line echoes once; leaving the entry in
        place would discard a genuine later utterance of the same words, and short
        lines recur constantly."""
        # Generated dialogue is delivered through Mantella's own dialogue topics.
        # Once one has been identified, the topic settles the question exactly,
        # with no dependence on how the game chunked or rendered the words.
        if topic and topic in self.__generated_topics:
            return True

        key = self._normalise(text)
        if not key:
            return False

        with self.__lock:
            remaining = self.__pending.get(key)
            if remaining:
                if remaining == 1:
                    del self.__pending[key]
                else:
                    self.__pending[key] = remaining - 1
                found = True
            else:
                found = False
        if found:
            self.__learn_topic(topic, key)
            return True

        # A reply is generated as one block but displayed as separate subtitles,
        # so what comes back is often a sentence of something we said. Only long
        # enough fragments count, or a few common words inside a generated line
        # would silence real dialogue.
        if len(key) < MIN_ECHO_FRAGMENT_CHARS:
            return False
        with self.__lock:
            # Copied before scanning: iterating it directly races a line being
            # announced, which fails outright rather than merely missing a match.
            candidates = list(self.__pending)
        for spoken in candidates:
            if key in spoken:
                self.__learn_topic(topic, key)
                return True
        return False

    def __learn_topic(self, topic: str | None, matched: str = ""):
        # A topic is condemned for the rest of the session, so the line that
        # identifies it has to be distinctive. "Hey." is said by Mantella and by
        # the base game alike, and matching it once marked the vanilla greeting
        # topic as ours — silencing every greeting on it from then on.
        if len(matched) < MIN_ECHO_FRAGMENT_CHARS:
            return
        if topic and topic not in self.__generated_topics:
            self.__generated_topics.add(topic)
            logger.log(23, f"Dialogue topic {topic} carries generated speech; "
                           f"lines on it will be skipped")


class SubtitleFeed:
    """Tails the plugin's JSON Lines output.

    Opens at the end of the file so a session never replays dialogue captured
    before Mantella started.
    """

    def __init__(self, path: str | Path):
        self.__path = Path(path)
        self.__offset = self.__current_size()
        # The game holds this file open for the whole session. If that ever stops
        # us opening it, every poll comes back empty and the capture looks like it
        # is simply finding nothing — which is indistinguishable from a quiet game
        # and hid a total outage for days. Say it once, and say when it clears.
        self.__unreadable = False

    def __current_size(self) -> int:
        try:
            return os.path.getsize(self.__path)
        except OSError:
            return 0

    def poll(self) -> list[dict]:
        """Returns records appended since the previous call."""
        # A file shorter than where we left off was replaced or wiped — the capture
        # file is routinely deleted between sessions. Start over rather than
        # seeking past the end and going permanently silent.
        if self.__current_size() < self.__offset:
            self.__offset = 0

        try:
            with open(self.__path, "rb") as f:
                f.seek(self.__offset)
                new_bytes = f.read()
        except OSError as e:
            if not self.__unreadable:
                self.__unreadable = True
                logger.warning(
                    f"Cannot read captured dialogue at {self.__path}: {e}. "
                    "Nothing will be captured until this clears.")
            return []

        if self.__unreadable:
            self.__unreadable = False
            logger.warning(f"Captured dialogue at {self.__path} is readable again.")

        # The plugin appends from the game thread, so a poll can land mid-line.
        # Consume only up to the last newline and leave any remainder for the
        # next call, otherwise a line is lost every time we catch it half-written.
        end = new_bytes.rfind(b"\n")
        if end == -1:
            return []
        self.__offset += end + 1
        new_text = new_bytes[: end + 1].decode("utf-8", errors="replace")

        records = []
        for line in new_text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        return records
