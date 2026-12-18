"""Making a bar singer's pack without touching a file by hand.

A pack is a folder the builder and the game read (src/singer_packs.py):

    singers/<id>/singer.json      who they are
    singers/<id>/voice.<ext>      a recording of them talking
    singers/<id>/songs/<file>     their songs

It was made by hand: folders created, files copied in under the right names, a JSON file written. Everything
here leaves a pack in exactly that state, from a page - a name, uploaded recordings - and in a way that can be
repeated and undone:

  * nothing is overwritten: a file that is replaced or removed is moved aside (singers_removed/, beside the
    singers folder), never deleted, and can be put back;
  * every file is written whole or not at all (a temporary file, then a rename);
  * every action is added to a journal (singers/_journal.jsonl): what, when, and the fingerprint of the bytes.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

import src.utils as utils
from src.singer_packs import AUDIO_EXT, slug

logger = utils.get_logger()

JOURNAL = "_journal.jsonl"
REMOVED = "singers_removed"         # beside the singers folder: nothing in it is read as a pack
GENDERS = {"female": "F", "f": "F", "male": "M", "m": "M"}
MIN_VOICE_SECONDS = 5.0
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


def _now() -> float:
    return time.time()


def fingerprint(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()        # the same fingerprint the builder gives a song file


def _write_whole(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(path.name + ".writing")
    fresh.write_bytes(data)
    os.replace(fresh, path)


def _journal(root: Path, action: str, **what) -> None:
    line = json.dumps({"at": round(_now(), 3), "action": action, **what}, ensure_ascii=False)
    root.mkdir(parents=True, exist_ok=True)
    with open(root / JOURNAL, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def journal(root) -> list[dict]:
    """Everything done to the packs through here, oldest first."""
    try:
        lines = (Path(root) / JOURNAL).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def removed_folder(root) -> Path:
    return Path(root).parent / REMOVED


def _aside(root: Path, pid: str, path: Path, why: str) -> Path:
    """Moves a file or folder out of the pack, to where it can be fetched back from."""
    target = removed_folder(root) / pid / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(_now()))}-{why}" / path.name
    n = 2
    while target.exists():
        target = target.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(path, target)
    return target


def _pack(root, pid: str) -> Path | None:
    """The pack's folder; None for a name that is not a pack made of plain letters and digits."""
    if not pid or pid != slug(pid):
        return None
    pack = Path(root) / pid
    return pack if (pack / "singer.json").is_file() else None


