"""Bar singer packs: a real artist's voice and songs for one generic settler.

A pack is a folder under the singers root (default <Mantella save folder>/singers):

    singers/
      elvis/
        singer.json   {"id": "elvis", "stage_name": "Elvis Presley", "gender": "M"}
        voice.mp3     the artist talking - an interview, stage patter (10-40 s)
        songs/        their songs, in any common sound format

`import` turns a flat folder of downloads into packs (files are grouped by the
artist name before " - " / "_-_", a file with "voice" in its name is the
speaking clip). `build` makes what the game and OmniVoice need, once:

  * the speaking voice -> <voices dir>/singer_<id>.wav (24 kHz mono, even
    loudness), and the name in data/tts_reference_manifest.txt, so Mantella's
    OmniVoice backend can clone it;
  * every song -> _built/<song>.fuz: the VOCAL only - Demucs takes the band
    out, a settlement has no band - in the game's voice format, with lip-sync
    made by FaceFX from that vocal and its lyrics (Whisper transcribes them),
    plus _built/songs.json with each song's title, length and lyrics. A song
    with no words (an instrumental) is marked and never sung.

A song's title (what settlers hear it called) comes from its file name. To
change one, edit "title" in <pack>/_built/songs.json and leave "source": a
built song is found again by its source file name and kept as it is, title
included, so renaming the song file makes the next build redo it. Two files
with the same title are two versions of one song (both built, one picked at
random each time the song comes round); a file identical to another is the
same download twice and is skipped.

Mantella's runtime lip tools stop after 30 s; a song is built here instead, and
in game only the finished .fuz is copied into place. Nothing a pack holds is
ever packaged with the mod: the audio is the user's own.

    singer_packs.bat import --from C:\\singervoices --singer elvis:M:"Elvis Presley" --singer peggy:F:"Peggy Lee"
    singer_packs.bat build

singer_packs.bat (Mantella's folder) runs this module with Mantella's own
Python from any folder; `python -m src.singer_packs` works only from the
Mantella folder with that environment ("No module named 'src'" otherwise).
A build needs Demucs in its own environment and the FaceFX tools from the
Mantella mod; `build` says which is missing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import wave

AUDIO_EXT = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus"}
VOICE_SECONDS_MAX = 40.0
SONG_RATE = 44100
REF_RATE = 24000
MIN_LYRIC_WORDS = 12          # fewer than this in a song = an instrumental
MIX = "vocals"                # what a built song holds; a pack built from another mix is redone
# The other half of the split, kept since plugin v6: Singing Settler's Active Speakers
# play it while the singer sings the vocal. A little under the voice.
BACKING_LUFS = -21
PLACEHOLDER_LIP = pathlib.Path(__file__).resolve().parents[1] / "data" / "Fallout4" / "placeholder" / "placeholder.lip"
# Where a build's tools are looked for when no flag and no remembered setting
# says: the FaceFX tools come from the Mantella mod folder named in config.ini
# (mod_tools_folder); these are the last resort, one machine's layout.
DEFAULT_TOOLS = ""
DEFAULT_VOICES = ""
# Demucs runs from ITS OWN Python environment: PyTorch installed next to Mantella
# makes faster-whisper's ctranslate2 import it, and it fails to load after
# ctranslate2's CUDA libraries (WinError 1114) - Mantella's speech input with it.
DEFAULT_DEMUCS_PYTHON = ""
DEMUCS_PYTHON = DEFAULT_DEMUCS_PYTHON
SETTINGS_FILE = "settings.json"     # in the singers root: the build paths last used
MANIFEST = pathlib.Path(__file__).resolve().parents[1] / "data" / "tts_reference_manifest.txt"


def documents_folder() -> pathlib.Path:
    """Windows' own Documents location - moved to OneDrive or another drive, it is not
    <home>/Documents. The same registry value utils.get_my_games_directory reads."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
            return pathlib.Path(winreg.QueryValueEx(k, "Personal")[0])
    except (ImportError, OSError):
        return pathlib.Path.home() / "Documents"


def default_root() -> pathlib.Path:
    return documents_folder() / "My Games" / "Mantella" / "singers"


