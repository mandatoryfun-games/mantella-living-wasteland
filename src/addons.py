"""Add-on packs: optional features that live outside Mantella's core and plug in here.

A pack is a Python package in a `mantella_addons` folder, either inside Mantella's own folder or inside a folder next
to it (each pack can ship as a mod of its own). The core never names a pack or what it does. It asks the questions
below, and a pack answers those it defines as functions of the same name. With no pack every answer is "nothing", and
the core runs exactly as it would alone.

A pack says which version of these questions it was written for: MANTELLA_ADDON_API = API_VERSION. A pack that
does not, or names another version, is not loaded (one log line says why). How to write one: docs/addons.md.

MANTELLA_NO_ADDONS=1 in the environment runs the core without looking for packs.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

from src import utils

logger = utils.get_logger()

API_VERSION = 1            # raised when a question changes in a way an older pack would answer wrongly
UNSET = object()
_packs = UNSET            # list of loaded pack modules, or UNSET before the first question


def _folders() -> list[Path]:
    root = Path(utils.resolve_path())
    found = [root / "mantella_addons"]
    try:
        found += sorted(p / "mantella_addons" for p in root.parent.iterdir() if p.is_dir() and p != root)
    except OSError:
        pass
    return [f for f in found if f.is_dir()]


def _load() -> list:
    if os.environ.get("MANTELLA_NO_ADDONS") == "1":
        return []
    packs = []
    for folder in _folders():
        for pkg in sorted(folder.iterdir()):
            if not (pkg / "__init__.py").is_file():
                continue
            if str(folder) not in sys.path:
                sys.path.insert(0, str(folder))
            try:
                pack = importlib.import_module(pkg.name)
            except Exception as e:
                logger.warning(f"Add-on pack {pkg.name} could not be loaded: {e}")
                continue
            wrote_for = getattr(pack, "MANTELLA_ADDON_API", None)
            if wrote_for != API_VERSION:
                logger.warning(f"Add-on pack {pkg.name} not loaded: written for add-on version {wrote_for}, "
                               f"this Mantella is version {API_VERSION}")
                continue
            packs.append(pack)
            logger.log(23, f"Add-on pack loaded: {pkg.name} ({folder})")
    return packs


def use(packs) -> None:
    """Sets the packs (a module, a list of modules, None for none, UNSET to look for them again). For tests."""
    global _packs
    if packs is None:
        _packs = []
    elif packs is UNSET or isinstance(packs, list):
        _packs = packs
    else:
        _packs = [packs]


def packs() -> list:
    global _packs
    if _packs is UNSET:
        _packs = _load()
    return _packs


def _answers(name: str, *args):
    """Each pack's answer to the question `name`, from the packs that define it."""
    out = []
    for pack in packs():
        fn = getattr(pack, name, None)
        if fn is None:
            continue
        try:
            out.append(fn(*args))
        except Exception as e:
            logger.warning(f"Add-on pack {getattr(pack, '__name__', pack)}: {name} failed: {e}")
    return out


def _chain(name: str, value, *args, on_failure=None):
    """Each pack in turn reworks the value (packs that do not define `name` leave it as it is). A pack that fails
    leaves it as it was - or, given on_failure, the answer is on_failure: an action filter may be a safety gate, and
    a gate that failed lets nothing through."""
    for pack in packs():
        fn = getattr(pack, name, None)
        if fn is None:
            continue
        try:
            value = fn(value, *args)
        except Exception as e:
            logger.warning(f"Add-on pack {getattr(pack, '__name__', pack)}: {name} failed: {e}"
                           + ("" if on_failure is None else " - nothing goes through this time"))
            if on_failure is not None:
                return on_failure
    return value


# --- what is going on -------------------------------------------------------------------------------------------

def activity_running() -> bool:
    """A pack's activity is under way in the game (the conversation's silences and timings follow it)."""
    return any(_answers("activity_running"))


def pending_reaction() -> str | None:
    """Something a pack's activity did that the NPC should react to, still waiting (not taken)."""
    return next((a for a in _answers("pending_reaction") if a), None)


def take_reaction() -> str | None:
    """The waiting reaction, taken: the NPC speaks to it now."""
    return next((a for a in _answers("take_reaction") if a), None)


def busy_actors(names: list[str]) -> set[str]:
    """Of these names, those a pack's activity is busy with (other features leave them be)."""
    busy: set[str] = set()
    for a in _answers("busy_actors", names):
        busy |= set(a or ())
    return busy


def conversation_started(request: dict, save_folder) -> None:
    _answers("conversation_started", request, save_folder)


def conversation_ended() -> None:
    _answers("conversation_ended")


def server_started(save_folder) -> None:
    _answers("server_started", save_folder)


