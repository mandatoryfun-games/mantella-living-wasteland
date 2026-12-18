"""Bar singers: a generic settler assigned to a Singing Settler microphone
becomes a singer from one of the user's packs (src/singer_packs.py).

Singing Settler runs the show - schedule, walk to the mic, breaks, applause,
which song. Its song lines all play through one fixed speaker (a hidden
AkaSinger character); MantellaBarSingers.esp (tools/bar_singers) gives that
speaker the voice type MantellaSingerVoice instead of its stock one, and this
module decides what is in that voice type's one folder
(Sound/Voice/AkaSinger.esp/MantellaSingerVoice):

* "assigned" (the game saw a settler take a singer's microphone): a generic
  settler (not a named NPC, not a child) gets a random pack of their gender
  that no other singer holds. They keep their own name and become that
  artist's impersonator: the pack's voice (singer_<id>) replaces theirs in the
  generic NPC registry and a line about the act is added to their bio (a real
  name, "<artist>" impersonator in the bio); what they had is kept.
* "live" (a singer is loaded near the player): the folder gets that singer's
  songs - every song line of the pack's gender one of the pack's songs, every
  other line Singing Settler's own stock recording. A singer without a
  pack gets the stock recordings throughout, which is what Singing Settler plays without
  this mod. The game reads a voice file when the line plays, so the folder is
  switched, not duplicated: one singer is live at a time (one bar, one stage).
* "unassigned": the singer took another job - their own voice and bio come
  back.
* "song_started" / "song_ended": while a song plays the singer is singing(),
  and Mantella keeps them out of conversations. The folder holds ONE song at a
  time - every song line of the pack's gender is it - and the next one (a
  shuffled order, no repeat until all are sung) goes in when a song ends, so
  Mantella knows the title; describe_stage() tells every conversation nearby
  who is on the microphone singing what (the settlers know X is singing Y -
  the talk goes on around the show, it never holds it).

The game sends these to POST /singer (VRACollision.PostToMantella, one way, no
reply). State (who holds which pack, what they had) lives in
singers_state.json next to the registry, so it survives a server restart.

With the server off nobody switches the folder: whatever it held last is what
EVERY singer sings (one act would sing a song left in the folder by another
act in another settlement). So a
server that shuts down puts Singing Settler's own recordings back
(reset_to_stock), and one that starts puts the next song of whoever was last on
stage back in (restore_stage) - the game says "live" only once per load, and a
server restarted while the game runs must not make that singer sing a stock
song first. Who was last on stage is kept in singers_stage.json. startup()
does both from main.py, before the game has sent anything.
"""
from __future__ import annotations

import atexit
import json
import os
import pathlib
import random
import shutil
import threading
import time

from src import utils
from src.generic_npc_registry import GenericNPCRegistry, is_child_race, is_generic_name

logger = utils.get_logger()

SINGER_PLUGIN = "MantellaBarSingers.esp"
SONGLINES_FILE = "MantellaBarSingers_songlines.json"
VOICE_FOLDER = "MantellaSingerVoice"
FALLBACK_FOLDER = "NPCFMagnolia"      # Singing Settler's own recordings, in its mod folder
STAGE_FILE = "singers_stage.json"     # who was last on stage, next to singers_state.json
PREVIOUS_FILE = "singers_previous.json"   # the last act each settler held, so a re-deal gives it back
SINGING_CAP_SECONDS = 600.0      # a song_ended lost on the way must not keep someone busy for good
JUST_SANG_SECONDS = 150.0        # after a song, conversations still know what was just sung

# what is on the stage near the player, for the conversation context
_stage: dict = {}

# a song message from a singer who left the microphone this recently does not put them back on stage
ADOPT_AFTER_LEAVING_SECONDS = 120.0

# the BarSingers that startup() made before the game was set up; the game takes it over
_startup_instance: "BarSingers | None" = None


def describe_stage(now: float | None = None) -> str:
    """One or two sentences for the conversation context, "" when nothing is on."""
    now = time.monotonic() if now is None else now
    st = dict(_stage)
    if not st:
        return ""
    name, stage = st.get("name") or "", st.get("stage_name") or ""
    their = "her" if st.get("gender") == "F" else "his"
    who = f"{name}, the settlement's singer," if name else "The settlement's singer"
    act = f" doing {their} {stage} act," if stage else ""
    title = st.get("title")
    if st.get("singing") and now - st.get("since", now) < SINGING_CAP_SECONDS:
        # A singer who was in the conversation when the song started stays
        # in it: the game refuses their lines while
        # the song plays, so the model must not write any.
        mute = (f" {name or 'The singer'} is up on the microphone and cannot talk while the song plays - "
                f"never write a line for {name or 'the singer'} until it ends.")
        if title:
            return (f"{who} is on the microphone at the bar{act} singing \"{title}\" right now. "
                    f"Anyone nearby can hear the song.{mute}")
        return f"{who} is on the microphone at the bar{act} singing one of the old pre-war songs right now.{mute}"
    ended = st.get("ended_at")
    if ended is not None and now - ended < JUST_SANG_SECONDS and title:
        return f"{who} just finished singing \"{title}\" at the bar microphone{(' as ' + stage) if stage else ''}."
    return ""


def singing_ref_id(now: float | None = None) -> str:
    """The ref id (registry form, e.g. "03B37F") of the singer on the microphone
    right now, "" when nobody is singing. The conversation leaves them out of
    who may speak while the song plays."""
    now = time.monotonic() if now is None else now
    st = _stage
    if st.get("singing") and now - st.get("since", now) < SINGING_CAP_SECONDS:
        return str(st.get("ref_id") or "")
    return ""


