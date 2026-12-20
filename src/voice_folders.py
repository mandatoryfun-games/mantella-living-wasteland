"""Where the server writes spoken lines, and the voice slots that must be there before the game starts.

The game plays a line from a voice slot: a .fuz file in the Mantella mod's Sound\\Voice\\Mantella.esp folders, which
the server overwrites for each line. Under Mod Organizer the lines go to its overwrite folder instead of the mod's
own folder: the game sees overwrite above every mod, and a Wabbajack compile never packs it, so a list never ships
the player's recordings. Mod Organizer shows the game only the files there when it starts, so the slots are put in
overwrite (copies of the mod's own) when the server starts, before the game; after that each line replaces the
file in place, as it did in the mod's folder.

A server started from a list's own mods folder (…\\mods\\MantellaServer) uses that list's Mantella mod and its
Stock Game, whatever the shared settings name: two installs on one PC share Mantella's settings.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import wave
from pathlib import Path

from src import utils

logger = utils.get_logger()

VOICE_SUBFOLDER = os.path.join("Sound", "Voice", "Mantella.esp")
SILENT_SLOT = "silent_slot.fuz"


def _mo2_root(folder: str, levels: int = 6) -> str | None:
    """The nearest folder above (or at) this one holding ModOrganizer.ini, at most `levels` folders up."""
    here = os.path.abspath(folder or "")
    for _ in range(levels):
        if os.path.isfile(os.path.join(here, "ModOrganizer.ini")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    return None


def _ini_setting(root: str, key: str) -> str:
    try:
        with open(os.path.join(root, "ModOrganizer.ini"), encoding="utf-8-sig", errors="replace") as f:
            for raw in f:
                name, sep, value = raw.partition("=")
                if sep and name.strip() == key:
                    return value.strip().strip('"')
    except OSError:
        pass
    return ""


def overwrite_folder(root: str) -> str:
    """Mod Organizer's overwrite folder: <instance>\\overwrite unless its settings move it."""
    base = _ini_setting(root, "base_directory") or root
    named = _ini_setting(root, "overwrite_directory")
    if not named:
        return os.path.join(root, "overwrite")
    named = named.replace("%BASE_DIR%", base)
    return os.path.normpath(named if os.path.isabs(named) else os.path.join(root, named))


def mods_folder(root: str) -> str:
    """Mod Organizer's mods folder: <instance>\\mods unless its settings move it."""
    base = _ini_setting(root, "base_directory") or root
    named = _ini_setting(root, "mod_directory")
    if not named:
        return os.path.join(root, "mods")
    named = named.replace("%BASE_DIR%", base)
    return os.path.normpath(named if os.path.isabs(named) else os.path.join(root, named))


def overlay_for(path: str) -> str:
    """Where the server writes a file that belongs in a mod's folder: the same place under Mod Organizer's overwrite
    folder (<mods>\\<mod>\\Sound\\... -> <overwrite>\\Sound\\...) when the mod is under one, else the path itself.
    A mod's own folder is never written to: a list is built from it."""
    root = _mo2_root(path, levels=12)       # <mods>\\<mod>\\Sound\\Voice\\<plugin>\\<voice type>\\file and deeper
    if not root:
        return path
    mods = os.path.normcase(os.path.abspath(mods_folder(root)))
    here = os.path.abspath(path)
    try:
        inside = os.path.relpath(here, mods_folder(root))
    except ValueError:                  # another drive
        return path
    if os.path.normcase(here).startswith(mods + os.sep) and not inside.startswith(".."):
        parts = inside.split(os.sep, 1)
        return os.path.join(overwrite_folder(root), parts[1]) if len(parts) == 2 else overwrite_folder(root)
    return path


def voice_write_folder(mod_folder: str) -> str:
    """Where spoken lines go: overwrite's Sound\\Voice\\Mantella.esp under Mod Organizer, else the mod's own."""
    return write_folder_for(os.path.join(mod_folder, VOICE_SUBFOLDER))