def mod_tools_folder(config_ini: pathlib.Path | None = None) -> pathlib.Path | None:
    """<Mantella mod folder>/Sound/Voice/Processing, the mod folder as config.ini names
    it (fallout4vr_mod_folder, else fallout4_mod_folder); None when neither exists."""
    if config_ini is None:
        # a server inside a list: the list's own Mantella mod (src/voice_folders.py)
        from src import voice_folders
        listed = voice_folders.list_mantella_mod()
        if listed and (pathlib.Path(listed) / "Sound" / "Voice" / "Processing").is_dir():
            return pathlib.Path(listed) / "Sound" / "Voice" / "Processing"
        # the stored settings of the Mantella folder (a config.ini there is read while nothing is stored yet)
        from src.config import settings_store
        folder = documents_folder() / "My Games" / "Mantella"
        for key in ("fallout4vr_mod_folder", "fallout4_mod_folder"):
            mod = settings_store.read_value(folder, key)
            if mod and (pathlib.Path(mod) / "Sound" / "Voice" / "Processing").is_dir():
                return pathlib.Path(mod) / "Sound" / "Voice" / "Processing"
        return None
    ini = config_ini
    try:
        lines = ini.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    values = {}
    for line in lines:
        if "=" in line and not line.lstrip().startswith((";", "#")):
            k, _, v = line.partition("=")
            values[k.strip().lower()] = v.strip()
    for key in ("fallout4vr_mod_folder", "fallout4_mod_folder"):
        folder = values.get(key)
        if folder and (pathlib.Path(folder) / "Sound" / "Voice" / "Processing").is_dir():
            return pathlib.Path(folder) / "Sound" / "Voice" / "Processing"
    return None