def _meta(pack: Path) -> dict:
    try:
        meta = json.loads((pack / "singer.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) else {}


def _sound_seconds(data: bytes) -> float:
    """How long the recording is; ValueError (in words for the page) when it is not sound."""
    from src import voice_library
    return voice_library.decode(data).size / voice_library.RATE


def _safe_name(text: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text or "")
    return re.sub(r"\s+", " ", text).strip(" .")[:80]


# --- a singer --------------------------------------------------------------------------------

def new_singer(root, stage_name: str, gender: str) -> tuple[str, str]:
    """Starts a pack: its folder, its songs folder and its singer.json. (the pack's id, why it was not made)."""
    root = Path(root)
    stage_name = " ".join((stage_name or "").split())
    base = slug(stage_name)
    if not base:
        return "", "Give the singer a name."
    sex = GENDERS.get((gender or "").strip().lower())
    if not sex:
        return "", "Say whether the singer is male or female: a settler of the same gender takes the part."
    pid, n = base, 2
    while (root / pid).exists():
        if _meta(root / pid).get("stage_name", "").lower() == stage_name.lower():
            return "", f"There is a singer called {stage_name} already."
        pid, n = f"{base}{n}", n + 1
    (root / pid / "songs").mkdir(parents=True)
    _write_whole(root / pid / "singer.json",
                 json.dumps({"id": pid, "stage_name": stage_name, "gender": sex}, indent=2).encode("utf-8"))
    _journal(root, "new singer", singer=pid, stage_name=stage_name, gender=sex)
    return pid, ""


def set_voice(root, pid: str, data: bytes, filename: str) -> str:
    """The recording of the singer talking, as voice.<ext>. One before it is moved aside. The fault, or ""."""
    root, pack = Path(root), _pack(root, pid)
    if pack is None:
        return "There is no such singer."
    extension = Path(filename or "").suffix.lower()
    if extension not in AUDIO_EXT:
        return f"A recording is one of these kinds of file: {', '.join(sorted(AUDIO_EXT))}."
    if not data or len(data) > MAX_UPLOAD_BYTES:
        return "Choose a recording to upload." if not data else "That file is too large for a voice recording."
    try:
        seconds = _sound_seconds(data)
    except ValueError as e:
        return f"Not stored: {e}."
    if seconds < MIN_VOICE_SECONDS:
        return f"That recording is {seconds:.0f} seconds. A voice needs at least {MIN_VOICE_SECONDS:.0f} seconds of them talking."
    for old in [f for f in pack.iterdir() if f.is_file() and f.stem.lower() == "voice"]:
        _aside(root, pid, old, "voice replaced")
    _write_whole(pack / f"voice{extension}", data)
    _journal(root, "voice", singer=pid, file=f"voice{extension}", sha1=fingerprint(data), seconds=round(seconds, 1))
    return ""


def songs(root, pid: str) -> list[dict]:
    """The pack's song files as they stand: name, title (what settlers hear it called) and fingerprint."""
    from src.singer_packs import sha1_of, song_title
    pack = _pack(root, pid)
    folder = pack / "songs" if pack else None
    if folder is None or not folder.is_dir():
        return []
    return [{"file": f.name, "title": song_title(f.name), "sha1": sha1_of(f)}
            for f in sorted(folder.iterdir()) if f.is_file() and f.suffix.lower() in AUDIO_EXT]


def add_song(root, pid: str, data: bytes, filename: str, title: str = "") -> tuple[str, str]:
    """A song file into the pack's songs folder, named for its title. (the file's name there, the fault).
    The same recording twice is one song; another recording of a title is a second version of it, as the
    builder treats them."""
    from src.singer_packs import song_title
    root, pack = Path(root), _pack(root, pid)
    if pack is None:
        return "", "There is no such singer."
    extension = Path(filename or "").suffix.lower()
    if extension not in AUDIO_EXT:
        return "", f"{filename or 'That file'}: a song is one of these kinds of file: {', '.join(sorted(AUDIO_EXT))}."
    if not data or len(data) > MAX_UPLOAD_BYTES:
        return "", f"{filename}: empty." if not data else f"{filename}: too large to be one song."
    digest = fingerprint(data)
    for song in songs(root, pid):
        if song["sha1"] == digest:
            return "", f"{filename}: this recording is in the pack already, as {song['title']}."
    try:
        _sound_seconds(data)
    except ValueError as e:
        return "", f"{filename}: not stored: {e}."
    name = _safe_name(title) or _safe_name(song_title(filename)) or "Song"
    target, n = pack / "songs" / f"{name}{extension}", 2
    while target.exists():                          # a file is never written over: " (2)" is a version of the title
        target, n = pack / "songs" / f"{name} ({n}){extension}", n + 1
    _write_whole(target, data)
    _journal(root, "song added", singer=pid, file=target.name, sha1=digest)
    return target.name, ""


def remove_song(root, pid: str, file_name: str) -> bool:
    """Takes a song out of the pack: its file is moved aside, and the next build no longer lists it."""
    root, pack = Path(root), _pack(root, pid)
    path = pack / "songs" / Path(file_name).name if pack else None
    if path is None or not path.is_file():
        return False
    kept = _aside(root, pid, path, "song removed")
    _journal(root, "song removed", singer=pid, file=path.name, kept_as=str(kept.relative_to(removed_folder(root))))
    return True


def remove_singer(root, pid: str) -> bool:
    """Takes a singer away: the whole pack is moved aside, built songs and all, and can be put back."""
    root, pack = Path(root), _pack(root, pid)
    if pack is None:
        return False
    kept = _aside(root, pid, pack, "singer removed")
    _journal(root, "singer removed", singer=pid, kept_as=str(kept.relative_to(removed_folder(root))))
    return True


def removed(root) -> list[dict]:
    """What was moved aside and can be put back, newest first: singer, what, when, and where it is kept."""
    base = removed_folder(root)
    out = []
    for entry in journal(root):
        kept = entry.get("kept_as")
        if kept and (base / kept).exists():
            out.append({"singer": entry.get("singer", ""), "what": entry["action"], "file": entry.get("file", ""),
                        "at": entry["at"], "kept_as": kept})
    return sorted(out, key=lambda e: e["at"], reverse=True)


def put_back(root, kept_as: str) -> str:
    """Puts a removed song or singer back where it was. The fault, or ""."""
    root, base = Path(root), removed_folder(root)
    source = (base / kept_as).resolve()
    if base.resolve() not in source.parents or not source.exists():
        return "That is not something that was removed."
    entry = next((e for e in reversed(journal(root)) if e.get("kept_as") == kept_as), None)
    if entry is None:
        return "That is not something that was removed."
    pid = entry["singer"]
    if entry["action"] == "singer removed":
        target = root / pid
        if target.exists():
            return f"There is a singer {pid} again already."
    else:
        if _pack(root, pid) is None:
            return "Their singer is gone: put the singer back first."
        target = root / pid / "songs" / source.name
        if target.exists():
            return f"{source.name} is in the pack again already."
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, target)
    _journal(root, "put back", singer=pid, file=entry.get("file", ""), was=entry["action"])
    return ""
