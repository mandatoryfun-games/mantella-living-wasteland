"""Voices from the player's own game, built on their PC by the Setup page's button.

A player's voice server starts with none of the game's voices, and a voice it lacks comes out as a random one
on every line. The game's voice lines cannot be shipped, but every player owns them: the companions, the settler
voice pool and Rex Goodman are built here from the player's own archives (src/game_voice_references.py), into
Documents\\My Games\\Mantella\\voices. The server counts them as known voices and sends a voice's sample to the
voice server the first time a character speaks in it (src/tts/omnivoice.py, ensure_reference).

The Settlers of the Commonwealth voices live in that mod's own archives, so they are read through the player's
mod manager profile, as are the voices the profile's other mods bring (a companion like Heather, the characters of
Interesting NPCs), from their archives or loose files; everything else comes from the game's own Data folder, the
way the references in use were built. Rex is built with the lively choice of lines.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from src import utils

logger = utils.get_logger()

FOLDER_NAME = "voices"
STATE_FILE = "_build.json"
SETTLERS_PLUGIN = "3DNPC_FO4Settler.esp"
VOICES_ARCHIVE = "Fallout4 - Voices.ba2"
REX = "npcmrexgoodman"
# the archives that voice the named characters, read for every voice type they hold
NAMED_SOURCES = (("Fallout4.esm", VOICES_ARCHIVE), ("DLCRobot.esm", "DLCRobot - Voices_en.ba2"),
                 ("DLCCoast.esm", "DLCCoast - Voices_en.ba2"), ("DLCNukaWorld.esm", "DLCNukaWorld - Voices_en.ba2"),
                 ("DLCworkshop03.esm", "DLCworkshop03 - Voices_en.ba2"))
NOT_A_CHARACTER = ("announcer", "do_not_record", "crowd", "holotape")
# voice types of the game's that people talk in without NPC in the name: the robots, the super mutants, the synths,
# the factions' own, nearly everyone in Far Harbor, and Vault 88's two
SPEAKERS = ("robot", "supermutant", "synthgen", "gunners", "trapper", "gang", "institutecourser",
            "institutescientist", "railroadagent", "norwegianghoul", "mainer", "dlc03male", "dlc03female",
            "dlc04trader", "dlc06male", "dlc06female")
# what those words also find and nobody talks to: terminals, turrets, radio towers, beeps; and children
NOT_A_SPEAKER = NOT_A_CHARACTER + ("child", "computer", "system", "turret", "relaytower", "bleep")
# Mantella's own voice slots and its singers' songs are in a mod's voice folders too: they are nobody's voice
NOT_A_CHARACTERS_MOD = ("mantella", "akasinger")

_folder: Path | None = None
_current: "Build | None" = None
_lock = threading.Lock()


@dataclass(frozen=True)
class Job:
    voice: str
    plugin: str
    archive: str | None
    lively: bool = False
    through_mo2: bool = False


def use_folder(save_folder) -> None:
    """The settings folder the voices are kept in; the server looks there for a voice's sample."""
    global _folder
    from src.tts import omnivoice
    if _folder is not None:
        omnivoice.remove_sample_dir(_folder)     # another folder's samples are not this one's
    _folder = Path(save_folder) / FOLDER_NAME if save_folder else None
    if _folder is not None:
        omnivoice.add_sample_dir(_folder)


def folder() -> Path | None:
    return _folder


def built() -> list[str]:
    """The voices built so far, by name."""
    if _folder is None or not _folder.is_dir():
        return []
    return sorted(p.stem for p in _folder.glob("*.wav"))


def is_named(voice: str) -> bool:
    """A voice type of one character (NPCMSturges, DLC03COAMaleBrotherKane), not a pool, a creature, an announcer."""
    return ("npc" in voice or voice.startswith("dlc03coa")) and not any(w in voice for w in NOT_A_CHARACTER)


def is_speaker(voice: str) -> bool:
    """A voice type somebody can be talked to in: a named character's, or one of SPEAKERS."""
    return is_named(voice) or (any(w in voice for w in SPEAKERS) and not any(w in voice for w in NOT_A_SPEAKER))


def named_jobs(data_dir) -> list[Job]:
    """The voice of everyone in the player's game who can be talked to. A voice left out is not missed until
    its character speaks in one of the settler pool (Sturges, Captain Avery, a Protectron)."""
    from src import game_voice_references as gvr
    jobs = []
    for plugin, archive in NAMED_SOURCES:
        path = Path(data_dir) / archive
        if not path.is_file():
            continue
        try:
            types = gvr.voice_types_in(gvr.voice_entries([path], plugin))
        except Exception as e:
            logger.warning(f"Voices: {archive} could not be read ({e}): its characters are skipped")
            continue
        jobs += [Job(v, plugin, archive) for v in types if is_speaker(v)]
    return jobs


def mod_jobs(data_dir, mod_folder) -> list[Job]:
    """Every voice the mod manager profile's mods bring that the game does not have: a companion like
    Heather, the characters of Interesting NPCs. Unbuilt, each of them spoke in a stand-in voice."""
    mo2 = _mo2_sources(mod_folder, data_dir) if mod_folder else None
    if mo2 is None:
        return []
    try:
        found = mo2.mod_voice_types(leave_out=NOT_A_CHARACTERS_MOD)
    except Exception as e:
        logger.warning(f"Voices: the mods' voices could not be listed ({e}): they are skipped")
        return []
    return [Job(voice, plugin, None, through_mo2=True) for voice, plugin in found
            if not any(w in voice for w in NOT_A_CHARACTER)]