def load_settings(root: pathlib.Path) -> dict:
    try:
        return json.loads((root / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(root: pathlib.Path, settings: dict):
    root.mkdir(parents=True, exist_ok=True)
    (root / SETTINGS_FILE).write_text(json.dumps(settings, indent=2), encoding="utf-8")


def resolve_build_paths(root: pathlib.Path, tools=None, voices=None, demucs_python=None,
                        config_ini: pathlib.Path | None = None) -> dict:
    """The three paths a build needs: a flag given now, else what the last build used
    (settings.json in the singers root), else what can be found on this machine.
    Not every machine has them in the same place."""
    saved = load_settings(root)
    tools = tools or saved.get("tools") or (mod_tools_folder(config_ini) and str(mod_tools_folder(config_ini))) \
        or (DEFAULT_TOOLS if DEFAULT_TOOLS and pathlib.Path(DEFAULT_TOOLS).is_dir() else "")
    voices = voices or saved.get("voices") or (DEFAULT_VOICES if DEFAULT_VOICES and pathlib.Path(DEFAULT_VOICES).is_dir() else "")
    demucs = demucs_python or saved.get("demucs_python") \
        or (DEFAULT_DEMUCS_PYTHON if DEFAULT_DEMUCS_PYTHON and pathlib.Path(DEFAULT_DEMUCS_PYTHON).exists() else "")
    return {"tools": tools or "", "voices": voices or "", "demucs_python": demucs or ""}


# --- names -----------------------------------------------------------------------

def artist_of(filename: str) -> str:
    """ "Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3" -> "elvis presley"."""
    stem = pathlib.Path(filename).stem.replace("_", " ")
    return re.split(r"\s+-\s+", stem, maxsplit=1)[0].strip().lower() if " - " in stem else ""


def song_title(filename: str) -> str:
    """ "Elvis_Presley_-_Love_Me_Tender_(mp3.pm) (1).mp3" -> "Love Me Tender"."""
    stem = pathlib.Path(filename).stem.replace("_", " ")
    stem = re.split(r"\s+-\s+", stem, maxsplit=1)[-1]
    stem = re.sub(r"\((?:mp3\.pm|\d+)\)", "", stem)          # site tag, " (1)" copy marker
    return re.sub(r"\s+", " ", stem).strip(" -")


def song_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


# --- import ----------------------------------------------------------------------

def import_flat(src: pathlib.Path, root: pathlib.Path, singers: dict[str, tuple[str, str]], log=print) -> list[pathlib.Path]:
    """singers: pack id -> (gender "M"/"F", stage name). A file belongs to the pack
    whose stage name (or id) its artist part / voice-clip name starts with."""
    made = []
    files = [f for f in sorted(src.iterdir()) if f.suffix.lower() in AUDIO_EXT]
    for pid, (gender, stage) in singers.items():
        keys = {slug(stage), slug(pid), slug(stage.split()[0])}
        pack = root / pid
        (pack / "songs").mkdir(parents=True, exist_ok=True)
        voice, wanted = None, set()
        for f in files:
            artist = slug(artist_of(f.name))
            name = slug(f.stem)
            if "voice" in f.stem.lower() and any(name.startswith(k) for k in keys) and not artist:
                voice = f
            elif artist and any(artist.startswith(k) or k.startswith(artist) for k in keys):
                if "instrumental" in f.stem.lower():
                    log(f"{pid}: {f.name} is an instrumental - not imported")
                    continue
                shutil.copy2(f, pack / "songs" / f.name)
                wanted.add(f.name)
        # the pack mirrors the folder: a song deleted there goes here too
        for old in (pack / "songs").iterdir():
            if old.name not in wanted:
                old.unlink()
        if voice:
            shutil.copy2(voice, pack / ("voice" + voice.suffix.lower()))
        # anything else the user wrote in singer.json (an "act" line) is kept
        meta_file = pack / "singer.json"
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        except ValueError:
            meta = {}
        meta.update({"id": pid, "stage_name": stage, "gender": gender.upper()})
        meta_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        log(f"{pid}: voice {'yes' if voice else 'MISSING'}, {len(list((pack / 'songs').iterdir()))} song files")
        made.append(pack)
    return made


# --- building ----------------------------------------------------------------------

def separation_available(demucs_python=None) -> bool:
    """Whether the vocal can be taken out of a song on this PC. The singer sings the vocal and the speakers
    play the band: without the split there is no act, so a build does not start without it. Demucs, in a
    Python of its own, does the split - the one part of a build that has to be installed (the Bar Singers
    page installs it: src/singer_tools.py)."""
    python = DEMUCS_PYTHON if demucs_python is None else demucs_python
    return bool(python) and pathlib.Path(python).exists()


def _convert(source, target, rate: int, channels: int = 1, filters: str = "", max_seconds=None) -> bool:
    """Any sound file to 16-bit sound at this rate, in this process (src/audio_tools.py). False when the
    source is not sound."""
    from src import audio_tools
    try:
        audio_tools.convert(source, target, rate, channels, filters, max_seconds)
    except audio_tools.NotSound:
        return False
    return pathlib.Path(target).exists()


def _run(cmd: list, **kw) -> subprocess.CompletedProcess:
    # utf-8 with replacement: Demucs' progress bar is not in the console code page
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def seconds_of(wav_path) -> float:
    with wave.open(str(wav_path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def build_voice(pack: pathlib.Path, voices_dir: pathlib.Path, log=print) -> str | None:
    """voice.* -> <voices>/singer_<id>.wav, 24 kHz mono, loudness evened, at most 40 s."""
    meta = json.loads((pack / "singer.json").read_text(encoding="utf-8"))
    src = next((f for f in pack.iterdir() if f.stem.lower() == "voice" and f.suffix.lower() in AUDIO_EXT), None)
    if not src:
        log(f"{meta['id']}: no voice clip")
        return None
    name = f"singer_{meta['id']}"
    voices_dir.mkdir(parents=True, exist_ok=True)
    out = voices_dir / f"{name}.wav"
    if not _convert(src, out, REF_RATE, 1, "loudnorm=I=-20:TP=-2:LRA=9", VOICE_SECONDS_MAX):
        log(f"{meta['id']}: voice clip could not be converted")
        return None
    log(f"{meta['id']}: voice -> {out} ({seconds_of(out):.1f}s)")
    return name


def add_to_manifest(names: list[str], manifest: pathlib.Path = MANIFEST) -> list[str]:
    have = [l.strip() for l in manifest.read_text(encoding="utf-8").splitlines() if l.strip()] if manifest.exists() else []
    new = [n for n in names if n not in have]
    if new:
        manifest.write_text("\n".join(have + new) + "\n", encoding="utf-8")
    return new


def transcribe(wav_path, model_cache: dict) -> str:
    if "model" not in model_cache:
        from faster_whisper import WhisperModel
        try:
            model_cache["model"] = WhisperModel("small", device="cuda", compute_type="float16")
        except Exception:
            model_cache["model"] = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _info = model_cache["model"].transcribe(str(wav_path), language="en", vad_filter=True)
    text = " ".join(s.text.strip() for s in segs)
    if len(re.findall(r"[A-Za-z']+", text)) < MIN_LYRIC_WORDS:
        # the speech detector drops a voice singing over a loud band (Peggy Lee's
        # "Someone Else Is Taking My Place" came back with 5 words): again without it
        segs, _info = model_cache["model"].transcribe(str(wav_path), language="en", vad_filter=False)
        text = " ".join(s.text.strip() for s in segs)
    return text


def separate_vocals(src: pathlib.Path, tmp: pathlib.Path) -> pathlib.Path | None:
    """The song's vocal track (Demucs htdemucs, vocals / no-vocals split)."""
    stereo = tmp / "stereo.wav"
    if not _convert(src, stereo, 44100, 2):
        return None
    _run([DEMUCS_PYTHON, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(tmp / "sep"), str(stereo)])
    vocals = tmp / "sep" / "htdemucs" / "stereo" / "vocals.wav"
    return vocals if vocals.exists() else None


def backing_stem(tmp: pathlib.Path) -> pathlib.Path | None:
    """The other half of separate_vocals' split: the band without the voice."""
    stem = tmp / "sep" / "htdemucs" / "stereo" / "no_vocals.wav"
    return stem if stem.exists() else None


def make_backing(source: pathlib.Path, built: pathlib.Path, sid: str, tools: pathlib.Path, offset_ms: int = 0,
                 log=print) -> str | None:
    """The song's backing as <sid>_backing.fuz, for the speakers' lines. `source` is
    Demucs' no-vocals stem, or the copy of it a first build kept (<sid>_backing.flac,
    mono, untouched timing) - from that copy a new offset costs seconds, not a new
    split. offset_ms: positive = the band starts that much later, negative = earlier
    (the speaker's line and the singer's are started by different parts of the game)."""
    built.mkdir(parents=True, exist_ok=True)
    keep = built / f"{sid}_backing.flac"
    if source.resolve() != keep.resolve():
        if not _convert(source, keep, SONG_RATE, 1):
            log(f"    {sid}: the backing could not be kept")
            return None
    chain = []
    if offset_ms < 0:
        chain.append(f"atrim=start={-offset_ms / 1000:.3f},asetpts=PTS-STARTPTS")
    chain.append(f"loudnorm=I={BACKING_LUFS}:TP=-2:LRA=11")
    if offset_ms > 0:
        chain.append(f"adelay={int(offset_ms)}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        wav, xwm = tmp / "backing.wav", tmp / "backing.xwm"
        if not _convert(keep, wav, SONG_RATE, 1, ",".join(chain)):
            log(f"    {sid}: the backing could not be decoded")
            return None
        _run([str(tools / "xWMAEncode.exe"), str(wav), str(xwm)], timeout=600)
        fuz = built / f"{sid}_backing.fuz"
        # a speaker has no mouth: the placeholder lip every Mantella line starts from
        _run([str(tools / "fuz_extractor.exe"), "-c", str(fuz), str(PLACEHOLDER_LIP), str(xwm)], timeout=600)
        return fuz.name if fuz.exists() else None


def sha1_of(path: pathlib.Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def unique_id(base: str, used: set) -> str:
    """ "lovemetender" twice -> "lovemetender", "lovemetender2": two titles that differ
    only in spacing or punctuation must not write the same .fuz."""
    sid, n = base or "song", 2
    while sid in used:
        sid, n = f"{base}{n}", n + 1
    return sid


def build_song(src: pathlib.Path, built: pathlib.Path, tools: pathlib.Path, model_cache: dict, log=print,
               used: set | None = None, backing_offset_ms: int = 0) -> dict | None:
    title = song_title(src.name)
    sid = unique_id(slug(title) or slug(src.stem), used if used is not None else set())
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        vocals = separate_vocals(src, tmp)
        if vocals is None:
            log(f"    {src.name}: the vocal could not be separated - skipped")
            return None
        wav = tmp / "song.wav"
        # mono, voice-line rate, loudness evened: a separated vocal is quieter than the mix
        if not _convert(vocals, wav, SONG_RATE, 1, "loudnorm=I=-18:TP=-2:LRA=11"):
            log(f"    {src.name}: could not decode")
            return None
        duration = seconds_of(wav)
        lyrics = transcribe(wav, model_cache)
        words = len(re.findall(r"[A-Za-z']+", lyrics))
        instrumental = words < MIN_LYRIC_WORDS or "instrumental" in title.lower()
        lip = tmp / "song.lip"
        # FaceFX: mouth shapes from the song and its words (the line text of a normal voice line)
        text = re.sub(r'["\r\n]+', " ", lyrics) or "la la la"
        _run([str(tools / "FaceFXWrapper.exe"), "Fallout4", "USEnglish", str(tools / "FonixData.cdf"),
              str(wav), str(tmp / "song_r.wav"), str(lip), text], cwd=str(tools), timeout=600)
        if not lip.exists():
            log(f"    {src.name}: no lip-sync made - skipped")
            return None
        xwm = tmp / "song.xwm"
        _run([str(tools / "xWMAEncode.exe"), str(wav), str(xwm)], timeout=600)
        built.mkdir(parents=True, exist_ok=True)
        fuz = built / f"{sid}.fuz"
        _run([str(tools / "fuz_extractor.exe"), "-c", str(fuz), str(lip), str(xwm)], timeout=600)
        if not fuz.exists():
            log(f"    {src.name}: no .fuz made - skipped")
            return None
        stem = backing_stem(tmp)
        backing = make_backing(stem, built, sid, tools, backing_offset_ms, log) if stem and not instrumental else None
    log(f"    {title}: {duration:.0f}s, {words} words{' (instrumental - not sung)' if instrumental else ''}"
        f"{'' if backing or instrumental else ' - NO backing made'}")
    out = {"id": sid, "title": title, "file": fuz.name, "duration": round(duration, 2), "lyrics": lyrics,
           "instrumental": instrumental, "source": src.name, "mix": MIX}
    if backing:
        out.update({"backing": backing, "backing_offset_ms": int(backing_offset_ms)})
    return out


def add_backing(src: pathlib.Path, song: dict, built: pathlib.Path, tools: pathlib.Path, offset_ms: int,
                log=print) -> bool:
    """The backing for a song built before backings were kept, or again at a new
    offset. From the kept copy when there is one; else the song is split again."""
    keep = built / f"{song['id']}_backing.flac"
    had = keep.exists()
    if had:
        name = make_backing(keep, built, song["id"], tools, offset_ms, log)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            name = None
            if separate_vocals(src, tmp) is not None and backing_stem(tmp):
                name = make_backing(backing_stem(tmp), built, song["id"], tools, offset_ms, log)
    if not name:
        log(f"    {song.get('title', song['id'])}: no backing made")
        return False
    song.update({"backing": name, "backing_offset_ms": int(offset_ms)})
    log(f"    {song.get('title', song['id'])}: backing {'re-timed' if had else 'made'} ({offset_ms:+d} ms)")
    return True


PREVIOUS = "songs.json.previous"      # the list of built songs as it was before the latest build


def write_songs(built: pathlib.Path, out: dict) -> None:
    """The pack's list of built songs, written whole or not at all: the game reads it at any moment."""
    built.mkdir(parents=True, exist_ok=True)
    fresh = built / "songs.json.writing"
    fresh.write_text(json.dumps(out, indent=2), encoding="utf-8")
    os.replace(fresh, built / "songs.json")


def go_back(pack: pathlib.Path) -> bool:
    """The list of built songs as it was before the latest build, and that build's list kept in its place
    (so going back twice is going forward again). A built song is never deleted, so the files of either
    list are there. False when there is no earlier list."""
    built = pathlib.Path(pack) / "_built"
    now, before = built / "songs.json", built / PREVIOUS
    if not before.is_file():
        return False
    earlier = before.read_bytes()
    if now.is_file():
        os.replace(now, before)
    else:
        before.unlink()
    fresh = built / "songs.json.writing"
    fresh.write_bytes(earlier)
    os.replace(fresh, now)
    return True


def build_pack(pack: pathlib.Path, voices_dir: pathlib.Path, tools: pathlib.Path, model_cache: dict,
               log=print, backing_offset_ms: int = 0, before_song=None, after_song=None) -> dict:
    """before_song(file name): called before each song that needs building - it may wait (a conversation is
    running) or raise to stop the build; what was built so far is kept and listed. after_song(file name,
    the built song or None)."""
    meta = json.loads((pack / "singer.json").read_text(encoding="utf-8"))
    log(f"== {meta['id']} ({meta.get('stage_name', '')}, {meta.get('gender', '?')})")
    voice = build_voice(pack, voices_dir, log)
    built = pack / "_built"
    prior = {}
    if (built / "songs.json").exists():
        prior = {s["source"]: s for s in json.loads((built / "songs.json").read_text(encoding="utf-8"))["songs"]}
    # The same recording twice (a second download, a "(1)" copy) is one song.
    # Two different recordings of one title are VERSIONS and both are built:
    # the singer picks one each time the song comes round, so it does not
    # always sound the same.
    songs, seen = [], {}                          # sha1 of the source -> file name
    sources = [s for s in sorted((pack / "songs").iterdir()) if s.suffix.lower() in AUDIO_EXT]
    to_build = []
    for src in sources:
        digest = sha1_of(src)
        if digest in seen:
            log(f"    {src.name}: identical to {seen[digest]} - skipped")
            continue
        seen[digest] = src.name
        old = prior.get(src.name)
        if old and (built / old["file"]).exists() and not old["instrumental"] and old.get("mix") == MIX:
            old.setdefault("sha1", digest)
            songs.append(old)                     # built before: kept, not redone (an instrumental is looked at again)
            # ... but its backing is made when it has none yet, or was timed differently
            if (not old.get("backing") or not (built / old["backing"]).exists()
                    or int(old.get("backing_offset_ms", 0)) != int(backing_offset_ms)):
                add_backing(src, old, built, tools, int(backing_offset_ms), log)
            continue
        to_build.append((src, digest))
    out = {"id": meta["id"], "stage_name": meta.get("stage_name", meta["id"]), "gender": meta.get("gender", ""),
           "voice": voice, "songs": songs}
    # the list as it was before this build is kept beside the new one (go_back)
    if (built / "songs.json").exists():
        shutil.copy2(built / "songs.json", built / PREVIOUS)
    # kept songs hold their file names first; a new song never overwrites one
    used = {s["id"] for s in songs}
    try:
        for src, digest in to_build:
            if before_song:
                before_song(src.name)
            s = build_song(src, built, tools, model_cache, log, used, int(backing_offset_ms))
            if s:
                if prior.get(src.name, {}).get("title"):
                    s["title"] = prior[src.name]["title"]     # edited on the /singers page: a rebuild keeps it
                s["sha1"] = digest
                songs.append(s)
                used.add(s["id"])
                # listed as soon as it is built: a build that stops here has lost nothing
                write_songs(built, out)
            if after_song:
                after_song(src.name, s)
    finally:
        write_songs(built, out)
    sung = [s for s in songs if not s["instrumental"]]
    log(f"   {len(sung)} songs to sing, {len(songs) - len(sung)} instrumental")
    return out


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import", help="a flat folder of downloads -> packs")
    i.add_argument("--from", dest="src", required=True)
    i.add_argument("--root", default=str(default_root()))
    i.add_argument("--singer", action="append", default=[], required=True,
                   help='id:M|F:"Stage Name", repeatable')
    b = sub.add_parser("build", help="voice references + song files for every pack")
    b.add_argument("--root", default=str(default_root()))
    b.add_argument("--voices", default=None, help="OmniVoice's voices folder (remembered)")
    b.add_argument("--tools", default=None,
                   help="folder with FaceFXWrapper, xWMAEncode, fuz_extractor (the Mantella mod's "
                        "Sound\\Voice\\Processing; found from the mod folder set on the Setup page; remembered)")
    b.add_argument("--pack", action="append", default=[], help="only these pack ids")
    b.add_argument("--backing-offset-ms", type=int, default=None,
                   help="start the band this much later (negative: earlier) than the voice, when the speakers "
                        "sit off the singer in game (remembered; only the backing files are redone)")
    b.add_argument("--demucs-python", default=None,
                   help="python.exe of the environment Demucs is installed in, never Mantella's own (remembered)")
    return p.parse_args(argv)


def missing_tools(paths: dict) -> list[str]:
    """What a build needs and cannot find, each with how to say where it is. The
    flags are remembered, so they are typed once."""
    out = []
    # Sound is converted in this process: there is no ffmpeg to install. The vocal separator is the one thing
    # that is installed, and a build does not start without it (see separation_available).
    if not separation_available(paths["demucs_python"]):
        out.append(f"The vocal separator is not installed (Demucs' Python: {paths['demucs_python'] or 'not set'}) - "
                   f"install the singer tools on the Bar Singers page, or give --demucs-python <python.exe of a "
                   f"separate environment with `pip install demucs`, never Mantella's own>")
    if not paths["voices"] or not pathlib.Path(paths["voices"]).is_dir():
        out.append(f"OmniVoice's voices folder: {paths['voices'] or 'not set'} - give --voices <the folder the "
                   f"OmniVoice server reads its reference .wav files from>")
    tools = pathlib.Path(paths["tools"] or ".")
    for exe in ("FaceFXWrapper.exe", "xWMAEncode.exe", "fuz_extractor.exe"):
        if not paths["tools"] or not (tools / exe).exists():
            out.append(f"{exe}: not in {paths['tools'] or 'any known folder'} - give --tools <the Mantella mod's "
                       f"Sound\\Voice\\Processing folder> (found on its own once the Setup page has the mod folder)")
            break
    return out


def parse_singer_arg(s: str) -> tuple[str, str, str]:
    """--singer id:M|F:"Stage Name" -> (id, gender, stage name). A missing or
    wrong gender is an error: 'durante:"Jimmy Durante"' once read the stage
    name as the gender without a word."""
    parts = s.split(":", 2)
    pid = parts[0].strip()
    gender = parts[1].strip().upper() if len(parts) > 1 else ""
    stage = parts[2].strip().strip('"') if len(parts) > 2 else ""
    if not pid.isalnum():
        raise ValueError(f'--singer {s}: the id must be letters and digits only, e.g. elvis:M:"Elvis Presley"')
    if gender not in ("M", "F"):
        raise ValueError(f'--singer {s}: the second part must be M or F, e.g. {pid}:M:"{stage or parts[-1].strip(chr(34))}"')
    return pid, gender, stage or pid


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    root = pathlib.Path(args.root)
    if args.cmd == "build":
        paths = resolve_build_paths(root, args.tools, args.voices, args.demucs_python)
        problems = missing_tools(paths)
        if problems:
            print("Cannot build:\n  " + "\n  ".join(problems)
                  + f"\nFlags given once are remembered in {root / SETTINGS_FILE}.")
            return 2
        saved = load_settings(root)
        if args.backing_offset_ms is None:
            args.backing_offset_ms = int(saved.get("backing_offset_ms", 0) or 0)
        save_settings(root, {**saved, **paths, "backing_offset_ms": args.backing_offset_ms})
        args.tools, args.voices, args.demucs_python = paths["tools"], paths["voices"], paths["demucs_python"]
    if args.cmd == "import":
        singers = {}
        for s in args.singer:
            try:
                pid, gender, stage = parse_singer_arg(s)
            except ValueError as e:
                print(f"Cannot import: {e}")
                return 2
            singers[pid] = (gender, stage)
        import_flat(pathlib.Path(args.src), root, singers)
        return 0
    global DEMUCS_PYTHON
    DEMUCS_PYTHON = args.demucs_python
    cache, voices = {}, []
    for pack in sorted(p for p in root.iterdir() if (p / "singer.json").exists()):
        if args.pack and pack.name not in args.pack:
            continue
        out = build_pack(pack, pathlib.Path(args.voices), pathlib.Path(args.tools), cache,
                         backing_offset_ms=args.backing_offset_ms)
        if out["voice"]:
            voices.append(out["voice"])
    new = add_to_manifest(voices)
    if new:
        print(f"manifest: added {new} (restart the Mantella server to use them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