def repair_singer_json(body) -> dict | None:
    """A singer message whose name broke the JSON (a quote or a backslash in a settler's
    name - Papyrus cannot escape strings). The name sits between '"name": "' and
    '", "race": "'; it is escaped and the message read again. None when that fails."""
    try:
        text = body.decode("utf-8", errors="replace") if isinstance(body, (bytes, bytearray)) else str(body)
        start = text.index('"name": "') + len('"name": "')
        end = text.index('", "race": "', start)
    except ValueError:
        return None
    name = text[start:end]
    fixed = text[:start] + json.dumps(name)[1:-1] + text[end:]
    # Papyrus turns a bool into "True"/"False" (the v9/v10 "take_stage" flag): every "assigned"
    # message was refused as malformed
    import re as _re
    fixed = _re.sub(r'(:\s*)True\b', r'\1true', fixed)
    fixed = _re.sub(r'(:\s*)False\b', r'\1false', fixed)
    try:
        out = json.loads(fixed)
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


def act_line(name: str, stage_name: str, gender: str, template: str = "") -> str:
    """The bio line a singer gets: who they impersonate. A pack's singer.json may give
    its own ("act", with {name}, {stage}, {she}, {her})."""
    f = gender.upper() == "F"
    words = {"name": name, "stage": stage_name, "she": "she" if f else "he", "her": "her" if f else "his"}
    if template:
        try:
            return template.format(**words)
        except (KeyError, IndexError, ValueError):
            pass
    return ("{name} is the settlement's singer. Every evening {she} performs at the bar as a {stage} "
            "impersonator - the voice, the old records, the stage patter - and is proud of how close {she} "
            "gets. Off stage {she} is still {name}, and puts anyone right who mixes the two up.").format(**words)


def with_act(bio: str, act: str) -> str:
    return f"{bio.rstrip()}\n\n{act}" if bio and bio.strip() else act


TWIN_PLUGIN = "MantellaBarSingers.esp"     # (v12) the twins' file folder is named after the plugin


def line_file(line: int) -> str:
    return f"{int(line):08X}_1.fuz"


