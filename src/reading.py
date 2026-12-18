"""What the player reads, and reading it aloud.

SubtitleHook v15 captures the text of a note, book or magazine when its
menu opens, and of a terminal entry (text holotapes included) when the
terminal shows it. It arrives as records of type "book" / "terminal" with
the form id as "speaker", the title (books) in "title", and long text
split over consecutive records.

Two things are done with it:

* An in-game event tells whoever is in the conversation that the player
  read it, with a short excerpt - framed as something the player looked
  at, never as something someone said, so nobody answers a note.
* "Read this out" hands the NPC the full text to read aloud in their own
  voice, a page at a time; "go on" fetches the next page.
"""
import re
import threading
import time
from dataclasses import dataclass

from src import spoken_phrases

READ_TYPES = ("book", "terminal")
EXCERPT_CHARS = 600
PAGE_CHARS = 1100
JOIN_WINDOW_SECONDS = 5.0
MAX_ENTRIES = 12

_READ_ALOUD = (
    "read this out", "read it out", "read that out", "read this to me", "read it to me",
    "read that to me", "read this aloud", "read it aloud", "read that aloud",
    "read me this", "read me that", "read it for me", "read this for me",
    "what does it say", "what does this say", "what does that say", "read the note",
    "read the terminal", "read the book", "read the letter", "read this",
)
_NEXT_PAGE = (
    "go on", "keep reading", "carry on", "continue", "next page", "keep going",
    "and then", "what's next", "whats next", "read on", "more",
)
_STOP_READING = ("stop reading", "that's enough", "thats enough", "enough", "stop there", "skip it")


# the hacking minigame's status lines arrive as terminal text: "Entry denied. Likeness=1
# Entry denied. Likeness=0 Init Lockout". Recognised here, NOT dropped: the caller decides
# what to do with them (a reaction to the hack, perhaps) - see is_hacking_output()
_HACKING_TOKENS = re.compile(
    r"(entry denied\.?|likeness\s*=\s*\d+|error\.?|init lockout\.?|lockout in progress\.?|terminal locked\.?|"
    r"password accepted\.?|exact match!?|dud removed\.?|tries reset\.?|please wait\.?|"
    r"welcome to robco industries \(tm\) termlink|robco industries \(tm\) termlink protocol|"
    r"enter password now|\d+ attempt\(?s?\)? left|set terminal/inquire|set file/v|\W)",
    re.I)


# SubtitleHook v16 also delivers the hacking BOARD - "0x4330 #,*|.+'[^-,; 0x43F0 ..." with the
# candidate words buried in the symbols - and it went to the companions as a terminal entry ("Try 1234").
_HACK_BOARD_ADDRESS = re.compile(r"\b0x[0-9A-F]{4}\b", re.I)


def is_hacking_output(text: str) -> bool:
    """True for the hacking screen: its status lines, or the board of addresses and symbols."""
    if not text.strip():
        return False
    if len(_HACK_BOARD_ADDRESS.findall(text)) >= 2:
        return True
    return not _HACKING_TOKENS.sub("", text).strip()


# the player either failed to hack the terminal or hacked into it: the hack is
# one event at its end, nothing while it runs; the status lines never count as something read
_HACK_FAIL = re.compile(r"init lockout|terminal locked|lockout in progress", re.I)
_HACK_WIN = re.compile(r"exact match|password accepted", re.I)
HACK_FAIL_EVENT = ("The player just failed to hack a terminal and it locked them out. Nobody spoke; "
                   "you may remark on it, once.")
HACK_WIN_EVENT = "The player just hacked into a terminal. Nobody spoke; you may remark on it, once."
HACK_EVENT_GAP_SECONDS = 10.0


def hack_result(text: str) -> str | None:
    if _HACK_FAIL.search(text):
        return HACK_FAIL_EVENT
    if _HACK_WIN.search(text):
        return HACK_WIN_EVENT
    return None


def clean_text(text: str) -> str:
    """The game's markup out of a note: <p align="center">, <font face='$HandwrittenFont'>, [pagebreak]
    went to the model as written (10-07, 10-08)."""
    text = re.sub(r"\[pagebreak\]", "\n", text, flags=re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p\s*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^<>]{1,200}>", "", text)
    return re.sub(r"[ \t]+", " ", text)


@dataclass
class Reading:
    kind: str
    title: str
    text: str
    form_id: str
    when: float
    parts: int = 1


@dataclass
class ReadAloud:
    entry: Reading
    pages: list[str]
    cursor: int = 0


def _short_match(text: str, phrases: tuple[str, ...], max_words: int = 8, anywhere: bool = True) -> bool:
    # whoever is addressed first ("Name, read that out") is not part of the request - but the first word
    # can be the request itself ("Continue, please"), so the line is tried as said too
    unaddressed = re.sub(r"^\s*(?:hey\s+)?[A-Z][\w'.-]*(?:\s+[A-Z][\w'.-]*){0,2}\s*,\s*", "", text or "")
    return any(_matches(t, phrases, max_words, anywhere) for t in {unaddressed, text or ""})


def _matches(text: str, phrases: tuple[str, ...], max_words: int, anywhere: bool) -> bool:
    words = re.sub(r"[^a-z' ]+", " ", text.lower()).split()
    if not words or len(words) > max_words:
        return False
    joined = " ".join(w for w in words if w not in ("please", "ok", "okay", "hey", "then"))
    for p in phrases:
        if joined == p or joined.startswith(p + " "):
            return True
        if anywhere and (joined.endswith(" " + p) or (" " + p + " ") in (" " + joined + " ")):
            return True
    return False