def write_folder_for(voice_folder: str) -> str:
    """The folder lines are written to for a mod's voice folder (…\\MantellaMod\\Sound\\Voice\\Mantella.esp):
    the same place in Mod Organizer's overwrite folder when the mod is under one, else the voice folder itself.
    Worked out at each use, so a mod folder changed after start-up is followed."""
    root = _mo2_root(voice_folder)
    if root:
        return os.path.join(overwrite_folder(root), VOICE_SUBFOLDER)
    return voice_folder


def prepare_slots(mod_voice_folder: str, write_folder: str) -> int:
    """Copies every voice slot the mod ships into the write folder where none is there yet (a slot left by an
    earlier session keeps its file). The number copied; 0 when lines go to the mod's own folder."""
    if os.path.normcase(os.path.normpath(mod_voice_folder)) == os.path.normcase(os.path.normpath(write_folder)):
        return 0
    count = 0
    if not os.path.isdir(mod_voice_folder):
        return 0
    for voice in sorted(os.listdir(mod_voice_folder)):
        source = os.path.join(mod_voice_folder, voice)
        if not os.path.isdir(source):
            continue
        for name in os.listdir(source):
            if not name.lower().endswith(".fuz"):
                continue
            target = os.path.join(write_folder, voice, name)
            if not os.path.exists(target):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(os.path.join(source, name), target)
                count += 1
    return count


def writes_to_overlay(voice_folder: str) -> bool:
    """True when lines for this voice folder go somewhere above the mod (overwrite), not into the mod itself."""
    return os.path.normcase(os.path.normpath(write_folder_for(voice_folder))) != os.path.normcase(
        os.path.normpath(voice_folder))


def server_folder() -> str:
    """The folder this server runs from."""
    return utils.resolve_path()


def list_root(server: str | None = None) -> Path | None:
    """The modlist this server sits in (its …\\mods\\MantellaServer), or None."""
    here = Path(server or server_folder()).resolve()
    if here.name.lower() != "mantellaserver" or here.parent.name.lower() != "mods":
        return None
    return here.parent.parent


def list_mantella_mod(server: str | None = None) -> str | None:
    """The Mantella mod of the list this server sits in (…\\mods\\MantellaMod beside it)."""
    root = list_root(server)
    mod = root / "mods" / "MantellaMod" if root else None
    return str(mod) if mod is not None and mod.is_dir() else None


def list_game_folder(server: str | None = None) -> str | None:
    """The list's own copy of the game (<list>\\Stock Game), when it holds Fallout4VR.exe."""
    root = list_root(server)
    game = root / "Stock Game" if root else None
    return str(game) if game is not None and (game / "Fallout4VR.exe").is_file() else None


def _voice_tools(config) -> Path | None:
    for t in (Path(getattr(config, "facefx_path", "") or ""),
              Path(getattr(config, "mod_path_base", "") or "") / "Sound" / "Voice" / "Processing"):
        if str(t) not in ("", ".") and (t / "xWMAEncode.exe").is_file():
            return t
    return None


def silent_slot(config) -> str | None:
    """A silent line (.fuz), made once with the voice tools and kept in the save folder; None without the tools."""
    keep = Path(getattr(config, "save_folder", "") or tempfile.gettempdir()) / SILENT_SLOT
    if keep.is_file():
        return str(keep)
    tools = _voice_tools(config)
    if tools is None:
        return None
    from src.radio_news.voice import encode
    try:
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "silence.wav"
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(44100)
                w.writeframes(b"\x00\x00" * 44100)
            encode(wav, "", tools, Path(tmp) / "silence.xwm", Path(tmp) / "silence.fuz")
            keep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(tmp) / "silence.fuz", keep)
    except Exception as e:
        logger.warning(f"A silent voice line could not be made ({e})")
        return None
    return str(keep)