def plain_npcs(characters) -> list[dict]:
    """The NPCs as a pack sees them: plain data, never the core's own classes. The player is left out."""
    return [{"name": str(c.name), "ref_id": str(getattr(c, "ref_id", "") or "")}
            for c in characters or () if not getattr(c, "is_player_character", False)]


# --- the turn and its lines -------------------------------------------------------------------------------------

def turn_notes(npcs: list[dict]) -> list[str]:
    """Notes a pack adds to this turn's prompt (a player turn, or settler small talk). npcs: plain_npcs()."""
    notes: list[str] = []
    for a in _answers("turn_notes", npcs):
        notes += [str(n) for n in a or () if n]
    return notes


def sound_before_line(speaker_name: str) -> str | None:
    """A wav file a pack wants played in front of this speaker's line, in the same audio file."""
    return next((str(a) for a in _answers("sound_before_line", speaker_name) if a), None)


# --- events from the game ---------------------------------------------------------------------------------------

def event_exempt(text: str) -> bool:
    """A pack's marker event: never held back by the repeat cooldown."""
    return any(_answers("event_exempt", text))


def event_repeatable(text: str) -> bool:
    """A pack's marker event that may arrive again with the same text and still counts."""
    return any(_answers("event_repeatable", text))


def describe_events(events: list[str]) -> list[str]:
    """The game's events with each pack's markers turned into words for the model."""
    return _chain("describe_events", events)


def context_update(npcs, in_settlement, location) -> list[str]:
    """Each poll's picture (the NPCs in the conversation, the settlement flag, the place), for a pack that follows
    it. The events it returns go to the prompt."""
    events: list[str] = []
    for a in _answers("context_update", npcs, in_settlement, location):
        events += list(a or ())
    return events


# --- actions ----------------------------------------------------------------------------------------------------

def action_folders() -> list[Path]:
    """Folders of action files a pack adds to the core's."""
    folders: list[Path] = []
    for a in _answers("action_folders"):
        folders += [Path(f) for f in a or ()]
    return folders


def offerable(identifiers: list[str], characters) -> list[str]:
    """The actions the model may be offered with these characters in the conversation."""
    return _chain("offerable", identifiers, characters, on_failure=[])


def filter_actions(identifiers: list[str], speaker, characters) -> list[str]:
    """The actions a reply asked for, without those a pack refuses for this speaker and these characters."""
    return _chain("filter_actions", identifiers, speaker, characters, on_failure=[])


def veto_action(identifier: str) -> bool:
    """A pack says this action must not run now."""
    return any(_answers("veto_action", identifier))


def player_text_actions(text: str, config, characters) -> list[str]:
    """Actions a pack starts directly from the player's words."""
    out: list[str] = []
    for a in _answers("player_text_actions", text, config, characters):
        out += list(a or ())
    return out


def is_game_command(text: str) -> bool:
    """The player's words are an order to a pack, not something said to the NPC (nothing is recalled for them)."""
    return any(_answers("is_game_command", text))


def reply_actions(reply: str) -> list[str]:
    """Actions a pack reads out of the model's reply."""
    out: list[str] = []
    for a in _answers("reply_actions", reply):
        out += list(a or ())
    return out


# --- settings, models, pages ------------------------------------------------------------------------------------

def config_values() -> list:
    """An add-on pack's own settings (text values), shown with the prompts and set on the config by name."""
    out: list = []
    for a in _answers("config_values"):
        out += list(a or ())
    return out


def model_task_now() -> str | None:
    """The model-table task a pack wants for the reply now (its activity running), or None for the usual one."""
    return next((a for a in _answers("model_task_now") if a), None)


def model_tasks() -> dict[str, str]:
    """Extra model-table tasks: name -> what it is for, shown on the Models page."""
    tasks: dict[str, str] = {}
    for a in _answers("model_tasks"):
        tasks.update(a or {})
    return tasks


def cheatsheet_sections(config) -> list:
    """Extra Cheatsheet sections: (id, title, rows)."""
    out: list = []
    for a in _answers("cheatsheet_sections", config):
        out += list(a or ())
    return out


def clothing_slots() -> dict:
    """Extra clothing-slot entries a pack adds to data/<game>/clothing_slots.json."""
    out: dict = {}
    for a in _answers("clothing_slots"):
        out.update(a or {})
    return out


def web_pages() -> list[dict]:
    """Pages a pack serves: {"path", "label", "group", "handle", "pack"} (src/ui/pack_pages.py serves them)."""
    out: list = []
    for pack in packs():
        fn = getattr(pack, "web_pages", None)
        if fn is None:
            continue
        try:
            for page in fn() or ():
                out.append(dict(page, pack=getattr(pack, "__name__", str(pack))))
        except Exception as e:
            logger.warning(f"Add-on pack {getattr(pack, '__name__', pack)}: web_pages failed: {e}")
    return out