def wants_read_aloud(text: str) -> bool:
    # A request, not a mention: "read this out" opens the line, and stays
    # short. "I read this note last week and it was boring" is neither.
    return _short_match(text, spoken_phrases.with_added("read_aloud", _READ_ALOUD), max_words=7, anywhere=False)


def wants_next_page(text: str) -> bool:
    return _short_match(text, spoken_phrases.with_added("read_next", _NEXT_PAGE), max_words=5)


def wants_stop_reading(text: str) -> bool:
    return _short_match(text, spoken_phrases.with_added("read_stop", _STOP_READING), max_words=5)


def _paginate(text: str, size: int = PAGE_CHARS) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    pages: list[str] = []
    while text:
        if len(text) <= size:
            pages.append(text)
            break
        cut = -1
        for pat in ("\n\n", "\n", ". ", "! ", "? ", "; ", ", ", " "):
            i = text.rfind(pat, size // 2, size)
            if i > 0:
                cut = i + len(pat)
                break
        if cut <= 0:
            cut = size
        pages.append(text[:cut].strip())
        text = text[cut:].strip()
    return pages or [""]


def _label(entry: Reading) -> str:
    if entry.kind == "terminal":
        return "a terminal entry"
    return f'a note titled "{entry.title}"' if entry.title else "a note"


def read_event(entry: Reading) -> str:
    excerpt = re.sub(r"\s+", " ", entry.text).strip()
    cut = len(excerpt) > EXCERPT_CHARS
    if cut:
        excerpt = excerpt[:EXCERPT_CHARS].rsplit(" ", 1)[0] + " ..."
    return (f"The player just read {_label(entry)}. You saw it too. It reads: \"{excerpt}\""
            + (" (that is only the start of it)" if cut else "")
            + ". Nobody spoke; do not answer it, but you may remark on it.")


class ReadingLog:
    """Everything the player has read this session, newest last."""

    def __init__(self, now=time.time):
        self.__now = now
        self.__lock = threading.Lock()
        self.__entries: list[Reading] = []
        self.__unannounced: list[Reading] = []
        self.__aloud: ReadAloud | None = None
        self.__hack_events: list[str] = []
        self.__last_hack: tuple[str, float] = ("", -1e9)

    def record(self, rec: dict) -> bool:
        """Takes a captured record. Consecutive parts of one text are joined."""
        kind = str(rec.get("type", "")).lower()
        if kind not in READ_TYPES:
            return False
        text = clean_text(str(rec.get("text", "") or ""))
        if not text.strip():
            return False
        if is_hacking_output(text):
            event = hack_result(text)
            when = float(rec.get("t") or self.__now())
            with self.__lock:
                if event and (event != self.__last_hack[0] or when - self.__last_hack[1] > HACK_EVENT_GAP_SECONDS):
                    self.__hack_events.append(event)
                    self.__last_hack = (event, when)
            return True
        title = str(rec.get("title", "") or "").strip()
        form_id = str(rec.get("speaker", "") or "")
        when = float(rec.get("t") or self.__now())
        with self.__lock:
            last = self.__entries[-1] if self.__entries else None
            continuation = (last is not None and last.kind == kind and not title
                            and (form_id == last.form_id or kind == "terminal")
                            and 0 <= when - last.when <= JOIN_WINDOW_SECONDS)
            if continuation:
                last.text = last.text.rstrip() + "\n" + text.lstrip()
                last.when = when
                last.parts += 1
                return True
            entry = Reading(kind, title, text, form_id, when)
            self.__entries.append(entry)
            del self.__entries[:-MAX_ENTRIES]
            self.__unannounced.append(entry)
            return True

    def take_events(self) -> list[str]:
        """The 'player just read X' lines not yet delivered, once each.

        A text still being joined (its parts arriving) waits for the window
        to close, so the excerpt is of the whole thing.
        """
        now = self.__now()
        with self.__lock:
            ready = [e for e in self.__unannounced if now - e.when >= JOIN_WINDOW_SECONDS
                     or e.kind == "book"]
            self.__unannounced = [e for e in self.__unannounced if e not in ready]
            hacks, self.__hack_events = self.__hack_events, []
        return hacks + [read_event(e) for e in ready]

    def last(self) -> Reading | None:
        with self.__lock:
            return self.__entries[-1] if self.__entries else None

    # --- reading aloud --------------------------------------------------------

    def start_reading_aloud(self) -> str | None:
        """The event that asks the NPC to read the last text aloud, page one."""
        entry = self.last()
        if not entry:
            return None
        with self.__lock:
            self.__aloud = ReadAloud(entry, _paginate(entry.text))
        return self.__page_event(first=True)

    def next_page(self) -> str | None:
        with self.__lock:
            if not self.__aloud:
                return None
            self.__aloud.cursor += 1
            if self.__aloud.cursor >= len(self.__aloud.pages):
                self.__aloud = None
                return "That was the end of it - there is nothing more to read."
        return self.__page_event(first=False)

    def stop_reading_aloud(self) -> bool:
        with self.__lock:
            was = self.__aloud is not None
            self.__aloud = None
        return was

    @property
    def reading_aloud(self) -> bool:
        with self.__lock:
            return self.__aloud is not None

    def __page_event(self, first: bool) -> str:
        with self.__lock:
            a = self.__aloud
            page = a.pages[a.cursor]
            n, total = a.cursor + 1, len(a.pages)
            label = _label(a.entry)
        more = n < total
        head = (f"The player asks you to read {label} aloud." if first
                else f"The player asks you to keep reading {label}.")
        return (f"{head} Read this passage out loud, word for word, in your own voice - "
                f"no summary, no commentary beyond a word or two: \"{page}\""
                + (f" (page {n} of {total}; stop there and wait, the player will say 'go on' for the rest)"
                   if more else " (that is the last of it)") + ".")
