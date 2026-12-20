"""The live link (open mic, phase 1): the game as the MantellaGazeVR plugin sees it, four times a second, and what an
always-open mic would do with it.

The plugin posts its picture to /live every tick: who is near and how they stand to the player's view, who can hear
the player, who is looked at, the menus open, and who Mantella has in its conversation. Each one goes through the
open-mic rules (src/open_mic_rules.py, the same the dry-run tool replays logs with), and every decision is logged as
a "LIVE" line: what the player said and who it would go to, who joins, drops out, and when it would end. Nothing acts
on any of it yet - it is set beside what Mantella really did, in the same log.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Callable

from src import utils
from src.open_mic_rules import (Conversation, Event, Look, Npc, Replay, Rules, Snapshot, Timeline, Utterance, _alias_key,
                                keyword_goodbye)

logger = utils.get_logger()

# on the player's words going back to the game: the form id of the one they call into the conversation, as the
# game reads it (the game's scripts name the field themselves, as they do a light start's)
KEY_OPEN_MIC_JOIN = "mantella_open_mic_join"
# (scripts v196) everyone the line calls, for the game to bring in at one go; and, on the words sent back, that it
# brought in all it could (scripts before v196 take only the first, from KEY_OPEN_MIC_JOIN)
KEY_OPEN_MIC_JOINS = "mantella_open_mic_joins"
KEY_OPEN_MIC_JOINED_ALL = "mantella_open_mic_joined_all"

from src.open_mic_rules import RADIO_RELAY_NAME        # noqa: E402  (the stand-in actor of a radio call)
PILOT_NAME = "my pilot"                                 # what the game calls every pilot of the player's aircraft

KEEP = timedelta(minutes=5)             # the picture this far back is enough for every rule (the longest is 120 s)
CHECK_EVERY = timedelta(seconds=1)      # the rules' own clock, as in the dry run
ECHO_SECONDS = 20.0                     # a line spoken in the game this recently, heard again by the mic, is an echo
ECHO_MIN_WORDS = 3                      # shorter than this is too common to call ("Morning." - "Morning")
FRESH_SECONDS = 2.0                     # no picture for this long: the game is paused, at the menu, or gone
# A follower trails behind, out of sight: they hear the player this far off, seen or not (anyone else: as the plugin
# says, 10 m seen or 3 m unseen). The plugin lists everyone up to 15 m.
FOLLOWER_HEARS_METRES = 15.0


def _npc(raw: dict) -> Npc | None:
    try:
        distance, follower, dead = float(raw.get("distance", 0.0)), bool(raw.get("follower")), bool(raw.get("dead"))
        hears = bool(raw.get("hears")) or (follower and not dead and distance <= FOLLOWER_HEARS_METRES)
        return Npc(ref=str(raw["ref"]).upper(), name=str(raw.get("name") or raw["ref"]),
                   distance=distance, degrees=float(raw.get("degrees", 180.0)),
                   in_cone=bool(raw.get("in_cone")), hears=hears,
                   follower=follower, in_convo=bool(raw.get("in_convo")),
                   dead=dead, speaker=bool(raw.get("speaker", True)))
    except (KeyError, TypeError, ValueError):
        return None


def less_the_words(text: str, pool: list[str], share: float, least: int = ECHO_MIN_WORDS) -> str:
    """What was heard, less the words of `pool` (something else that sounded at the microphone, as _echo_words
    gives them): "" when it is all that, the rest when the speaker's own words ran on before or after it, the
    text as it came when none of it is. Speech-to-text does not hand words back clean: `share` of a run, in
    order, is enough, and fewer than `least` words are never judged."""
    tokens = (text or "").split()
    counts = [len(_echo_words(tok)) for tok in tokens]
    heard = _echo_words(text)
    if not pool or len(pool) < least or len(heard) < least:
        return text
    import difflib
    matched = [False] * len(heard)
    for block in difflib.SequenceMatcher(None, heard, pool, autojunk=False).get_matching_blocks():
        for i in range(block.a, block.a + block.size):
            matched[i] = True
    if sum(matched) >= least and sum(matched) / len(heard) >= share:
        return ""

    def run_from(flags) -> int:
        """How many words from this end are the other's: the longest run ending on one of its words."""
        best = same = 0
        for i, hit in enumerate(flags):
            same += hit
            if hit and same >= least and same / (i + 1) >= share:
                best = i + 1
        return best

    def cut(words_dropped: int, from_start: bool) -> str:
        kept, seen = [], 0
        for tok, n in (zip(tokens, counts) if from_start else zip(reversed(tokens), reversed(counts))):
            if seen >= words_dropped:
                kept.append(tok)
            seen += n
        return " ".join(kept if from_start else reversed(kept))

    leading = run_from(matched)
    if leading:
        return cut(leading, True)           # the other spoke, then the speaker
    trailing = run_from(list(reversed(matched)))
    if trailing:
        return cut(trailing, False)         # the speaker spoke, then the other
    return text


