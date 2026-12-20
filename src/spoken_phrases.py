"""The player's own wordings for the spoken commands - what to say to the pilot, to have a note read out.

Each command has its list of phrases in the code (src/flight_command.py, src/reading.py). Speech recognition
mishears, and people phrase things their own way: a player adds wordings of their own on the Vertibird Pilot
page, and they are stored with the settings. The lists in the code stay as they are; a player's wordings are
tried with them.
"""
import json
import re
import threading

import src.utils as utils

logger = utils.get_logger()

DOCUMENT = "spoken_phrases"
MAX_WORDS = 8
# every list a player can add to: its key and what the command does
LISTS = {
    "flight_go": "Fly to a place (followed by its name)",
    "flight_there": "Fly to the place just talked about",
    "flight_ready": "Yes, go",
    "flight_cancel": "No, cancel",
    "flight_pick": "Let a companion pick the place",
    "read_aloud": "Read this out",
    "read_next": "Read on",
    "read_stop": "Stop reading",
}
ORDER_PREFIX = "order:"             # one list per order to the pilot: "order:<its key>"

_lock = threading.Lock()
_folder: str | None = None
_added: dict[str, tuple[str, ...]] | None = None


def use_folder(save_folder) -> None:
    """Where the player's wordings are stored. Without this call (a test, a tool) there are none."""
    global _folder, _added
    with _lock:
        _folder = str(save_folder) if save_folder else None
        _added = None


def normal(phrase: str) -> str:
    """As the commands compare what was said: lower case, letters and apostrophes, single spaces."""
    return " ".join(re.sub(r"[^a-z' ]+", " ", (phrase or "").lower().replace("’", "'")).split())


def _load() -> dict[str, tuple[str, ...]]:
    global _added
    with _lock:
        if _added is not None:
            return _added
        folder = _folder
    found: dict[str, tuple[str, ...]] = {}
    if folder:
        try:
            from src.config import settings_store
            stored = settings_store.read_document(folder, DOCUMENT)
            data = json.loads(stored[0]) if stored else {}
            if isinstance(data, dict):
                found = {str(k): tuple(p for p in (normal(x) for x in v) if p) for k, v in data.items()
                         if isinstance(v, list)}
        except Exception as e:
            logger.warning(f"The player's own command wordings could not be read: {e}")
    with _lock:
        if _folder == folder:
            _added = found
    return found


def added(key: str) -> tuple[str, ...]:
    """The player's own wordings for this command."""
    return _load().get(key, ())


def with_added(key: str, builtin) -> tuple[str, ...]:
    """The command's phrases with the player's own: theirs first, the longest of them before the shorter."""
    own = added(key)
    if not own:
        return tuple(builtin)
    return tuple(sorted(own, key=len, reverse=True)) + tuple(builtin)


def _store(lists: dict[str, tuple[str, ...]]) -> None:
    global _added
    from src.config import settings_store
    lists = {k: v for k, v in lists.items() if v}
    settings_store.write_document(_folder, DOCUMENT, json.dumps({k: list(v) for k, v in sorted(lists.items())},
                                                                ensure_ascii=False, indent=1))
    with _lock:
        _added = lists


def add(key: str, phrase: str, builtin=()) -> str:
    """Adds a wording. The reason it was not added, or "" when it was."""
    if not _folder:
        return "The wordings cannot be stored: no Mantella folder is in use."
    if key not in LISTS and not key.startswith(ORDER_PREFIX):
        return "No such command."
    said = normal(phrase)
    if len(said) < 2:
        return "Type the words as you say them."
    if len(said.split()) > MAX_WORDS:
        return f"A wording is at most {MAX_WORDS} words: the commands only listen to short lines."
    if said in builtin or said in added(key):
        return f"\"{said}\" is in the list already."
    lists = dict(_load())
    lists[key] = lists.get(key, ()) + (said,)
    _store(lists)
    return ""


def remove(key: str, phrase: str) -> bool:
    """Takes one of the player's own wordings out again. The lists in the code are not changed."""
    said = normal(phrase)
    lists = dict(_load())
    if not _folder or said not in lists.get(key, ()):
        return False
    lists[key] = tuple(p for p in lists[key] if p != said)
    _store(lists)
    return True


def reset_for_tests() -> None:
    use_folder(None)
