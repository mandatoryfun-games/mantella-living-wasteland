"""The named characters as they ship: their names, and the background each is given.

The Characters page shows a character's shipped background in its box, to be edited - nobody writes one from
nothing - and offers the names there are. Read from the characters table that ships with the server, so it is
the same before the game has ever connected.
"""
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

_cache: tuple | None = None         # (path, time changed, {lower-case name: (name, background)})
_voices: dict = {}                  # lower-case name: the voice names the table gives them, likeliest first
VOICE_COLUMNS = ("fallout4_voice_folder", "skyrim_voice_folder", "voice_model")


def table_path(game_folder: str) -> Path:
    return Path("data") / game_folder / f"{game_folder.lower()}_characters.csv"


def _load(path: Path) -> dict:
    global _cache, _voices
    try:
        changed = path.stat().st_mtime_ns
    except OSError:
        return {}
    if _cache and _cache[0] == str(path) and _cache[1] == changed:
        return _cache[2]
    import pandas as pd
    people: dict = {}
    try:
        table = pd.read_csv(path, engine="python", encoding=utils.get_file_encoding(str(path)), dtype=str,
                            keep_default_na=False,
                            usecols=lambda column: column in ("name", "bio") + VOICE_COLUMNS)
        voices: dict = {}
        for row in table.to_dict(orient="records"):
            name = " ".join(str(row.get("name", "")).split())
            if name and name.lower() not in people:         # the first of a name, as the game matches them
                people[name.lower()] = (name, str(row.get("bio", "")).replace("\r\n", "\n").strip())
                voices[name.lower()] = [str(row[c]).strip() for c in VOICE_COLUMNS if str(row.get(c, "")).strip()]
        _voices = voices
    except Exception as e:
        logger.warning(f"characters: the shipped table could not be read: {e}")
    _cache = (str(path), changed, people)
    return people


def own_voice(game_folder: str, name: str, known, path: Path | None = None) -> str:
    """The voice this character speaks with as they ship, as the voice server names it; "" when the table
    names none the server is known to hold. known: the names of the voices there are."""
    _load(path or table_path(game_folder))
    known = {str(k).lower() for k in known}
    for voice in _voices.get(" ".join((name or "").split()).lower(), ()):
        plain = voice.split("(")[0].strip().lower().replace(" ", "")
        if plain in known:
            return plain
    return ""


def names(game_folder: str, path: Path | None = None) -> list[str]:
    """Every named character, in alphabetical order."""
    return sorted((name for name, _ in _load(path or table_path(game_folder)).values()), key=str.lower)


def find(game_folder: str, name: str, path: Path | None = None) -> tuple[str, str] | None:
    """(the character's name as it is written, their shipped background); None when there is nobody of that
    name."""
    return _load(path or table_path(game_folder)).get(" ".join((name or "").split()).lower())
