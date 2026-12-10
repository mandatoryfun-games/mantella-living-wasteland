"""A player's own changes to named characters - a voice, a background, a species - stored with the settings.

They were files in <Mantella folder>/data/<game>/character_overrides, written by hand. They are edited on the
Characters page now and kept in settings.db; files found in that folder are read in once and the folder is set
aside. Each entry is what one of those files held: a name (and, where two characters share a name, a base_id)
plus the fields to change.
"""
import json
import os
from pathlib import Path

import src.utils as utils
from src.config import settings_store

logger = utils.get_logger()

RETIRED_SUFFIX = ".imported"
# shown on the page, in this order; any other field an entry holds is kept and applied all the same
# The voice is "advanced_voice_model": the one field the voice engine takes ahead of the character's own game
# voice, whichever voice it names.
VOICE = "advanced_voice_model"
FIELDS = ("bio", VOICE)
IDENTITY = ("name", "base_id")


def _document(game_folder: str) -> str:
    return f"characters:{game_folder.lower()}"


def _key(entry: dict) -> tuple:
    return (str(entry.get("name") or "").strip().lower(), str(entry.get("base_id") or "").strip().lower())


def _clean(entry: dict) -> dict:
    """Without empty fields: an empty box means 'as the game has it', never 'blank it out'."""
    out = {}
    for field, value in entry.items():
        if value is None:
            continue
        if isinstance(value, float) and value != value:         # NaN from a CSV cell
            continue
        if isinstance(value, str):
            value = value.strip() if field in IDENTITY else value
            if not value.strip():
                continue
        out[str(field)] = value
    return out


def load(save_folder, game_folder: str) -> list[dict]:
    found = settings_store.read_document(save_folder, _document(game_folder))
    if not found:
        return []
    try:
        entries = json.loads(found[0])
    except ValueError:
        logger.error("The stored character changes are not readable; none are applied.")
        return []
    return [e for e in entries if isinstance(e, dict) and e.get("name")] if isinstance(entries, list) else []


def _store(save_folder, game_folder: str, entries: list[dict]) -> None:
    entries = sorted(entries, key=_key)
    settings_store.write_document(save_folder, _document(game_folder), json.dumps(entries, ensure_ascii=False, indent=1))


def upsert(save_folder, game_folder: str, entry: dict, replace: bool = False) -> dict:
    """Adds this character's changes to what is stored for them (replace: instead of it). The stored entry."""
    entry = _clean(entry)
    if not entry.get("name"):
        raise ValueError("a character change needs the character's name")
    entries = load(save_folder, game_folder)
    for i, old in enumerate(entries):
        if _key(old) == _key(entry):
            entries[i] = entry if replace else {**old, **entry}
            entry = entries[i]
            break
    else:
        entries.append(entry)
    _store(save_folder, game_folder, entries)
    return entry


def remove(save_folder, game_folder: str, name: str, base_id: str = "") -> bool:
    entries = load(save_folder, game_folder)
    kept = [e for e in entries if _key(e) != _key({"name": name, "base_id": base_id})]
    if len(kept) == len(entries):
        return False
    _store(save_folder, game_folder, kept)
    return True


def _entries_of(path: Path) -> list[dict]:
    extension = path.suffix.lower()
    if extension == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
    elif extension in (".yaml", ".yml"):
        import yaml
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    elif extension == ".csv":
        import pandas as pd
        # every cell as text, as the game's own table reads them
        table = pd.read_csv(path, engine="python", encoding=utils.get_file_encoding(str(path)), dtype=str,
                            keep_default_na=False)
        data = table.to_dict(orient="records")
    else:
        return []
    entries = [data] if isinstance(data, dict) else (data or [])
    return [_clean(e) for e in entries if isinstance(e, dict)]


def read_in_folder(save_folder, game_folder: str, folder, known_fields=None) -> int:
    """Files written by hand before the Characters page: read in once, in the order they were applied before, and
    the folder set aside. known_fields: the fields the game's character table has a place for - anything else
    in a file never had an effect and is not stored. How many entries were read in; 0 when there is nothing."""
    folder = Path(folder)
    try:
        files = sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in
                        (".json", ".yaml", ".yml", ".csv")), key=lambda p: (p.name.lower()))
    except OSError:
        return 0
    if not files:
        return 0
    count = 0
    for path in files:                      # the order the folder was read in before: by name
        try:
            for entry in _entries_of(path):
                if known_fields is not None:
                    unknown = sorted(k for k in entry if k not in known_fields)
                    if unknown:
                        logger.log(23, f"Character file '{path.name}': {', '.join(unknown)} had no effect and is not stored.")
                    entry = {k: v for k, v in entry.items() if k in known_fields}
                if entry.get("name"):
                    upsert(save_folder, game_folder, entry)
                    count += 1
        except Exception as e:
            logger.warning(f"Character file '{path.name}' could not be read in ({e}); it is kept in the set-aside folder.")
    retired = folder.with_name(folder.name + RETIRED_SUFFIX)
    try:
        if retired.exists():
            retired = folder.with_name(f"{folder.name}{RETIRED_SUFFIX}.{int(os.path.getmtime(folder))}")
        os.replace(folder, retired)
        logger.log(24, f"{count} character change(s) read in from {folder.name} and stored. The folder is kept as "
                       f"{retired.name}; characters are changed on the Characters page from now on.")
    except OSError as e:
        logger.warning(f"{folder} was read in but could not be set aside ({e}); its files would be read in again.")
    return count