class BarSingers:
    def __init__(self, registry: GenericNPCRegistry, packs_root, state_path, voice_root=None,
                 songlines=None, rng=None, fallback_root=None):
        """voice_root: <singer mod>/Sound/Voice/AkaSinger.esp; songlines: {"male": [ids],
        "female": [ids]} as the plugin build wrote it; fallback_root: Singing Settler's
        Sound/Voice/AkaSinger.esp. Without voice_root and songlines a pack is still
        assigned (voice, name, bio) but no song files are written."""
        self._registry = registry
        self._root = pathlib.Path(packs_root)
        self._state_path = pathlib.Path(state_path)
        self._voice_root = pathlib.Path(voice_root) if voice_root else None
        # the songs are written to Mod Organizer's overwrite folder when the singer mod is under one: the mod's own
        # folder is what a list is built from (src/voice_folders.py)
        from src import voice_folders
        self._write_root = pathlib.Path(voice_folders.overlay_for(str(voice_root))) if voice_root else None
        self._fallback = pathlib.Path(fallback_root) / FALLBACK_FOLDER if fallback_root else None
        self._songlines = songlines or {"male": [], "female": []}
        # (v12) which set of line files the next song plays from: 0 the originals, 1 the twins
        self._set = 0
        # (review) whether the game has said which set it is on since the server started: until then a song
        # goes into both (a singer given an act before any "live" or "song_ended" got the wrong one)
        self._set_known = False
        # song files the game held open, still to be put in: target -> (source, target, since)
        self._owed: dict = {}
        self._owed_lock = threading.Lock()
        # (B7) when each singer left the microphone: a song message straggling in after it is not a
        # reason to put them back on stage
        self._left_at: dict[str, float] = {}
        self._rng = rng or random.Random()
        self._lock = threading.RLock()      # assigned() may give back another's act
        self._state: dict[str, dict] = self._load()
        self._singing_since: dict[str, float] = {}
        self._live: tuple[str, str] | None = None        # (ref id, pack id or "") in the folder now
        self._meta_seen: dict[str, tuple | None] = {}     # pack id -> singer.json (mtime, size) last read
        self._order: dict[str, list[dict]] = {}           # ref id -> songs still to sing this round
        self._current: dict[str, dict] = {}               # ref id -> the song in the folder now
        self._stage_path = self._state_path.with_name(STAGE_FILE)
        # The game can send a roster with NOBODY in it while singers are on stage; giving every
        # act back then re-dealt the acts to different singers moments later. An empty roster is
        # held as "unconfirmed" instead, and the act a settler last held is remembered.
        self._previous_path = self._state_path.with_name(PREVIOUS_FILE)
        self._previous: dict[str, str] = self._load_previous()
        self._unconfirmed: set[str] = set()
        self._load_order()
        self._away: dict = {}                             # the stage of a singer the player left mid-song
        self._reset_done = False                          # the folder was put back to stock for the shutdown
        self._exit_installed = False
        self._ctrl_handler = None                         # kept alive for Windows
        # Where the acts' speaking voices were built on this machine (the pack
        # builder's remembered folder). The voice server may be another PC that
        # never got them: the voice engine sends a sample it does not hold.
        self._voices_dir = self._find_voices_dir()
        if self._voices_dir:
            try:
                from src.tts import omnivoice
                omnivoice.add_sample_dir(self._voices_dir)
            except Exception as e:                        # another voice engine's install
                logger.debug(f"Bar singers: voice samples not registered: {e}")

    def _find_voices_dir(self) -> pathlib.Path | None:
        try:
            saved = json.loads((self._root / "settings.json").read_text(encoding="utf-8")).get("voices") or ""
        except (OSError, ValueError, AttributeError):
            saved = ""
        # only the folder the pack builder remembered for THIS singers root - no guess
        d = pathlib.Path(saved) if saved else None
        return d if d and d.is_dir() else None

    def voice_sample(self, pack: dict) -> pathlib.Path | None:
        """The act's speaking-voice sample on this machine, if it is here."""
        f = self._voices_dir / f"{pack.get('voice', '')}.wav" if self._voices_dir else None
        return f if f and f.is_file() else None

    def _prepare_voice(self, pack: dict, who: str):
        """Part of handing out an act: make sure the voice server can speak in its
        voice BEFORE the singer's first line. A voice the server did not hold made
        every line a different random voice, male and female. Off the caller's
        thread: it asks the server."""
        def work():
            try:
                from src.tts import omnivoice
                state = omnivoice.ensure_reference(pack.get("voice", ""))
            except Exception as e:
                logger.warning(f"Bar singer: could not check {who}'s voice with the voice server: {e}")
                return
            if state == "server":
                logger.log(23, f"Bar singer: {who}'s voice ({pack.get('voice')}) is on the voice server")
            elif state == "sent":
                logger.log(23, f"Bar singer: {who}'s voice ({pack.get('voice')}) was not on the voice server - sample sent")
            elif state == "unreachable":
                logger.warning(f"Bar singer: could not reach the voice server to check {who}'s voice "
                               f"({pack.get('voice')}) - is omnivoice_url right? The sample is here and is sent "
                               f"with each line.")
            elif state == "missing":
                logger.warning(f"Bar singer: {who}'s voice ({pack.get('voice')}) is neither on the voice server nor "
                               f"in {self._voices_dir or 'a known voices folder'} - build the pack again")
        threading.Thread(target=work, name="singer-voice", daemon=True).start()

    def attach_registry(self, registry: GenericNPCRegistry):
        """startup() makes the object before the game exists; the game hands its registry over."""
        self._registry = registry

    # The acts are kept per playthrough, under the settler's registry key (the bare ref id in the
    # first world, "<ref>@<world>" in any other - src/generic_npc_registry.py): a new game deals its
    # own acts, and loading one save never gives back the acts of another.
    def _k(self, ref_id: str) -> str:
        key = getattr(self._registry, "key", None)
        return key(ref_id) if callable(key) else ref_id

    def _mine(self, key: str) -> bool:
        in_world = getattr(self._registry, "in_world", None)
        return in_world(key) if callable(in_world) else "@" not in key

    @staticmethod
    def _ref(key: str) -> str:
        return key.split("@", 1)[0]

    # --- persistence -----------------------------------------------------------

    def _load(self) -> dict:
        try:
            state = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in state.items() if isinstance(v, dict) and v.get("pack")}

    SAVE_TRIES = 10            # 50 ms apart: a reader holding the file open (the /singers page, the news)

    def _save(self) -> bool:
        """Writes the acts. On Windows the swap fails while another thread has the file open; it is
        tried again for a moment, and if it still fails the save stays owed and the next one writes
        it. Raising here left the registry swapped with the state unsaved - after a restart the act
        was dealt again."""
        tmp = self._state_path.with_suffix(".tmp")
        for attempt in range(self.SAVE_TRIES):
            try:
                tmp.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
                os.replace(tmp, self._state_path)
                if getattr(self, "_save_owed", False):
                    logger.log(23, "Bar singers: the state owed from an earlier save is written now")
                self._save_owed = False
                return True
            except OSError as e:
                last = e
                time.sleep(0.05)
        self._save_owed = True
        logger.warning(f"Bar singers: state not saved ({last}) - written with the next change")
        return False

    def _load_previous(self) -> dict[str, str]:
        try:
            data = json.loads(self._previous_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError):
            return {}
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v}

    def _remember_previous(self, ref_id: str, pack_id: str) -> None:
        self._previous[ref_id] = pack_id
        try:
            tmp = self._previous_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._previous, indent=2), encoding="utf-8")
            os.replace(tmp, self._previous_path)
        except OSError as e:
            logger.debug(f"Bar singers: previous acts not saved: {e}")

    # --- packs -------------------------------------------------------------------

    def packs(self) -> dict[str, dict]:
        """Built packs with a voice and at least one song to sing, by id."""
        out = {}
        changed: list[dict] = []
        if not self._root.is_dir():
            return out
        for d in sorted(self._root.iterdir()):
            f = d / "_built" / "songs.json"
            if not f.exists():
                continue
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            p["songs"] = [s for s in p.get("songs", []) if not s.get("instrumental")]
            if p.get("voice") and p["songs"]:
                meta = d / "singer.json"
                try:
                    extra = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
                    if not isinstance(extra, dict):
                        raise ValueError("not an object")
                except (OSError, ValueError) as e:
                    # hand-edited and broken: this act keeps the default act line; one
                    # bad file used to make every singer event fail
                    logger.warning(f"Bar singers: {meta} could not be read ({e}) - the default act line is used")
                    extra = {}
                p["act"] = extra.get("act", "") if isinstance(extra.get("act", ""), str) else ""
                # singer.json's stage name wins over the one the build copied:
                # it is edited on the /singers page, and a rebuild is not needed for it
                if isinstance(extra.get("stage_name"), str) and extra["stage_name"].strip():
                    p["stage_name"] = extra["stage_name"].strip()
                p["dir"] = str(d)
                out[p["id"]] = p
                try:
                    st = meta.stat()
                    stamp = (st.st_mtime_ns, st.st_size)
                except OSError:
                    stamp = None
                seen = self._meta_seen.get(p["id"])
                self._meta_seen[p["id"]] = stamp
                if seen is not None and stamp != seen:
                    changed.append(p)
        for p in changed:
            self._act_changed(p)
        return out

    def _act_changed(self, pack: dict):
        """A pack's singer.json changed (the /singers page, or a hand edit): whoever holds the
        act gets the new stage name and act line in their bio now, not at the next load."""
        for key, held in list(self._state.items()):
            # another playthrough's holder gets it when that save is played (assigned() rewrites it)
            if held.get("pack") == pack["id"] and held.get("before") and self._mine(key):
                ref_id = self._ref(key)
                self._persona(ref_id, pack, held["before"])
                if _stage.get("ref_id") == ref_id:
                    # on stage now: what conversations are told about the act changes with it
                    _stage["stage_name"] = pack.get("stage_name") or _stage.get("stage_name", "")
                logger.log(23, f"Bar singer: {held['before'].get('assigned_name') or ref_id}'s act line "
                               f"rewritten ({pack.get('stage_name')})")

    def folder(self, set_no: int = 0) -> pathlib.Path | None:
        """(v12) set 0: <mod>/Sound/Voice/AkaSinger.esp/MantellaSingerVoice; set 1: the twins' folder,
        <mod>/Sound/Voice/MantellaBarSingers.esp/MantellaSingerVoice."""
        return self._folder_under(self._write_root, set_no)

    @staticmethod
    def _folder_under(voice_root, set_no: int) -> pathlib.Path | None:
        if not voice_root:
            return None
        if set_no == 1:
            return voice_root.parent / TWIN_PLUGIN / VOICE_FOLDER
        return voice_root / VOICE_FOLDER

    def prepare_overlay(self) -> int:
        """Copies each line file the singer mod ships into the overwrite folder where none is there yet. Mod
        Organizer shows the game only the files there when it launches, so a song written later to a new file
        there would not be heard. Returns files copied; 0 outside a mod manager."""
        if not self._voice_root or self._write_root == self._voice_root:
            return 0
        made = 0
        for set_no in (0, 1):
            shipped, overlay = self._folder_under(self._voice_root, set_no), self._folder_under(self._write_root, set_no)
            if not shipped.is_dir():
                continue
            for f in shipped.iterdir():
                if f.is_file() and f.suffix.lower() == ".fuz" and not (overlay / f.name).exists():
                    overlay.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, overlay / f.name)
                    made += 1
        return made

    def twins_available(self) -> bool:
        return bool(self._songlines.get("twins"))

    def use_set(self, value) -> None:
        """(v12) the game flipped MantellaSingerSet: the next song is written there."""
        try:
            v = int(value)
        except (TypeError, ValueError):
            return
        if v in (0, 1) and (v == 0 or self.twins_available()):
            self._set_known = True
            if v != self._set:
                # (review) the game flipped the set: whatever is in it is two songs old. A reload re-sends
                # "live" for the same singer, and live() wrote nothing for a singer it thought was live.
                self._live = None
            self._set = v

    def _target_name(self, line: int, set_no: int) -> str | None:
        if set_no == 0:
            return line_file(line)
        twin = (self._songlines.get("twins") or {}).get(str(int(line)))
        return line_file(twin) if twin is not None else None

    def next_song(self, ref_id: str, pack: dict) -> dict:
        """The pack's next song for this singer: a shuffled round of TITLES, none
        repeated until every one has been sung, never the same title twice in a
        row; a title with several versions (recordings) gets one at random each
        time it comes round."""
        from src.singer_packs import song_key
        key = lambda s: song_key(s.get("title", "")) or s["file"]
        # a saved round is matched to the act's songs.json as it is now: a song removed
        # since is skipped, one given a backing since gets it
        by_file = {s["file"]: s for s in pack["songs"]}
        left = [[by_file[x["file"]] for x in g if x.get("file") in by_file]
                for g in (self._order.get(ref_id) or [])]
        left = [g for g in left if g]
        if not left:
            groups: dict[str, list[dict]] = {}
            for s in pack["songs"]:
                groups.setdefault(key(s), []).append(s)
            left = list(groups.values())
            self._rng.shuffle(left)
            last = self._current.get(ref_id)
            if last and len(left) > 1 and key(left[0][0]) == key(last):
                left.append(left.pop(0))
        versions = left.pop(0)
        song = self._rng.choice(versions)
        self._order[ref_id] = left
        self._current[ref_id] = song
        self._note_stage()
        return song

    def fill(self, pack: dict | None, song: dict | None = None, set_no: int | None = None) -> int:
        """The voice folder for one singer: every song line of the pack's gender gets
        song (default: the pack's first), every other line Singing Settler's own
        recording; the Active Speakers' lines get the song's backing (see below).
        pack None = Singing Settler's throughout. Returns files written.
        (v12) set_no: the set of line files to write (default: the one the game named last)."""
        set_no = self._set if set_no is None else set_no
        folder = self.folder(set_no)
        if folder is None:
            return 0
        folder.mkdir(parents=True, exist_ok=True)
        mine: dict[int, pathlib.Path] = {}
        if pack:
            song = song or pack["songs"][0]
            lines = self._songlines.get("female" if pack.get("gender", "").upper() == "F" else "male", [])
            for line in lines:
                mine[int(line)] = pathlib.Path(pack["dir"]) / "_built" / song["file"]
        # (plugin v6) The lines Singing Settler's Active Speakers say have a slot of
        # their own: for an act the song's BACKING goes there - the singer sings
        # the vocal, a speaker standing in the settlement plays the band. A pack
        # built before the backing was kept: the vocal again, which is what a
        # speaker did until v6. Everyone else: Singing Settler's own recording of
        # the line the speaker's line used to be a link to.
        theirs: dict[int, pathlib.Path] = {}
        shared = self._songlines.get("speaker_shared", {}) or {}
        for gender in ("male", "female"):
            for line in self._songlines.get(f"speaker_{gender}", []) or []:
                stock = shared.get(str(line))
                if stock is not None and self._fallback:
                    theirs[int(line)] = self._fallback / line_file(int(stock))
        if pack:
            gender = "female" if pack.get("gender", "").upper() == "F" else "male"
            backing = pathlib.Path(pack["dir"]) / "_built" / (song.get("backing") or song["file"])
            if not backing.exists():
                backing = pathlib.Path(pack["dir"]) / "_built" / song["file"]
            for line in self._songlines.get(f"speaker_{gender}", []) or []:
                theirs[int(line)] = backing
        written = 0
        speaker_lines = [int(x) for g in ("male", "female") for x in (self._songlines.get(f"speaker_{g}", []) or [])]
        for line in list(self._songlines.get("male", [])) + list(self._songlines.get("female", [])) + speaker_lines:
            src = theirs.get(int(line)) if int(line) in theirs else mine.get(int(line))
            if src is None and self._fallback and int(line) not in speaker_lines:
                src = self._fallback / line_file(line)
            if src is None or not src.exists():
                continue
            name = self._target_name(line, set_no)
            if name is None:
                continue
            target = folder / name
            if self._place(src, target):
                written += 1
        return written

    RETRY_SECONDS = 60.0         # how long a file the game holds open is tried again

    def _place(self, src: pathlib.Path, target: pathlib.Path) -> bool:
        """Copies src over target. When the game has target open (a song line playing), the copy is
        tried again in the background until it goes in: skipped, that line kept the previous act's song."""
        tmp = target.with_name(target.name + ".tmp")
        with self._owed_lock:                 # one writer per file at a time: this and the retry below
            try:
                shutil.copyfile(src, tmp)
                os.replace(tmp, target)
                self._owed.pop(str(target), None)
                return True
            except OSError as e:              # the game has the file open right now
                tmp.unlink(missing_ok=True)
                first = str(target) not in self._owed
                self._owed[str(target)] = (src, target, time.monotonic())
                why = str(e)
            if first:
                logger.warning(f"Bar singer: could not replace {target.name} ({why}) - tried again until it goes in")
                threading.Thread(target=self._retry_owed, args=(str(target),), daemon=True).start()
            return False

    def _retry_owed(self, key: str) -> None:
        while True:
            time.sleep(self.RETRY_DELAY)
            with self._owed_lock:
                # checked and written under the lock: a newer song placed meanwhile popped the entry, and
                # the old one is never copied over it
                owed = self._owed.get(key)
                if owed is None:
                    return                    # written since (or a newer fill took its place)
                src, target, since = owed
                if time.monotonic() - since > self.RETRY_SECONDS:
                    logger.warning(f"Bar singer: {target.name} still held open - left as it was")
                    self._owed.pop(key, None)
                    return
                tmp = target.with_name(target.name + ".tmp")
                try:
                    shutil.copyfile(src, tmp)
                    os.replace(tmp, target)
                    self._owed.pop(key, None)
                    logger.log(23, f"Bar singer: {target.name} replaced on a later try")
                    return
                except OSError:
                    tmp.unlink(missing_ok=True)

    RETRY_DELAY = 1.0

    # --- assignment --------------------------------------------------------------

    def pack_of(self, ref_id: str) -> str | None:
        return (self._state.get(self._k(ref_id)) or {}).get("pack")

    def name_of(self, ref_id: str) -> str:
        """The singer's own name (they keep it: the pack is an act)."""
        held = self._state.get(self._k(ref_id))
        if held and held.get("before", {}).get("assigned_name"):
            return held["before"]["assigned_name"]
        entry = self._registry.lookup(ref_id) if self._registry is not None else None
        return entry.assigned_name if entry else ""

    def _persona(self, ref_id: str, pack: dict, before: dict):
        """Their own name and bio plus the act, in the pack's voice."""
        act = act_line(before["assigned_name"], pack.get("stage_name", pack["id"]), pack.get("gender", ""),
                       pack.get("act", ""))
        return self._registry.swap_persona(ref_id, pack["voice"], before["assigned_name"],
                                           with_act(before.get("bio", ""), act))

    def _stage_for(self, ref_id: str, pack: dict | None, title: str) -> dict:
        return {"ref_id": ref_id, "name": self.name_of(ref_id),
                "stage_name": pack.get("stage_name") if pack else "",
                "gender": (pack.get("gender", "") if pack else "").upper(),
                "title": title, "singing": False}

    def assigned(self, ref_id: str, gender: int, race: str = "", name: str = "",
                 take_stage: bool = True) -> dict | None:
        """The settler took a singer's microphone. Returns their pack, or None (a named
        NPC, a child, not registered, no free pack of their gender). take_stage: the game
        says no other singer is loaded there holding the folder (plugin v9; older
        plugins do not say, which counts as yes)."""
        key = self._k(ref_id)
        held = self._state.get(key)
        self._unconfirmed.discard(key)
        if held:                           # reported again (a reload): the same pack
            pack = self.packs().get(held["pack"])
            if pack:
                # written again every time: a singer given the pack before v5.2 was
                # renamed to the artist - their own name comes back
                self._persona(ref_id, pack, held["before"])
                self._prepare_voice(pack, held["before"].get("assigned_name") or ref_id)
                return pack
            # the act was deleted (or lost its last song): they get their own voice back
            # and a fresh act below - a voice nobody can speak in was a random voice a
            # line
            logger.log(23, f"Bar singer: {held['before'].get('assigned_name') or ref_id}'s act "
                           f"({held['pack']}) is gone - a new one is chosen")
            self.unassigned(ref_id)
        if name and not is_generic_name(name):
            return None
        if is_child_race(race):
            return None
        entry = self._registry.lookup(ref_id)
        if entry is None or is_child_race(entry.race):
            return None
        with self._lock:
            want = "F" if gender == 1 else "M"
            # only this playthrough's acts are taken: the same act can be dealt in another save
            taken = {v["pack"] for k, v in self._state.items() if self._mine(k)}
            free = [p for pid, p in self.packs().items() if p.get("gender", "").upper() == want and pid not in taken]
            if self._voices_dir:
                # an act whose voice sample is not on this machine cannot be vouched for
                unusable = [p["id"] for p in free if not self.voice_sample(p)]
                if unusable:
                    logger.warning(f"Bar singer: act(s) {unusable} left out - no voice sample in {self._voices_dir}")
                free = [p for p in free if self.voice_sample(p)]
            if not free and self._unconfirmed:
                # an act held by someone the game's last roster did not list goes to the newcomer
                for other in sorted(self._unconfirmed):
                    pid = (self._state.get(other) or {}).get("pack")
                    other_pack = self.packs().get(pid or "")
                    if other_pack and other_pack.get("gender", "").upper() == want:
                        logger.log(23, f"Bar singer: {other}'s act ({pid}) given back - not in the game's roster "
                                       f"and {entry.assigned_name} ({ref_id}) needs an act")
                        self._unassign_key(other)               # the lock is re-entrant
                        free = [other_pack]
                        break
            if not free:
                logger.log(23, f"Bar singer: no free {want} pack for {entry.assigned_name} ({ref_id})")
                return None
            previous = self._previous.get(key)
            back = [p for p in free if p["id"] == previous]
            pack = back[0] if back else self._rng.choice(free)
            if back:
                logger.log(23, f"Bar singer: {entry.assigned_name} ({ref_id}) gets their {pack.get('stage_name')} "
                               f"act back")
            before = self._persona(ref_id, pack, {"assigned_name": entry.assigned_name, "bio": entry.bio})
            if before is None:
                return None
            self._state[key] = {"pack": pack["id"], "before": before}
            # back on the microphone: their songs are theirs again, not stragglers from when they left
            self._left_at.pop(ref_id, None)
            self._order.pop(ref_id, None)            # a new act starts its own round
            self._current.pop(ref_id, None)
            self._save()
            # Someone else in the middle of a song keeps the folder until it ends.
            other_singing = bool(_stage.get("singing") and _stage.get("ref_id") not in (None, ref_id)
                                 and self.singing(str(_stage.get("ref_id"))))
        logger.log(23, f"Bar singer: {before['assigned_name']} ({ref_id}) is now a {pack.get('stage_name')} "
                       f"impersonator ({pack['id']})")
        # Their first song goes in NOW. A settler put on the microphone at show
        # time starts singing within a second or two, before the game's "live"
        # message: the song can start from a folder still holding Singing Settler's
        # own recording, with "live" arriving a moment later.
        # (v9) and only when no other singer loaded there holds the folder: Singing
        # Settler keeps the one already on stage, whose next song must not come from
        # the newcomer's act
        if not other_singing and take_stage:
            self.live(ref_id)
        self._prepare_voice(pack, before["assigned_name"])
        return pack

    def live(self, ref_id: str) -> int:
        """The singer is loaded near the player: the voice folder gets their songs.
        Nothing is copied when they are live already. Returns files written."""
        pack = self.packs().get(self.pack_of(ref_id) or "")
        key = (ref_id, pack["id"] if pack else "")
        with self._lock:
            if self._live == key:
                return 0
            song = (self._due(ref_id, pack) or self.next_song(ref_id, pack)) if pack else None
            written = self.fill(pack, song)
            if written and not self._set_known and self.twins_available():
                written += self.fill(pack, song, set_no=1 - self._set)     # (review) the game's set is not known yet
            self._live = key
            self._reset_done = False
            self._note_stage(ref_id)
            _stage.clear()
            _stage.update(self._stage_for(ref_id, pack, song["title"] if song else ""))
        who = f"{self.name_of(ref_id)} as {pack.get('stage_name')}, next \"{song['title']}\"" if pack else "Singing Settler's own songs"
        logger.log(23, f"Bar singer: {ref_id} on stage - {who}, {written} song files")
        return written

    def _due(self, ref_id: str, pack: dict) -> dict | None:
        """The song already chosen for this singer and not yet sung to the end (put in the
        folder by song_ended, or cut short by the player leaving), in its current
        songs.json form; None when there is none. live() drew a new one every time, so a
        server restart or a visit to another act skipped it."""
        cur = self._current.get(ref_id)
        if not cur:
            return None
        return next((s for s in pack["songs"] if s["file"] == cur.get("file")), None)

    def unassigned(self, ref_id: str) -> bool:
        """The singer left the microphone for another job: their own voice, name and bio back."""
        return self._unassign_key(self._k(ref_id))

    def _unassign_key(self, key: str) -> bool:
        ref_id = self._ref(key)
        with self._lock:
            held = self._state.pop(key, None)
            self._unconfirmed.discard(key)
            if not held:
                return False
            self._remember_previous(key, held["pack"])
            self._left_at[ref_id] = time.monotonic()
            b = held["before"]
            self._registry.swap_persona(ref_id, b["voice_model"], b["assigned_name"], b["bio"])
            self._singing_since.pop(ref_id, None)
            if self._live and self._live[0] == ref_id:
                self._live = None
                _stage.clear()
            # the order goes first, then is always written: the saved order had kept the
            # old act's songs, and a later act for the same settler sang them
            self._order.pop(ref_id, None)
            self._current.pop(ref_id, None)
            self._note_stage("" if self.last_on_stage() == ref_id else None)
            self._save()
        logger.log(23, f"Bar singer: {b['assigned_name']} ({ref_id}) left the microphone - own voice and bio back")
        return True

    def roster(self, ref_ids) -> list[str]:
        """Every settler on a singer's microphone in the save just loaded (plugin v9).
        An act held by anyone else is given back: the state is one file for every save,
        so after loading an earlier save, or a death the game script missed, the act
        stayed taken for good. Returns the ref ids let go."""
        keep = {self._k(str(r)) for r in ref_ids}
        held_here = [k for k in list(self._state) if self._mine(k)]
        if not keep and held_here:
            # nobody at all, while acts are held: the game's list can be read before it is
            # filled (singers were on stage a minute earlier). Nothing
            # is given back; the acts are unconfirmed until their singers report again, and
            # a newcomer who finds no free act may take one of them.
            self._unconfirmed = set(held_here)
            logger.log(23, f"Bar singers: the roster names nobody while {len(held_here)} act(s) are held - "
                           f"kept, unconfirmed: {sorted(held_here)}")
            return []
        self._unconfirmed = set()
        # only this playthrough's acts: another save's singers keep theirs for when it is played
        gone = [k for k in held_here if k not in keep]
        for k in gone:
            self._unassign_key(k)
        if gone:
            logger.log(23, f"Bar singers: {len(gone)} act(s) given back - not singers in this save: {gone}")
        return gone

    # --- server off / server back ---------------------------------------------------

    def _note_stage(self, ref_id: str | None = None):
        """Who is on stage now ("" = nobody; None = unchanged) and every singer's song
        order, for the next server start. The order was memory only: after a restart
        the round started again and the same song could be sung twice running."""
        if ref_id is None:
            ref_id = self.last_on_stage()
        try:
            tmp = self._stage_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"ref_id": ref_id, "order": self._order, "current": self._current}),
                           encoding="utf-8")
            os.replace(tmp, self._stage_path)
        except OSError as e:
            logger.warning(f"Bar singer: could not note who is on stage: {e}")

    def _load_order(self):
        try:
            saved = json.loads(self._stage_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict):
            return
        order, current = saved.get("order"), saved.get("current")
        if isinstance(order, dict):
            self._order = {str(k): [g for g in v if isinstance(g, list) and g and all(isinstance(x, dict) and x.get("file") for x in g)]
                           for k, v in order.items() if isinstance(v, list)}
        if isinstance(current, dict):
            self._current = {str(k): v for k, v in current.items() if isinstance(v, dict) and v.get("file")}

    def last_on_stage(self) -> str:
        try:
            return str(json.loads(self._stage_path.read_text(encoding="utf-8")).get("ref_id") or "")
        except (OSError, ValueError, AttributeError):
            return ""

    def reset_to_stock(self) -> int:
        """The server is going down: Singing Settler's own recordings go back into the
        folder, so that with the server off a singer sings those and not the last act's
        song. Who was on stage stays noted for restore_stage(). Does nothing without
        Singing Settler's recordings to put back. Returns files written."""
        with self._lock:
            if self._reset_done or self.folder() is None or self._fallback is None or not self._fallback.is_dir():
                return 0
            self._reset_done = True
            written = self.fill(None, set_no=0)
            if self.twins_available():
                written += self.fill(None, set_no=1)        # (v12) whichever set the game is on
            self._live = None
        try:
            logger.log(23, f"Bar singers: server shutting down - Singing Settler's own songs back in the folder ({written} files)")
        except Exception:                      # the log may be closed already at exit
            pass
        return written

    def restore_stage(self) -> int:
        """The server has started: the singer who was last on stage gets their next song
        back into the folder (reset_to_stock took it out; the game will not say "live"
        again until the next load). Returns files written, 0 when nobody was on stage or
        they hold no pack any more."""
        ref_id = self.last_on_stage()
        if not ref_id or not self.packs().get(self.pack_of(ref_id) or ""):
            return 0
        # (v12) the game's set is not known after a restart: live() writes the song into both sets until it is
        return self.live(ref_id)

    def install_exit_reset(self):
        """reset_to_stock() when the server ends: a normal exit (Ctrl+C included) and, on
        Windows, the console window being closed / log-off / shutdown. A crash or a
        killed process skips it - then the folder is as it was, like before."""
        if self._exit_installed:
            return
        self._exit_installed = True
        atexit.register(self.reset_to_stock)
        if os.name == "nt":
            try:
                import ctypes
                handler_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)

                def on_console_event(kind):
                    if kind in (2, 5, 6):      # CTRL_CLOSE_EVENT, CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT
                        self.reset_to_stock()
                    return 0                   # not handled: the usual thing happens next

                self._ctrl_handler = handler_type(on_console_event)
                ctypes.windll.kernel32.SetConsoleCtrlHandler(self._ctrl_handler, 1)
            except Exception as e:
                logger.warning(f"Bar singers: no console-close handler ({e}); the reset runs on a normal exit only")

    # --- on stage ------------------------------------------------------------------

    def _adopt(self, ref_id: str) -> bool:
        """A song message from a singer nobody reported live: the server restarted
        while the game kept running (the game says "live" once per load, so the next
        song never went in). They are on stage near the player.
        The folder is left as it is - a song may be playing from it - so the title
        is unknown until the next song goes in. True when adopted."""
        if _stage.get("ref_id") == ref_id:
            return False
        left = self._left_at.get(ref_id)
        if left is not None and time.monotonic() - left < ADOPT_AFTER_LEAVING_SECONDS:
            # a song message straggling in after they left the microphone
            logger.log(23, f"Bar singer: {ref_id} just left the microphone - not put back on stage")
            return False
        pack = self.packs().get(self.pack_of(ref_id) or "")
        with self._lock:
            self._live = (ref_id, pack["id"] if pack else "")
            self._reset_done = False
            self._note_stage(ref_id)
            _stage.clear()
            _stage.update(self._stage_for(ref_id, pack, ""))
        logger.log(23, f"Bar singer: {ref_id} on stage (from a song message) - "
                       f"{pack.get('stage_name') if pack else 'no pack'}")
        return True

    def song_started(self, ref_id: str):
        self._singing_since[ref_id] = time.monotonic()
        self._back_from_away(ref_id)
        self._adopt(ref_id)
        if _stage.get("ref_id") == ref_id:
            if _stage.get("next_title"):
                _stage["title"] = _stage.pop("next_title")
            _stage.update({"singing": True, "since": time.monotonic(), "ended_at": None})
            logger.log(23, f"Bar singer: {_stage.get('stage_name') or ref_id} singing \"{_stage.get('title') or '?'}\"")

    def song_ended(self, ref_id: str):
        """The song is over: the next one goes into the folder for the next song line."""
        self._singing_since.pop(ref_id, None)
        self._back_from_away(ref_id)
        self._adopt(ref_id)
        _stage.update({"singing": False, "ended_at": time.monotonic()})
        pack = self.packs().get(self.pack_of(ref_id) or "")
        if not pack:
            return
        with self._lock:
            song = self.next_song(ref_id, pack)
            written = self.fill(pack, song)
            if not self._set_known and self.twins_available():
                # which set the game plays next is not known yet: written to one, the other kept a stale vocal
                written += self.fill(pack, song, set_no=1 - self._set)
        # the title stays the one just sung until the next song starts
        _stage["next_title"] = song["title"]
        logger.log(23, f"Bar singer: next for {pack.get('stage_name')} - \"{song['title']}\" ({written} files)")

    def song_away(self, ref_id: str):
        """The player left mid-song (plugin v9): nobody here is singing any more, and the
        conversations elsewhere must not hear "X is on the microphone right now" for up
        to ten minutes. The song is not counted as sung - it is still in the folder and
        plays again when they are back; the stage comes back with its title then."""
        self._singing_since.pop(ref_id, None)
        if _stage.get("ref_id") == ref_id:
            self._away = dict(_stage, singing=False, since=None, ended_at=None)
            _stage.clear()
        logger.log(23, f"Bar singer: {self.name_of(ref_id) or ref_id} left behind mid-song - not counted as sung")

    def _back_from_away(self, ref_id: str):
        if not _stage and self._away.get("ref_id") == ref_id:
            _stage.update(self._away)
        self._away = {}

    def singing(self, ref_id: str) -> bool:
        since = self._singing_since.get(ref_id)
        return bool(since is not None and time.monotonic() - since < SINGING_CAP_SECONDS)

    def singing_ids(self) -> set[str]:
        return {r for r in list(self._singing_since) if self.singing(r)}