def plan(data_dir=None, mod_folder=None) -> list[Job]:
    """Every voice the button builds: the companions, the settler pool (ghouls' too) and Rex, each once; then,
    with the game's Data folder, the voice of everyone else in it who talks; then, with the mod manager's
    Mantella mod folder, the voices the profile's mods bring."""
    from src.game_voice_references import FOLLOWER_VOICES
    from src.settler_voices import GHOUL_VOICES, SETTLER_VOICES
    jobs, seen = [], set()

    def add(job):
        if job.voice not in seen:
            seen.add(job.voice)
            jobs.append(job)

    for voice, plugin, archive in FOLLOWER_VOICES:
        add(Job(voice, plugin, archive))
    for lists in (SETTLER_VOICES, GHOUL_VOICES):
        for names in lists.values():
            for voice in names:
                if voice.startswith("f3dnpc_"):
                    add(Job(voice, SETTLERS_PLUGIN, None, through_mo2=True))
                else:
                    add(Job(voice, "Fallout4.esm", VOICES_ARCHIVE))
    add(Job(REX, "Fallout4.esm", VOICES_ARCHIVE, lively=True))
    if data_dir is not None:
        for job in named_jobs(data_dir):
            add(job)
        for job in mod_jobs(data_dir, mod_folder):
            add(job)
    return jobs


def _mo2_sources(mod_folder, data_dir):
    """The player's mod manager profile, for the voices that live in a mod's archives; None without one."""
    try:
        from check_installed_scripts import mo2_root_for, selected_profile
        from src.game_voice_references import Mo2Sources
        root = mo2_root_for(mod_folder)
        if not root:
            return None
        return Mo2Sources(root, selected_profile(root), data_dir)
    except Exception as e:
        logger.warning(f"Voices: the mod manager profile could not be read ({e}): its mod voices are skipped")
        return None


def _build_one(job: Job, data_dir: Path, out_dir: Path, mo2, log) -> Path | None:
    from src import game_voice_references as gvr
    calm = dict(gvr.EMOTION_RANK)
    if job.lively:
        gvr.EMOTION_RANK.clear()
        gvr.EMOTION_RANK.update(gvr.LIVELY_RANK)
    try:
        if job.through_mo2:
            if mo2 is None:
                log(f"{job.voice}: no mod manager profile found - skipped")
                return None
            return gvr.build_from(mo2, job.voice, job.plugin, out_dir, log=log)
        return gvr.build_reference(data_dir, job.voice, job.plugin, job.archive, out_dir, log=log)
    finally:
        gvr.EMOTION_RANK.clear()
        gvr.EMOTION_RANK.update(calm)


class Build:
    """One run of the button, in the background. Its progress is kept in voices\\_build.json for the page."""

    def __init__(self, game_folder, mod_folder, jobs: list[Job]):
        self._data = Path(game_folder) / "Data"
        self._mod_folder = mod_folder
        self._jobs = jobs
        self._state = {"state": "queued", "done": 0, "total": len(jobs), "current": "", "built": [], "skipped": [],
                       "started": time.time(), "finished": None}
        self._thread = threading.Thread(target=self._run, daemon=True, name="game_voices")

    def state(self) -> dict:
        with _lock:
            return json.loads(json.dumps(self._state))

    def _set(self, **changes) -> None:
        with _lock:
            self._state.update(changes)
            snapshot = dict(self._state)
        try:
            _folder.mkdir(parents=True, exist_ok=True)
            tmp = _folder / (STATE_FILE + ".saving")
            tmp.write_text(json.dumps(snapshot), encoding="utf-8")
            os.replace(tmp, _folder / STATE_FILE)
        except OSError as e:
            logger.debug(f"Voices: progress not saved: {e}")

    def _run(self) -> None:
        global _current
        self._set(state="building")
        mo2 = _mo2_sources(self._mod_folder, self._data) if any(j.through_mo2 for j in self._jobs) else None
        built, skipped = [], []
        try:
            for n, job in enumerate(self._jobs):
                self._set(current=job.voice, done=n)
                try:
                    made = _build_one(job, self._data, _folder, mo2, lambda line: logger.info(f"Voices: {line}"))
                except Exception as e:
                    logger.warning(f"Voices: {job.voice} not built: {e}")
                    made = None
                (built if made else skipped).append(job.voice)
                self._set(built=list(built), skipped=list(skipped))
            self._set(state="done", done=len(self._jobs), current="", finished=time.time())
            logger.log(23, f"Voices from the game: {len(built)} built, {len(skipped)} skipped")
        except Exception as e:
            self._set(state="failed", current="", finished=time.time())
            logger.error(f"Voices from the game: the build stopped: {e}")
        finally:
            with _lock:
                if _current is self:
                    _current = None


def start(game_folder, mod_folder, jobs: list[Job] | None = None) -> "Build | str":
    """Starts the build in the background; what is in the way otherwise."""
    global _current
    if _folder is None:
        return "The settings folder is not known yet."
    if not game_folder or not (Path(game_folder) / "Data" / VOICES_ARCHIVE).is_file() and jobs is None:
        return "Set the Fallout 4 VR folder above first: the voices are built from its Data folder."
    if not (Path(game_folder) / "Data").is_dir():
        return "Set the Fallout 4 VR folder above first: the voices are built from its Data folder."
    with _lock:
        if _current is not None:
            return "The voices are being built already."
        build = Build(game_folder, mod_folder,
                      jobs if jobs is not None else plan(Path(game_folder) / "Data", mod_folder))
        _current = build
    build._thread.start()
    return build


def status() -> dict | None:
    """The build running now, else the last one's record; None when there never was one."""
    with _lock:
        current = _current
    if current is not None:
        return current.state()
    if _folder is None:
        return None
    try:
        last = json.loads((_folder / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if last.get("state") in ("queued", "building"):
        last["state"] = "stopped"           # the server closed during it
    return last