class LiveLink:
    ORDER_SECONDS = 10.0        # an order to start a conversation the plugin did not take this long is dropped
    ORDER_REASONS = ("named", "hailed", "looked at", "everyone")    # a new conversation needs a name or a look
    JOIN_REASONS = ("named", "hailed", "everyone")      # into a running one only when called: a look alone brings nobody
    JOIN_SECONDS = 5.0                          # the call is the line just said, or it is nothing
    SPOKEN_ALOUD_SECONDS = 30.0                 # what a tool here said it would say is never the tool's longer
    SPOKEN_ALOUD_AFTER = 2.0                    # ... and this long after it has ended (speech-to-text lags)
    SPOKEN_ALOUD_BEFORE = 4.0                   # with no length given: the voice is still being made this long
    ALIAS_RETRY_SECONDS = 5.0                   # nobody by that id yet: asked after again this often
    OVERHEARD_SECONDS = 600.0                   # the player's side of a call stays with those who heard it this long
    SPOKEN_ALOUD_SHARE = 0.75                   # this much of what was heard, in order: speech-to-text mangles it
    OPENING_SECONDS = 30.0      # a taken order's line is the first line of that one's conversation this long
    CUT_OFF_SECONDS = 60.0      # a start a menu cut off is ordered again when it closes, while the words are this new

    def __init__(self, rules: Rules = Rules(), now: Callable[[], datetime] = datetime.now):
        self._lock = threading.Lock()
        self._now = now
        self._rules = rules
        self._replay = Replay(Timeline(), rules, {})
        # the name Mantella gave a generic NPC ("Settler" -> "Deacon Nye"), by form id; set by the server
        self.alias_for: Callable[[str], str | None] | None = None
        self._aliased: dict[str, datetime | None] = {}          # ref -> when to ask again (None: name known)
        self._seen: set[str] = set()
        self._spoken: list[tuple[datetime, list[str]]] = []      # lines just spoken in the game, as words
        self._aloud: list[tuple[datetime, list[str]]] = []       # (until when, words) tools here say aloud
        # (said, the name of the one looked at) -> False when the words were not for them: asked before a start
        # by look alone (src/said_to_them.py). None: a look starts it, as before.
        self.addressed_check: Callable[[str, str], bool] | None = None
        # the player's cue that what they said went to nobody (the game's "no speech heard" cough)
        self.on_said_to_nobody: Callable[[], None] | None = None
        self.on_up: Callable[[], None] | None = None             # called once, at the first picture
        # (phase 3) speaking to someone starts the conversation: the plugin says it wants this (its ini), the idle
        # microphone says when what was heard is its own, and the order waits for the plugin's next picture
        self._starts = False
        # the game says with its load and incoming-call checks whether the player is out of the vault: before
        # that (the pre-war prologue, the vault) the open mic starts nothing. Not heard yet (a server restarted
        # mid-game): not held.
        self.prologue_over = True
        self.idle_holding = False
        self._order: tuple[dict, datetime] | None = None
        self._taken: tuple[dict, datetime] | None = None         # the order the plugin took: its line opens the talk
        # the order the plugin took, until a conversation is running: when the words were said, the menu that
        # opened before it started (None: none yet), and whether it was ordered again already
        self._starting: dict | None = None
        self._ordering_again: datetime | None = None    # the order waiting is one ordered again: when it was said
        # who the line just said calls into the conversation, in the order they are brought in: each with when it
        # was said and how long it holds
        self._joins: list[tuple[dict, datetime, float]] = []
        # the last lines said and who each was taken to be said to: (the line, their form id or None, when)
        self._said_to: list[tuple[str, str | None, str, datetime]] = []
        # (phase 3) walking away acts on Mantella's own conversation: who in it last heard the player (or spoke,
        # or was spoken to) and when; those already told to leave; the conversation already ended this way
        self._present: dict[str, datetime] = {}
        self._left: set[str] = set()
        self._followers: set[str] = set()
        self._walked_from: tuple[str, ...] | None = None
        self._last_line: datetime | None = None                  # the last thing anyone in it said
        # (phase 5) the player's side of a radio call, by who stood in earshot when it was hung up
        self._overheard: dict[str, tuple[str, datetime]] = {}
        self.on_left: Callable[[str], None] | None = None        # one of several is out of it (their form id)
        self.on_walked_away: Callable[[], None] | None = None    # nobody in it has heard the player: it ends
        # the game took these out of its conversation, which goes on (their form ids): told at once - the server
        # learns it otherwise only with a full rebuild, and their lines already made went on playing
        self.on_dropped_out: Callable[[list[str]], None] | None = None
        self._look: str | None = None
        self._menus: set[str] = set()
        self._convo: tuple[tuple[str, ...], bool] | None = None
        self._earshot: tuple[str, ...] | None = None
        self._checked: datetime | None = None
        self._forgot: datetime | None = None
        self.received = 0
        self.last_at: datetime | None = None

    def take(self, payload) -> bool:
        """One picture from the plugin. False when it is not one (nothing is kept from it)."""
        if not isinstance(payload, dict) or not isinstance(payload.get("npcs", []), list):
            return False
        npcs = {}
        for raw in payload.get("npcs") or []:
            npc = _npc(raw) if isinstance(raw, dict) else None
            if npc:
                npcs[npc.ref] = npc
        convo_raw = payload.get("convo") if isinstance(payload.get("convo"), dict) else {}
        ids = tuple(sorted(str(i).upper() for i in convo_raw.get("ids") or [] if i))
        player_in = bool(convo_raw.get("player_in"))
        look = str(payload["look"]).upper() if payload.get("look") else None
        self._starts = bool(payload.get("open_mic_start")) and self.prologue_over
        menus = {str(m) for m in payload.get("menus") or [] if m}
        with self._lock:
            t = self._now()
            self.received += 1
            paused = (t - self.last_at).total_seconds() if self.last_at is not None else 0.0
            if paused > FRESH_SECONDS:
                # no picture came for a while (the game was paused, or in a menu that stops it): that is not
                # time anyone spent out of earshot, nor a silence
                shift = timedelta(seconds=paused)
                self._present = {ref: at + shift for ref, at in self._present.items()}
                if self._last_line is not None:
                    self._last_line += shift
            self.last_at = t
            r = self._replay
            if self.received == 1 and self.on_up is not None:
                try:
                    self.on_up()
                except Exception as e:
                    logger.warning(f"LIVE: what the first picture starts could not be started: {e}")
            if self.received == 1:
                logger.info(f"LIVE: the game's picture arrives from the MantellaGazeVR plugin (v{payload.get('v', '?')})")
            r.add_snapshot(Snapshot(t, npcs))
            # those in Mantella's conversation who stand nowhere near (a radio call's relay) come with their names
            names = convo_raw.get("names") if isinstance(convo_raw.get("names"), dict) else {}
            for ref, name in names.items():
                ref = str(ref).upper()
                if name and ref not in r.t.names:
                    r.t.names[ref] = str(name)
                    r.names.setdefault(ref, str(name))
                    r.spoken_names.setdefault(ref, [str(name)])
            for raw in payload.get("npcs") or []:
                ref = str(raw.get("ref", "")).upper() if isinstance(raw, dict) else ""
                if ref in npcs and ref not in self._seen and raw.get("race"):
                    self._seen.add(ref)
                    logger.info(f"LIVE: first seen {npcs[ref].name} ({ref}), race {str(raw['race']).upper()}, "
                                f"{'counted as a speaker' if npcs[ref].speaker else 'not a speaker'}")
            for ref in npcs:
                self._alias(ref)
            for ref in ids:
                self._alias(ref)            # one in the conversation who stands nowhere near has a given name too
            if look != self._look:
                r.add_look(Look(t, look, r.names.get(look) if look else None))
                self._look = look
            for menu in sorted(menus - self._menus):
                r.add_menu(t, menu, True)
            for menu in sorted(self._menus - menus):
                r.add_menu(t, menu, False)
            self._menus = menus
            dropped_out: list[str] = []
            if (ids, player_in) != self._convo:
                was_in_one = bool(self._convo and self._convo[0] and self._convo[1])
                if was_in_one and ids and player_in:
                    dropped_out = sorted(set(self._convo[0]) - set(ids))
                if was_in_one and not (ids and player_in) and r.members:
                    # Mantella's conversation is over (the NPC ended it, or the game): nobody is "the one being
                    # spoken with" any more - left standing, the next words said to someone else started nothing
                    r.finish(t, "ended in the game")
                r.add_conversation(Conversation(t, ids, player_in))
                if self._convo is not None or ids:
                    logger.info(f"LIVE: Mantella's conversation: {self._convo_text(ids, player_in)}")
                self._convo = (ids, player_in)
            heard = r.earshot(t)
            near = tuple(sorted(heard))                 # who, not in what order: people shuffle about all the time
            if near != self._earshot:
                logger.info(f"LIVE: in earshot: {self._who(sorted(heard, key=lambda ref: heard[ref].distance))}")
                self._earshot = near
            self._order_again_after_a_menu(t, menus, ids, player_in, heard)
            if self._checked is None or t - self._checked >= CHECK_EVERY:
                r.check(t)
                self._checked = t
            self._log_events()
            if self._forgot is None or t - self._forgot >= timedelta(minutes=1):
                r.forget_before(t - KEEP)
                self._forgot = t
            gone, walked_away = self._leaving(t, npcs, ids, player_in)
        if dropped_out and self.on_dropped_out is not None:
            logger.info(f"LIVE: out of Mantella's conversation in the game: {self._who(dropped_out)}")
            try:
                self.on_dropped_out(dropped_out)
            except Exception as e:
                logger.warning(f"LIVE: the lines of those who dropped out could not be dropped: {e}")
        for ref in gone:
            if self.on_left is not None:
                try:
                    self.on_left(ref)
                except Exception as e:
                    logger.warning(f"LIVE: the one who left could not be taken out of the conversation: {e}")
        if walked_away and self.on_walked_away is not None:
            try:
                self.on_walked_away()
            except Exception as e:
                logger.warning(f"LIVE: the conversation walked away from could not be ended: {e}")
        try:
            # whether the game's scripts still run is judged by the picture arriving (src/script_watch.py)
            from src import script_watch
            script_watch.watch.picture(in_menu=bool(menus), in_conversation=bool(ids))
        except Exception as e:
            logger.debug(f"LIVE: the script watch could not be told of the picture: {e}")
        return True

    def _stays_whatever_the_distance(self, ref: str) -> bool:
        """The pilot is far off by design and on the radio; one following the player is catching up, or aboard."""
        name = (self._replay.t.names.get(ref) or self._replay.names.get(ref) or "").strip().lower()
        return name.startswith(PILOT_NAME) or ref in self._followers

    def _leaving(self, t: datetime, npcs: dict, ids: tuple, player_in: bool) -> tuple[list[str], bool]:
        """Who in Mantella's conversation has been out of earshot long enough to be out of it, and whether
        nobody in it has heard the player for so long that it is over. Under the lock."""
        for ref, npc in npcs.items():
            (self._followers.add if npc.follower else self._followers.discard)(ref)
        on_call = any((self._replay.t.names.get(ref) or "").strip().lower() == RADIO_RELAY_NAME for ref in ids)
        if not (self._starts and player_in and ids) or on_call:
            self._present, self._left, self._walked_from = {}, set(), None
            return [], False
        hears = {ref for ref in ids if ref in npcs and npcs[ref].hears and not npcs[ref].dead}
        self._present = {ref: (t if ref in hears else self._present.get(ref, t)) for ref in ids}
        self._left &= set(ids)
        stays = {ref for ref in ids if self._stays_whatever_the_distance(ref)}
        gone: list[str] = []
        if len(ids) >= 2 and hears:
            for ref in ids:
                away = (t - self._present[ref]).total_seconds()
                if ref not in stays and ref not in self._left and away > self._rules.drop_seconds:
                    self._left.add(ref)
                    gone.append(ref)
                    logger.info(f"LIVE open mic: {self._who(ref)} leaves the conversation (out of earshot "
                                f"{away:.0f} s while others still hear) - the game is told")
        walked_away = False
        limit = self._rules.end_seconds
        quiet = self._last_line is None or (t - self._last_line).total_seconds() > limit
        if (not stays and not hears and quiet and self._walked_from != ids
                and all((t - self._present[ref]).total_seconds() > limit for ref in ids)):
            self._walked_from = ids
            walked_away = True
            logger.info(f"LIVE open mic: nobody in the conversation has heard the player for {limit:g} s and "
                        f"nothing was said - it ends ({self._who(ids)})")
        return gone, walked_away

    def set_goodbyes(self, keywords) -> None:
        """The words that end a conversation: the settings page's, as for Mantella's own conversations."""
        with self._lock:
            self._replay.goodbye = keyword_goodbye(keywords)

    def when_up(self, callback: Callable[[], None]) -> None:
        """Calls this once the game's picture is arriving: now, if it already is (the plugin's first picture can
        come before whoever asks exists), else at the first one."""
        with self._lock:
            already = self.received > 0
            if not already:
                self.on_up = callback
        if already:
            callback()

    def fresh(self) -> bool:
        """The game's picture is arriving now."""
        with self._lock:
            return self.last_at is not None and (self._now() - self.last_at).total_seconds() <= FRESH_SECONDS

    def addressee_of(self, text: str) -> str | None:
        """Who the rules took this line, just said, to be said to (their form id) - None when nobody, or when no
        such line was heard in the last half minute."""
        found = self.addressed(text)
        return found[0] if found else None

    def addressed(self, text: str) -> tuple[str | None, str] | None:
        """Who the rules took this line, just said, to be said to, and why ("named", "looked at", ...) - None when
        no such line was heard in the last half minute."""
        said = (text or "").strip()
        with self._lock:
            # kept apart: the replay's events are cleared as they are logged
            for line, to, reason, when in reversed(self._said_to):
                if line == said:
                    return (to, reason) if (self._now() - when).total_seconds() <= 30.0 else None
        return None

    def name_of(self, ref: str) -> str | None:
        """The name the player knows them by, or None when the plugin has not shown them."""
        ref = str(ref or "").upper()
        with self._lock:
            names = self._replay.spoken_names.get(ref)
            return names[0] if names else None

    def names_in_earshot(self) -> list[str]:
        """The names, as the player knows them, of those who can hear the player now - the nearest first."""
        with self._lock:
            near = self._replay.earshot(self._now())
            return [name for ref in sorted(near, key=lambda r: near[r].distance)
                    for name in (self._replay.spoken_names.get(ref) or [near[ref].name]) if name]

    def heard_in_game(self, text: str) -> None:
        """A line spoken in the game just now (an NPC's, Mantella's own): the mic hearing it back is an echo."""
        words = _echo_words(text)
        if len(words) < ECHO_MIN_WORDS:
            return
        with self._lock:
            t = self._now()
            self._spoken = [(at, w) for at, w in self._spoken if (t - at).total_seconds() <= ECHO_SECONDS][-40:]
            self._spoken.append((t, words))

    def spoken_aloud(self, text: str, seconds: float | None = None) -> None:
        """A tool on this PC is about to say this through the speakers (a spoken test guide did, and the open
        microphone took it for the player: it ended one conversation and started another). seconds: how long
        the clip is, when the tool knows. The words are the tool's only while it speaks them and a moment after:
        told "say see you later to end it", the player says "see you later" - and that is theirs."""
        words = _echo_words(text)
        if not words:
            return
        try:
            length = float(seconds) if seconds is not None else None
        except (TypeError, ValueError):
            length = None
        if length is None or length <= 0:
            length = self.SPOKEN_ALOUD_BEFORE + 0.45 * len(words)       # being made, then spoken at an easy pace
        length = min(length + self.SPOKEN_ALOUD_AFTER, self.SPOKEN_ALOUD_SECONDS)
        with self._lock:
            t = self._now()
            self._aloud = [(until, w) for until, w in self._aloud if until >= t][-40:]
            self._aloud.append((t + timedelta(seconds=length), words))

    def _aloud_now(self) -> list[str]:
        t = self._now()
        return [w for until, words in self._aloud if until >= t for w in words]

    def _echoes(self, heard: list[str], pool: list[str]) -> bool:
        if len(heard) < ECHO_MIN_WORDS or not pool:
            return False
        import difflib
        blocks = difflib.SequenceMatcher(None, heard, pool, autojunk=False).get_matching_blocks()
        same = sum(b.size for b in blocks)
        return same >= ECHO_MIN_WORDS and same / len(heard) >= self.SPOKEN_ALOUD_SHARE

    def without_spoken_aloud(self, text: str) -> str:
        """What was heard, less what a tool on this PC said aloud: "" when it is all that, the rest when the
        player's own words ran on before or after it, the text as it came when none of it is."""
        with self._lock:
            pool = self._aloud_now()
        return less_the_words(text, pool, self.SPOKEN_ALOUD_SHARE)

    def is_spoken_aloud(self, text: str) -> bool:
        """Whether what the microphone heard is what a tool on this PC said it would say."""
        return bool((text or "").strip()) and self.without_spoken_aloud(text) == ""

    def _is_echo(self, text: str, at: datetime) -> bool:
        said = _echo_words(text)
        if len(said) < ECHO_MIN_WORDS:
            return False
        n = len(said)
        for when, words in self._spoken:
            if not -2.0 <= (at - when).total_seconds() <= ECHO_SECONDS:
                continue
            if any(words[i:i + n] == said for i in range(len(words) - n + 1)):
                return True
        return False

    def set_prologue_over(self, over: bool) -> None:
        """Whether the player is out of the vault, as the game said it."""
        over = bool(over)
        with self._lock:
            changed = over != self.prologue_over
            self.prologue_over = over
            if not over:
                self._starts = False
                self._order = None
        if changed:
            logger.info("LIVE open mic: on - the player is out of the vault" if over else
                        "LIVE open mic: held until the player is out of the vault")

    def take_order(self) -> dict | None:
        """The order waiting for the plugin - {"ref": who to talk to, "said": what the player said} - once."""
        with self._lock:
            order, self._order = self._order, None
            if order is None or (self._now() - order[1]).total_seconds() > self.ORDER_SECONDS:
                return None
            self._taken = (order[0], self._now())
            again, self._ordering_again = self._ordering_again, None
            said_at = again if again is not None else order[1]
            self._starting = {"order": order[0], "said_at": said_at, "menu": None, "again": again is not None}
            ordered = self._replay.t.snapshots[-1].npcs.get(str(order[0]["ref"])) if self._replay.t.snapshots else None
            follower = bool(ordered and ordered.follower)
        try:
            # handed to the game: should nothing come of it, the scripts may have stopped (src/script_watch.py)
            from src import script_watch
            script_watch.watch.order(str(order[0]["ref"]), follower=follower)
        except Exception as e:
            logger.debug(f"LIVE: the script watch could not be told of the order: {e}")
        return order[0]

    def opening_line_for(self, ref_ids) -> str | None:
        """What the player said that started the conversation now beginning with these actors (Mantella's ref
        ids) - their first line, once; None when it was not started by an order for one of them."""
        from src.open_mic_rules import _alias_key
        with self._lock:
            taken, self._taken = self._taken, None
            if taken is None or (self._now() - taken[1]).total_seconds() > self.OPENING_SECONDS:
                return None
            full = str(taken[0]["ref"]).upper().rjust(8, "0")
            want = _alias_key(full).lstrip("0")
            for ref in ref_ids or ():
                # as the game sends it: the form id as a number, negative for a temporary actor (FF......)
                try:
                    have = utils.convert_to_skyrim_hex_format(str(ref))
                except (TypeError, ValueError):
                    have = str(ref).upper().rjust(8, "0")
                if have == full or _alias_key(have).lstrip("0") == want:
                    return taken[0]["said"]
            self._taken = taken             # not this conversation: kept for the one it was meant for
            return None

    def _join_for(self, text: str) -> dict | None:
        now = self._now()
        self._joins = [j for j in self._joins if (now - j[1]).total_seconds() <= j[2]]
        return next((j[0] for j in self._joins if j[0]["said"] == (text or "").strip()), None)

    def join_wanted(self, text: str) -> bool:
        """Whether this line, just said in the running conversation, calls in someone who is not in it."""
        with self._lock:
            return self._join_for(text) is not None

    def take_join(self, text: str) -> dict | None:
        """Who this line calls into the conversation - {"ref": their form id, "said": the line, "also": called
        along with the one it was said to} - once each: a line that calls two is asked after twice."""
        with self._lock:
            join = self._join_for(text)
            if join is not None:
                # the others called by the same words are asked for when the game has added this one and sent
                # the words back: their wait starts now, not when the line was said
                now = self._now()
                self._joins = [(j[0], now, max(j[2], self.JOIN_SECONDS)) if j[0]["said"] == join["said"] else j
                               for j in self._joins if j[0] is not join]
            return join

    def replied(self, ref_id, seconds: float = 0.0) -> None:
        """One of Mantella's characters (its ref id for them) says a line now, this long: the one being spoken
        with stays so from the end of their own line, not only from the player's."""
        want = str(ref_id or "").upper().lstrip("0")
        with self._lock:
            until = self._now() + timedelta(seconds=max(float(seconds or 0.0), 0.0))
            partner = self._replay.last_addressee
            if partner and want and _alias_key(partner).lstrip("0") == want:
                self._replay.replied(partner, until)
            # one who is speaking is in it, however far off they stand (see _leaving)
            self._last_line = max(self._last_line or until, until)
            for ref in self._present:
                if want and _alias_key(ref).lstrip("0") == want:
                    self._present[ref] = max(self._present[ref], until)

    def said(self, text: str, start: datetime | None = None, end: datetime | None = None,
             idle: bool | None = None) -> None:
        """What the player said (from Mantella's speech-to-text): who an open mic would send it to, logged.
        idle: heard by the idle microphone, between conversations (None: as the idle microphone says)."""
        idle = self.idle_holding if idle is None else idle
        ask_after: tuple[str, str] | None = None        # a start by look alone: who, and the name they go by
        look_join: tuple[str, str, list[str]] | None = None     # a bystander looked at in a running conversation
        for_nobody = False
        with self._lock:
            if not self.received or not (text or "").strip():
                return
            end = end or self._now()
            start = start if start and start <= end else end
            self._last_line = max(self._last_line or end, end)
            if self._is_echo(text, end):
                logger.info(f"LIVE open mic: \"{text.strip()}\" -> not sent (an echo of a line just spoken in the game)")
                return
            if self._echoes(_echo_words(text), self._aloud_now()):
                logger.info(f"LIVE open mic: \"{text.strip()}\" -> not sent (spoken aloud by a tool on this PC)")
                return
            self._replay.said(Utterance(start, end, text.strip()))
            heard = next((e for e in reversed(self._replay.events) if e.kind == "said"), None)
            if heard is not None:
                self._said_to = (self._said_to + [(text.strip(), heard.addressee, heard.reason, end)])[-12:]
            nothing_running = not (self._convo and self._convo[0])
            if (idle and self._starts and nothing_running and heard is not None and heard.addressee
                    and heard.reason in self.ORDER_REASONS
                    and not self._replay.goodbye(text, self._replay.names_near(heard.in_earshot))):
                if heard.reason == "looked at" and self.addressed_check is not None:
                    # only a look says it is for them: asked after below, outside the lock (a model answers)
                    names = self._replay.spoken_names.get(heard.addressee) or [self._who(heard.addressee)]
                    ask_after = (heard.addressee, names[0])
                else:
                    self._give_order(heard.addressee, text, heard.reason)
                    # the others called with them ("Hey Piper and Nick") are brought in by the same words once
                    # the conversation has started: the game's first request is answered with them
                    self._joins = [({"ref": ref, "said": text.strip(), "also": True}, self._now(), self.OPENING_SECONDS)
                                   for ref in heard.also]
                    for ref in heard.also:
                        logger.info(f"LIVE open mic: {self._who(ref)} is called with them and is brought in by "
                                    f"the same words once it has started")
            elif (idle and self._starts and nothing_running and heard is not None and not heard.addressee
                    and heard.in_earshot and heard.reason == "nobody named or looked at"):
                for_nobody = True           # people stand near, and the words were for none of them
            in_it, player_in = self._convo or ((), False)
            if heard is not None and heard.addressee in self._present:
                self._present[heard.addressee] = max(self._present[heard.addressee], end)    # spoken to: in it
            if (not idle and self._starts and in_it and player_in and heard is not None and heard.addressee
                    and heard.reason in self.JOIN_REASONS
                    and not self._replay.goodbye(text, self._replay.names_near(heard.in_earshot, in_it))):
                # the one it was said to first, then the others called with them: one round trip each
                called = [(heard.addressee, False)] + [(ref, True) for ref in heard.also]
                wanted = [({"ref": ref, "said": text.strip(), **({"also": True} if also else {})},
                           self._now(), self.JOIN_SECONDS) for ref, also in called if ref not in in_it]
                # a wait in progress for another line's words is left alone: its second one is still owed -
                # but nobody is owed twice ("Bob, Nick, come here", then "Nick, hurry up")
                again = {j[0]["ref"] for j in wanted}
                self._joins = [j for j in self._joins
                               if j[0]["said"] != text.strip() and j[0]["ref"] not in again] + wanted
                for join, _, _ in wanted:
                    logger.info(f"LIVE open mic: bringing {self._who(join['ref'])} into the conversation "
                                f"({heard.reason}) - the game is told with the player's words")
            elif (not idle and self._starts and in_it and player_in and heard is not None and heard.addressee
                    and heard.addressee not in in_it and heard.reason == "looked at"
                    and self.addressed_check is not None
                    and not self._replay.goodbye(text, self._replay.names_near(heard.in_earshot, in_it))):
                # Only a look says it is for them, and a look alone brings nobody into a running conversation
                # (the head is turned to someone else as often as not): asked after below, outside the lock.
                names = self._replay.spoken_names.get(heard.addressee) or [self._who(heard.addressee)]
                with_names = [(self._replay.spoken_names.get(r) or [self._who(r)])[0] for r in in_it]
                look_join = (heard.addressee, names[0], with_names)
            self._log_events()
        if look_join is not None:
            ref, name, with_names = look_join
            meant = False
            try:
                try:
                    meant = self.addressed_check(text.strip(), name, with_names) is True
                except TypeError:
                    meant = False           # a check that takes no conversation cannot be asked this
            except Exception as e:
                logger.debug(f"LIVE: whether it was meant for {name} could not be asked ({e}); nobody is brought in")
            with self._lock:
                if meant:
                    self._joins = ([j for j in self._joins if j[0]["said"] != text.strip() and j[0]["ref"] != ref]
                                   + [({"ref": ref, "said": text.strip()}, self._now(), self.JOIN_SECONDS)])
                    logger.info(f"LIVE open mic: bringing {self._who(ref)} into the conversation (looked at, and "
                                f"the words taken as said to them) - the game is told with the player's words")
                else:
                    logger.info(f"LIVE open mic: \"{text.strip()}\" was not taken as said to {self._who(ref)}, "
                                f"who was looked at (asked of the model): nobody is brought in")
        if ask_after is not None:
            ref, name = ask_after
            meant = True
            try:
                meant = self.addressed_check(text.strip(), name) is not False
            except Exception as e:
                logger.debug(f"LIVE: whether it was meant for {name} could not be asked ({e}); taken as meant")
            with self._lock:
                if meant:
                    self._give_order(ref, text, "looked at")
                else:
                    logger.info(f"LIVE open mic: \"{text.strip()}\" was not meant for {self._who(ref)} (asked of "
                                f"the model): nothing is started")
                    for_nobody = True
        if for_nobody and self.on_said_to_nobody is not None:
            try:
                self.on_said_to_nobody()
            except Exception as e:
                logger.debug(f"LIVE: the cue for words said to nobody could not be played: {e}")

    def _order_again_after_a_menu(self, t: datetime, menus: set[str], ids, player_in: bool, heard) -> None:
        """A start the plugin took that a menu cut off: spoken to while opening their inventory to hand something
        over, the game was busy with its own trade greeting and started nothing. Ordered again, once, when the menu
        closes - if they still hear the player, nothing else has started and the words are under a minute old."""
        s = self._starting
        if s is None:
            return
        if ids and player_in:
            self._starting = None               # a conversation is running: this start came, or another did
            return
        if (t - s["said_at"]).total_seconds() > self.CUT_OFF_SECONDS:
            self._starting = None
            return
        if menus:
            s["menu"] = s["menu"] or sorted(menus)[0]
            return
        if s["menu"] is None or s["again"]:
            return                              # no menu: it may still start; ordered again already: not twice
        self._starting = None
        ref = s["order"]["ref"]
        if not self._starts or ref not in heard or self._order is not None:
            return
        self._order = (s["order"], t)
        self._ordering_again = s["said_at"]
        logger.info(f"LIVE open mic: the start with {self._who(ref)} did not come - the {s['menu']} opened as it "
                    f"was ordered; ordered again now it has closed")

    def _give_order(self, ref: str, text: str, reason: str) -> None:
        self._ordering_again = None
        self._order = ({"ref": ref, "said": text.strip()}, self._now())
        logger.info(f"LIVE open mic: starting a conversation with {self._who(ref)} ({reason}) - the order goes "
                    f"with the plugin's next picture")

    def _alias(self, ref: str) -> None:
        if self.alias_for is None:
            return
        if ref in self._aliased:
            again = self._aliased[ref]
            if again is None or self._now() < again:
                return
        try:
            alias = self.alias_for(ref)
        except Exception:
            alias = None
        r = self._replay
        if not alias:
            # nobody by that id yet: a settler is named when first spoken with, after the plugin first saw them
            self._aliased[ref] = self._now() + timedelta(seconds=self.ALIAS_RETRY_SECONDS)
            return
        self._aliased[ref] = None
        if alias != r.names.get(ref):
            r.spoken_names[ref] = [alias]
            r.names[ref] = f"{r.names.get(ref, ref)} \"{alias}\""

    # --- the log -----------------------------------------------------------------------------------------------------

    def _who(self, refs) -> str:
        refs = [refs] if isinstance(refs, str) else list(refs or ())
        return ", ".join(self._replay.names.get(r, r) for r in refs) or "nobody"

    def _convo_text(self, ids, player_in: bool) -> str:
        if not ids:
            return "none"
        return self._who(ids) + (" + player" if player_in else " (player not in it)")

    def _log_events(self) -> None:
        events = self._replay.events
        for e in events:
            logger.info(self.describe(e))
            if e.kind == "call end" and e.text and e.who:
                heard_at = self._now()
                for ref in ([e.who] if isinstance(e.who, str) else e.who):
                    self._overheard[ref] = (e.text, heard_at)
        events.clear()

    def overheard_for(self, ref_ids) -> list[tuple[object, str]]:
        """What each of these (Mantella's ref ids, as the game sends them) overheard of the player's side of a
        radio call a little while ago: (their ref id as given, the player's lines). Each is told once."""
        out: list[tuple[object, str]] = []
        with self._lock:
            t = self._now()
            self._overheard = {ref: (text, at) for ref, (text, at) in self._overheard.items()
                               if (t - at).total_seconds() <= self.OVERHEARD_SECONDS}
            for given in ref_ids or ():
                try:
                    have = utils.convert_to_skyrim_hex_format(str(given))
                except (TypeError, ValueError):
                    have = str(given).upper().rjust(8, "0")
                want = _alias_key(have).lstrip("0")
                for ref in list(self._overheard):
                    if ref == have or _alias_key(ref).lstrip("0") == want:
                        out.append((given, self._overheard.pop(ref)[0]))
                        break
        return out

    def describe(self, e: Event) -> str:
        if e.kind == "said":
            if e.addressee:
                joins = " - joins their radiant conversation" if e.joins_radiant else ""
                to = f"to {self._who(e.addressee)} ({e.reason}){joins}; in it: {self._who(e.would_have)}"
            else:
                to = f"not sent ({e.reason})"
            return (f"LIVE open mic: \"{e.text}\" -> {to} | in earshot: {self._who(e.in_earshot)} | Mantella has: "
                    f"{self._convo_text(e.mantella_had, e.mantella_player_in)}")
        if e.kind == "join":
            return f"LIVE open mic: {self._who(e.who)} joins ({e.reason})"
        if e.kind == "drop":
            return f"LIVE open mic: {self._who(e.who)} drops out (out of earshot {self._rules.drop_seconds:g} s)"
        if e.kind == "call end":
            return f"LIVE open mic: call ended - {self._who(e.who) if e.who else 'nobody near'} heard your side ({e.reason})"
        if e.kind == "end":
            return f"LIVE open mic: END ({e.reason}): {self._who(e.who)}"
        return f"LIVE open mic: {e.kind}"


live_link = LiveLink()


def overheard_event(name: str, player: str, lines: str) -> str:
    """What someone is told who stood near while the player spoke on the radio."""
    return (f"A little while ago {name} stood within earshot while {player} spoke to someone over the radio, and "
            f"overheard {player}'s side of it - only that: not who was on the other end, nor a word of what they "
            f"answered. What {player} said: \"{lines}\". {name} may bring it up as something overheard if it is "
            f"their business or worries them, and otherwise lets it be.")


def _echo_words(text: str) -> list[str]:
    import re
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def registry_alias(registry, ref: str) -> str | None:
    """The name Mantella gave the generic NPC with this form id (src/generic_npc_registry.py), or None."""
    if registry is None:
        return None
    from src.open_mic_rules import _alias_key
    key = _alias_key(str(ref).upper())
    for k in dict.fromkeys((key, key.lstrip("0"), key.lower(), key.lstrip("0").lower())):
        ident = registry.lookup(k) if k else None
        name = getattr(ident, "assigned_name", None) if ident else None
        if name:
            return str(name)
    return None
