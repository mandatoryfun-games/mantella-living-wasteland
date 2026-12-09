"""One memory per playthrough.

Every memory row - lines, summaries, diaries, arcs, rumours, memory graph facts - carries a
world_id, and every lookup filters by it.

The world is an id the save makes for itself (MantellaWorld.esp's quest, papyrus/MantellaWorld.psc:
32 random hex digits, made once when that quest first starts - a new game gets a new one, a save
that already carried one keeps it - and kept on a quest nothing resets) and sends with every
conversation start and idle call check. The server files everything under it as sent, lowercased:
Papyrus strings share one case-insensitive pool, so the game can hand back an id in another casing.
Nothing else - the player's name, the game day, which world was used last - ever decides a world,
so two playthroughs can never share one.

A save that sends an empty id (scripts without MantellaWorld.esp) gets a new random id in the
reply, which those scripts keep. Scripts that send no id at all (before v82) keep "default", as
Mantella always did. An id is only ever a label: "default" included, none has a meaning here.
The register is worlds.json beside config.ini (when each world was made and last used).
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

FILE_NAME = "worlds.json"
_lock = threading.Lock()


def clean(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def new_id() -> str:
    return secrets.token_hex(16)


def scoped_path(path, world: str | None):
    """A per-playthrough file: the first world ("default") keeps the plain name it always had, any
    other sits beside it as <name>.<world><ext>. Same type as it was given."""
    w = clean(world or "")
    if not w or w == "default":
        return path
    p = Path(path)
    out = p.with_name(f"{p.stem}.{w}{p.suffix}")
    return out if isinstance(path, Path) else str(out)


def note_player(save_folder, world: str, name: str) -> None:
    """The player's name in this playthrough, for the pages. Only a change writes the file."""
    w = clean(world)
    if not w or not name:
        return
    with _lock:
        path = Path(save_folder) / FILE_NAME
        data = _load(path)
        entry = data["worlds"].get(w)
        if entry is not None and entry.get("player") != name:
            entry["player"] = name
            _save(path, data)


def played(save_folder) -> list[tuple[str, dict]]:
    """Every playthrough in the register, the one played last first."""
    data = _load(Path(save_folder) / FILE_NAME)
    return sorted(data["worlds"].items(), key=lambda kv: -float((kv[1] or {}).get("last_used") or 0))


def current(save_folder) -> str:
    """The playthrough played last, "default" before there is any."""
    known = played(save_folder)
    return known[0][0] if known else "default"


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("worlds"), dict) else {"worlds": {}}
    except (OSError, ValueError):
        return {"worlds": {}}


def _save(path: Path, data: dict):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def resolve(save_folder, token: str | None) -> tuple[str, str]:
    """(world id, why): the save's own id, or a new one when it sent none."""
    world = clean(token or "")
    why = "the save's own world"
    if not world:
        world, why = new_id(), "a new world for a save that had none"
    now = time.time()
    with _lock:
        path = Path(save_folder) / FILE_NAME
        data = _load(path)
        entry = data["worlds"].setdefault(world, {"created": now})
        entry["last_used"] = now
        _save(path, data)
    if why != "the save's own world":
        logger.info(f"World: {world} - {why}")
    return world, why