def startup(mod_path: str, save_folder: str) -> "BarSingers | None":
    """Called once when the server starts (main.py), before the game has sent anything:
    the last singer's song goes back into the folder and the reset for the shutdown is
    put in place. The game's first singer message takes this object over
    (Fallout4.bar_singers). None when there is no singer mod."""
    global _startup_instance
    from src.games.fallout4 import Fallout4
    from src.singer_packs import default_root
    folder = Fallout4.find_singer_mod(mod_path)
    if not folder:
        return None
    ss = Fallout4.find_singer_mod(mod_path, "AkaSinger.esp")
    try:
        with open(os.path.join(folder, SONGLINES_FILE), encoding="utf-8") as f:
            songlines = json.load(f)
    except (OSError, ValueError):
        songlines = None
    singers = BarSingers(None, default_root(), os.path.join(save_folder, "singers_state.json"),
                         os.path.join(folder, "Sound", "Voice", "AkaSinger.esp"), songlines,
                         fallback_root=os.path.join(ss, "Sound", "Voice", "AkaSinger.esp") if ss else None)
    singers.install_exit_reset()
    try:
        made = singers.prepare_overlay()
        if made:
            logger.log(23, f"Bar singers: {made} song line files put in {singers.folder()} (Mod Organizer's overwrite "
                           f"folder); start the game after the server, or restart it once")
    except OSError as e:
        logger.warning(f"Bar singers: the song line files could not be put in the overwrite folder: {e}")
    last = singers.last_on_stage()
    written = singers.restore_stage()
    if written:
        logger.log(23, f"Bar singers: {singers.name_of(last) or last} was last on stage - their next song is back in the folder")
    _startup_instance = singers
    return singers
