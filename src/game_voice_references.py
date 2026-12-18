"""OmniVoice reference clips built from the game's own voice lines.

OmniVoice clones the reference it is handed, and a 5 s clip of a shout
comes out as a witch. Real recordings of the actors cannot be shipped, but
every player owns the game's voice archives, so the reference for a game
voice type is built on the player's machine from `Fallout4 - Voices.ba2`
(and the DLC archives): the calm, complete lines, joined into ~16 s of
clean mono 24 kHz speech. Nothing is committed and nothing is packaged.

    python -m src.game_voice_references --data "<Fallout 4 VR>\\Data"
        --out D:\\OmniSkyrim\\voices --followers
    python -m src.game_voice_references --data ... --out ... --voice npcfcait

Through MO2 (--mo2 <MO2 folder> --profile <name>) the plugins and voice
archives come from the profile's enabled mods as the game sees them: for
every voice file, the archive of the LATER-loading plugin wins, so a higher
quality voice replacer (High-Fidelity Voices) is used where it is installed
and the Unofficial Patch's fixed lines still win over it. --mod-voices
<plugin> builds a reference for every voice type that plugin's archives
voice (Darlene.esm, 3DNPC_FO4.esp ...), named like the voice type, which is
the name Mantella's OmniVoice backend looks for first.

How a line is chosen
  * its text comes from the INFO record (NAM1 -> *_en.ILSTRINGS) and its
    scripted face archetype (TRDA -> AnimFaceArchetype* keyword) - angry,
    irritated, disgusted and in-pain lines are out, neutral/friendly/
    confident/concerned/somber first, untagged idle chatter next;
  * a full sentence (6-24 words), no shouting ("!"), no proper noun the
    server's Whisper transcription would stumble on;
  * 2-7 s long after decoding; one line per INFO record.

The sound is decoded and levelled in this process (src/audio_tools.py): no ffmpeg program is needed.
"""
from __future__ import annotations

import argparse
import dataclasses
import io
import os
import pathlib
import re
import struct
import sys
import tempfile
import wave
import zlib

NUL = bytes([0])
SAMPLE_RATE = 24000
TARGET_SECONDS = 16.0
MIN_CLIP_SECONDS = 2.0
MAX_CLIP_SECONDS = 7.0
GAP_SECONDS = 0.35
MAX_DECODES = 60

# (reference name = voice type, plugin the INFO records live in, voice archive)
FOLLOWER_VOICES = [
    ("npcfcait", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcfpiper", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcfcurie", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmnickvalentine", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmprestongarvey", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmpaladindanse", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmx6-88", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("robotmrhandy", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmhancock", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmmaccready", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmdeacon", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("npcmstrong", "Fallout4.esm", "Fallout4 - Voices.ba2"),
    ("dlc03maleoldlongfellow", "DLCCoast.esm", "DLCCoast - Voices_en.ba2"),
    ("dlc04npcmgage", "DLCNukaWorld.esm", "DLCNukaWorld - Voices_en.ba2"),
    ("dlc01robotcompanionfemaledefault", "DLCRobot.esm", "DLCRobot - Voices_en.ba2"),
    ("dlc01robotcompanionmaledefault", "DLCRobot.esm", "DLCRobot - Voices_en.ba2"),
]

# Face archetype -> preference. Missing = rejected.
EMOTION_RANK = {
    "Neutral": 1.0, "Friendly": 0.95, "Confident": 0.95, "Concerned": 0.9,
    "Somber": 0.9, "Thinking": 0.9, "none": 0.85, "Question": 0.8,
    "Grateful": 0.8, "Relieved": 0.8, "Apologetic": 0.75, "Worried": 0.7,
    "Happy": 0.7, "Impressed": 0.7, "Puzzled": 0.7, "Awed": 0.65,
    "Suspicious": 0.6, "Stern": 0.6, "Amused": 0.55, "Sarcastic": 0.5,
    "Flirting": 0.5, "Nervous": 0.5, "Surprised": 0.4, "Disbelief": 0.4,
}
# --lively: the calm ranking gave flat references (and a sad one for a character whose calm lines are
# mostly grief), since the clone copies the sample's mood. Warm and confident lines first, sad ones
# last; angry, irritated, disgusted and in-pain lines stay out, and "!" lines are still rejected.
LIVELY_RANK = {
    "Friendly": 1.0, "Confident": 1.0, "Amused": 0.95, "Happy": 0.95, "Sarcastic": 0.9,
    "Impressed": 0.85, "Grateful": 0.85, "Relieved": 0.8, "Neutral": 0.8, "Question": 0.75,
    "Puzzled": 0.75, "Awed": 0.7, "Flirting": 0.7, "Surprised": 0.65, "none": 0.65, "Thinking": 0.6,
    "Suspicious": 0.55, "Stern": 0.5, "Concerned": 0.45, "Apologetic": 0.4, "Disbelief": 0.4,
    "Nervous": 0.35, "Worried": 0.3, "Somber": 0.2,
}


@dataclasses.dataclass
class Ba2Entry:
    name: str
    offset: int
    packed: int
    unpacked: int
    archive: object = None      # which archive it came from, when several are read
    path: pathlib.Path | None = None    # a loose file in a mod's folder, read as it is


AUDIO = (".fuz", ".xwm", ".wav")


def entry_bytes(entry: Ba2Entry, handles: dict) -> bytes:
    """A voice file's bytes, loose or from its archive (handles: the archives opened so far, kept open)."""
    if entry.path is not None:
        return entry.path.read_bytes()
    fh = handles.get(entry.archive) or handles.setdefault(entry.archive, io.open(entry.archive, "rb"))
    return ba2_read(fh, entry)


@dataclasses.dataclass
class Line:
    formid: int
    index: int
    text: str
    emotion: str
    entry: Ba2Entry | None
    duration: float | None = None
    wav: pathlib.Path | None = None


# --- archive -------------------------------------------------------------------

def ba2_index(fh) -> list[Ba2Entry]:
    """The file table of a general (GNRL) BA2. Other kinds -> []."""
    head = fh.read(24)
    if len(head) < 24 or head[:4] != b"BTDX":
        return []
    kind = struct.unpack_from("<4s", head, 8)[0]
    if kind != b"GNRL":
        return []
    count, name_off = struct.unpack_from("<IQ", head, 12)
    raw = []
    for _ in range(count):
        e = fh.read(36)
        (_nh, _ext, _dh, _unk, off, packed, unpacked, _align) = struct.unpack("<IIIIQIII", e)
        raw.append((off, packed, unpacked))
    fh.seek(name_off)
    out = []
    for off, packed, unpacked in raw:
        n = struct.unpack("<H", fh.read(2))[0]
        out.append(Ba2Entry(fh.read(n).decode("utf-8", "replace"), off, packed, unpacked))
    return out


def ba2_read(fh, entry: Ba2Entry) -> bytes:
    fh.seek(entry.offset)
    blob = fh.read(entry.packed if entry.packed else entry.unpacked)
    return zlib.decompress(blob) if entry.packed else blob


def voice_files(entries: list[Ba2Entry], voice_type: str, plugin: str | None = None) -> dict[tuple[int, int], Ba2Entry]:
    """(INFO formid, response index) -> entry, for sound\\voice\\*\\<voice_type>\\
    (or only sound\\voice\\<plugin>\\<voice_type>\\: a mod voicing a vanilla voice
    type names the files by ITS records). The first entry for a key wins."""
    key = ("\\" + plugin.lower() if plugin else "") + "\\" + voice_type.lower() + "\\"
    out = {}
    for e in entries:
        low = e.name.replace("/", "\\").lower()
        if key not in low or not low.endswith(AUDIO):     # a line's lip file sits beside it
            continue
        stem = low.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
        try:
            fid, idx = stem.split("_")
            out.setdefault((int(fid, 16), int(idx)), e)
        except ValueError:
            continue
    return out


def fuz_audio(blob: bytes) -> bytes:
    """FUZE = magic, version, lip size, lip data, then the xWMA RIFF."""
    if blob[:4] == b"FUZE":
        lip = struct.unpack_from("<I", blob, 8)[0]
        return blob[12 + lip:]
    return blob


# --- plugin records --------------------------------------------------------------

def parse_ilstrings(b: bytes) -> dict[int, str]:
    count, _size = struct.unpack_from("<II", b, 0)
    data = 8 + count * 8
    out = {}
    for i in range(count):
        sid, off = struct.unpack_from("<II", b, 8 + i * 8)
        ln = struct.unpack_from("<I", b, data + off)[0]
        # UTF-8, else Windows-1252 as for a plugin's own text: a mod's string table can hold a
        # one-byte non-breaking space or dash, which decoded as UTF-8 became U+FFFD
        out[sid] = plugin_text(b[data + off + 4:data + off + 4 + ln])
    return out


def _subrecords(data: bytes):
    i, n = 0, len(data)
    ext = None
    while i + 6 <= n:
        sig = data[i:i + 4]
        size = struct.unpack_from("<H", data, i + 4)[0]
        i += 6
        if sig == b"XXXX":
            ext = struct.unpack_from("<I", data, i)[0]
            i += size
            continue
        if ext is not None:
            size, ext = ext, None
        yield sig, data[i:i + size]
        i += size


def _records(buf: bytes, sigs: set[bytes]):
    """(sig, formid, body) for every top-level-or-nested record of the sigs."""
    i, end = 0, len(buf)
    while i + 24 <= end:
        sig = buf[i:i + 4]
        if sig == b"GRUP":
            i += 24
            continue
        size, flags, formid = struct.unpack_from("<III", buf, i + 4)
        if sig in sigs:
            body = buf[i + 24:i + 24 + size]
            if flags & 0x40000:
                try:
                    body = zlib.decompress(body[4:])
                except zlib.error:
                    body = b""
            yield sig, formid, body
        i += 24 + size


def plugin_master_count(esm: bytes) -> int:
    """How many masters the TES4 header names - which is also the load-order
    byte the plugin's OWN records carry inside the file (0 for a master)."""
    if esm[:4] != b"TES4":
        return 0
    size = struct.unpack_from("<I", esm, 4)[0]
    return sum(1 for s, _ in _subrecords(esm[24:24 + size]) if s == b"MAST")


def is_localized(esm: bytes) -> bool:
    """TES4 flag 0x80: text lives in string tables, NAM1 is a string id."""
    return esm[:4] == b"TES4" and bool(struct.unpack_from("<I", esm, 8)[0] & 0x80)


def plugin_text(d: bytes) -> str:
    """Text stored in a plugin that is not localized: UTF-8 when it is valid UTF-8, else Windows-1252,
    which is what the Creation Kit writes (a non-breaking space or a dash is one byte there)."""
    d = d.rstrip(NUL)
    try:
        return d.decode("utf-8")
    except UnicodeDecodeError:
        return d.decode("cp1252", "replace")


def info_responses(esm: bytes, wanted: set[int], localized: bool = True) -> dict[int, list[tuple[int, object]]]:
    """local id -> [(emotion keyword formid, NAM1 string id - or the text itself
    in a plugin that is not localized, as most mods are)] per response.

    Voice files are named by the record's LOCAL id (the load-order byte
    zeroed): DLCCoast's INFO 0101AEF9 is voiced as 0001AEF9_1.fuz. Only the
    plugin's own records are considered, never ones it overrides from a
    master, which share the low bytes."""
    own = plugin_master_count(esm)
    out = {}
    for _sig, full_id, body in _records(esm, {b"INFO"}):
        if full_id >> 24 != own:
            continue
        formid = full_id & 0xFFFFFF
        if formid not in wanted:
            continue
        responses, cur = [], None
        for s, d in _subrecords(body):
            if s == b"TRDA" and len(d) >= 4:
                cur = [struct.unpack_from("<I", d)[0], 0]
                responses.append(cur)
            elif s == b"NAM1" and cur is not None:
                if localized and len(d) == 4:
                    cur[1] = struct.unpack_from("<I", d)[0]
                elif not localized:
                    cur[1] = plugin_text(d)
        out[formid] = [tuple(r) for r in responses]
    return out


def keyword_names(esm: bytes) -> dict[int, str]:
    out = {}
    for _sig, formid, body in _records(esm, {b"KYWD"}):
        for s, d in _subrecords(body):
            if s == b"EDID":
                out[formid] = d.rstrip(NUL).decode("utf-8", "replace")
                break
    return out


def emotion_of(keyword_formid: int, names: dict[int, str]) -> str:
    if keyword_formid == 0xFFFFFFFF:
        return "none"
    name = names.get(keyword_formid, "")
    return name.replace("AnimFaceArchetype", "") or "none"


def lines_for(entries: list[Ba2Entry], voice_type: str, esm: bytes,
              strings: dict[int, str], masters: list[bytes] = (), plugin: str | None = None,
              localized: bool = True) -> list[Line]:
    """Every voiced line of the type, with its text and face archetype. The
    archetypes are Fallout4.esm keywords, so a DLC passes its master too."""
    files = voice_files(entries, voice_type, plugin)
    responses = info_responses(esm, {fid for fid, _ in files}, localized)
    names = {}
    for source in (*masters, esm):
        names.update(keyword_names(source))
    out = []
    for (fid, idx), entry in sorted(files.items()):
        resp = responses.get(fid, [])
        if idx - 1 >= len(resp):
            continue
        emotion_id, sid = resp[idx - 1]
        text = sid if isinstance(sid, str) else strings.get(sid, "")
        if not text:
            continue
        out.append(Line(fid, idx, text, emotion_of(emotion_id, names), entry))
    return out


# --- choosing --------------------------------------------------------------------

_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}")


def line_score(line: Line) -> float | None:
    """None = unusable. Otherwise higher is calmer, fuller, plainer."""
    rank = EMOTION_RANK.get(line.emotion)
    if rank is None:
        return None
    text = line.text.strip()
    if "!" in text or text.isupper():
        return None
    words = re.findall(r"[A-Za-z']+", text)
    if not 6 <= len(words) <= 24:
        return None
    if line.duration is not None and not MIN_CLIP_SECONDS <= line.duration <= MAX_CLIP_SECONDS:
        return None
    score = rank
    if _NAME.search(text):
        score -= 0.2
    if "..." in text or "-" in text:
        score -= 0.05
    if line.duration is not None:
        score -= abs(line.duration - 4.0) * 0.02
    return score


def choose_lines(lines: list[Line], target_seconds: float = TARGET_SECONDS) -> list[Line]:
    """Best-scored lines, one per INFO record, until the target is filled."""
    scored = [(line_score(l), l) for l in lines]
    ranked = sorted(((s, l) for s, l in scored if s is not None),
                    key=lambda p: (-p[0], p[1].formid, p[1].index))
    chosen, seen, said, total = [], set(), set(), 0.0
    for _s, l in ranked:
        if total >= target_seconds:
            break
        # one per record, and one per sentence: mods and the base game reuse
        # a line across records, and ten copies of one sentence made a clip
        # that cloned only that sentence's delivery
        words = " ".join(re.findall(r"[a-z0-9']+", l.text.lower()))
        if l.formid in seen or words in said:
            continue
        seen.add(l.formid)
        said.add(words)
        chosen.append(l)
        total += l.duration or 0.0
    return chosen


# --- audio -------------------------------------------------------------------------

def decode_xwm(audio: bytes, out: pathlib.Path) -> pathlib.Path:
    """xWMA bytes -> 24 kHz mono 16-bit PCM wav. The FIRST channel only: High-Fidelity
    Voices ships stereo files with the voice in the left channel and silence in the
    right, which a downmix would halve. A line that will not decode leaves no wav
    (the caller then skips it)."""
    from src.audio_tools import convert
    out = pathlib.Path(out)
    src = out.with_suffix(".xwm")
    src.write_bytes(audio)
    try:
        convert(src, out, SAMPLE_RATE, 1, "pan=mono|c0=c0")
    except Exception:
        pass
    try:
        src.unlink()
    except OSError:
        pass
    return out


def wav_seconds(path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def concat_wavs(paths: list, out, gap_seconds: float = GAP_SECONDS) -> pathlib.Path:
    out = pathlib.Path(out)
    gap = b"\0\0" * int(gap_seconds * SAMPLE_RATE)
    frames = []
    for p in paths:
        with wave.open(str(p), "rb") as w:
            if w.getframerate() != SAMPLE_RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
                raise ValueError(f"{p}: expected {SAMPLE_RATE} Hz mono 16-bit")
            frames.append(w.readframes(w.getnframes()))
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(gap.join(frames))
    return out


def normalise(path) -> None:
    """Even loudness across the joined lines; -2 dBTP so nothing clips."""
    path = pathlib.Path(path)
    from src.audio_tools import convert
    tmp = path.with_name(path.stem + ".norm.wav")
    try:
        convert(path, tmp, SAMPLE_RATE, 1, "loudnorm=I=-20:TP=-2:LRA=9")
    except Exception:
        tmp.unlink(missing_ok=True)
        return                          # the joined lines stay as they are, unlevelled
    os.replace(tmp, path)


# --- putting it together ---------------------------------------------------------------

def load_strings_for(data_dir: pathlib.Path, plugin: str) -> dict[int, str]:
    """<plugin>_en.ILSTRINGS out of whichever general archive holds it."""
    want = plugin.lower().replace(".esm", "_en.ilstrings")
    for arch in sorted(os.listdir(data_dir)):
        low = arch.lower()
        if not low.endswith(".ba2") or "voices" in low or "textures" in low:
            continue
        p = data_dir / arch
        with io.open(p, "rb") as fh:
            for e in ba2_index(fh):
                if os.path.basename(e.name).lower() == want:
                    return parse_ilstrings(ba2_read(fh, e))
    return {}


def build_reference(data_dir, voice: str, plugin: str, archive: str, out_dir,
                    seconds: float = TARGET_SECONDS, log=print) -> pathlib.Path | None:
    data_dir, out_dir = pathlib.Path(data_dir), pathlib.Path(out_dir)
    arch_path = data_dir / archive
    if not arch_path.exists():
        log(f"{voice}: {archive} not found - skipped")
        return None
    with io.open(arch_path, "rb") as fh:
        entries = ba2_index(fh)
        esm = (data_dir / plugin).read_bytes()
        strings = load_strings_for(data_dir, plugin)
        masters = []
        if plugin.lower() != "fallout4.esm" and (data_dir / "Fallout4.esm").exists():
            masters.append((data_dir / "Fallout4.esm").read_bytes())
        lines = lines_for(entries, voice, esm, strings, masters=masters)
        candidates = sorted(((line_score(l), l) for l in lines if line_score(l) is not None),
                            key=lambda p: -p[0])[:MAX_DECODES]
        log(f"{voice}: {len(lines)} lines, decoding the best {len(candidates)}")
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = pathlib.Path(tmp)
            for _s, l in candidates:
                l.wav = decode_xwm(fuz_audio(ba2_read(fh, l.entry)), tmpdir / f"{l.formid:08X}_{l.index}.wav")
                try:
                    l.duration = wav_seconds(l.wav)
                except Exception:
                    l.duration = None
            chosen = choose_lines([l for _s, l in candidates if l.duration], seconds)
            if not chosen:
                log(f"{voice}: no usable lines")
                return None
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / f"{voice}.wav"
            concat_wavs([l.wav for l in chosen], out)
            normalise(out)
    total = sum(l.duration for l in chosen)
    log(f"{voice}: {len(chosen)} lines, {total:.1f}s -> {out}")
    for l in chosen:
        log(f"    [{l.emotion:>9}] {l.duration:4.1f}s  {l.text}")
    return out


# --- MO2 profile: plugins and archives as the game sees them ------------------------

class Mo2Sources:
    """Plugins and general archives of an MO2 profile. Archive order follows the
    game: an archive belongs to the plugin its name starts with, and a later
    plugin's archive wins a file both hold; the base game's archives first."""

    def __init__(self, mo2_dir, profile, data_dir):
        mo2_dir, data_dir = pathlib.Path(mo2_dir), pathlib.Path(data_dir)
        prof = mo2_dir / "profiles" / profile
        self.data_dir = data_dir
        self.enabled = [l[1:] for l in (prof / "modlist.txt").read_text(encoding="utf-8").splitlines()
                        if l.startswith("+")]                     # first = highest priority
        active = [l[1:] for l in (prof / "plugins.txt").read_text(encoding="utf-8").splitlines()
                  if l.startswith("*")]
        self.mod_dirs = [mo2_dir / "overwrite"] + [mo2_dir / "mods" / m for m in self.enabled]
        base = ["Fallout4.esm", "DLCRobot.esm", "DLCworkshop01.esm", "DLCCoast.esm", "DLCworkshop02.esm",
                "DLCworkshop03.esm", "DLCNukaWorld.esm"]
        order = base + [a for a in active if a not in base]
        masters = [a for a in order if self._is_master(a)]
        self.load_order = masters + [a for a in order if a not in masters]

    def plugin(self, name) -> pathlib.Path | None:
        for d in self.mod_dirs:
            if (d / name).exists():
                return d / name
        return self.data_dir / name if (self.data_dir / name).exists() else None

    def _is_master(self, name) -> bool:
        if name.lower().endswith((".esm", ".esl")):
            return True
        p = self.plugin(name)
        return bool(p and struct.unpack_from("<I", p.read_bytes()[:12], 8)[0] & 1)

    def archives(self) -> list[pathlib.Path]:
        """General BA2s, the one that should win a shared file LAST."""
        found = {}
        for d in [self.data_dir] + list(reversed(self.mod_dirs)):   # lowest priority first
            if d.is_dir():
                for f in d.glob("*.ba2"):
                    found[f.name.lower()] = f                      # a higher mod replaces the file
        rank = {n.lower().rsplit(".", 1)[0]: i for i, n in enumerate(self.load_order)}

        def owner(fname):
            stem = fname.rsplit(".", 1)[0]
            best = -1
            for plug, i in rank.items():
                if stem.startswith(plug + " - ") or stem == plug:
                    best = max(best, i)
            return best
        return [found[k] for k in sorted(found, key=owner)]

    def loose_entries(self, plugin) -> list[Ba2Entry]:
        """Loose voice files under Sound\\Voice\\<plugin>\\, the winning mod's copy first."""
        out = []
        for d in self.mod_dirs + [self.data_dir]:          # highest priority first; the game's Data last
            folder = d / "Sound" / "Voice" / plugin
            if not folder.is_dir():
                continue
            for voice in folder.iterdir():
                if not voice.is_dir():
                    continue
                for f in voice.iterdir():
                    if f.suffix.lower() in AUDIO:
                        out.append(Ba2Entry(f"sound\\voice\\{plugin.lower()}\\{voice.name.lower()}\\{f.name.lower()}",
                                            0, 0, f.stat().st_size, archive=d.name, path=f))
        return out

    def voice_entries(self, plugin) -> list[Ba2Entry]:
        """Every voice file of the plugin as the game finds it: a loose file wins over any archive's copy."""
        return self.loose_entries(plugin) + voice_entries(self.archives(), plugin)

    def mod_voice_types(self, leave_out=()) -> list[tuple[str, str]]:
        """(voice type, plugin) for every voice the profile's active mods bring that the game and its DLCs do not
        have, each from the plugin with the most lines in it. A mod's few lines in a voice the game has (a
        companion's new remark) are left to the game's own. leave_out: plugin name starts not to read."""
        import collections
        active = {p.lower(): p for p in self.load_order}
        base = {p.lower() for p in BASE_PLUGINS}
        counts: dict[tuple[str, str], int] = collections.Counter()
        for arch in self.archives():
            with io.open(arch, "rb") as fh:
                for e in ba2_index(fh):
                    parts = e.name.replace("/", "\\").lower().split("\\")
                    if len(parts) == 5 and parts[:2] == ["sound", "voice"] and parts[4].endswith(AUDIO):
                        counts[(parts[2], parts[3])] += 1
        for d in self.mod_dirs:
            voice_root = d / "Sound" / "Voice"
            if not voice_root.is_dir():
                continue
            for plug in voice_root.iterdir():
                if plug.is_dir() and plug.name.lower() in active:
                    for voice in plug.iterdir():
                        if voice.is_dir():
                            n = sum(1 for f in voice.iterdir() if f.suffix.lower() in AUDIO)
                            if n:
                                counts[(plug.name.lower(), voice.name.lower())] += n
        game_has = {voice for (plug, voice) in counts if plug in base}
        best: dict[str, tuple[int, str]] = {}
        for (plug, voice), n in counts.items():
            if plug in base or plug not in active or voice in game_has or "(" in voice:
                continue
            if any(plug.startswith(w.lower()) for w in leave_out):
                continue
            if voice not in best or n > best[voice][0]:
                best[voice] = (n, active[plug])
        return sorted((voice, plug) for voice, (_n, plug) in best.items())


def voice_entries(archives: list[pathlib.Path], plugin: str) -> list[Ba2Entry]:
    """Every voice file under sound\\voice\\<plugin>\\, the winning archive's copy first."""
    key = ("sound\\voice\\" + plugin.lower() + "\\")
    out = []
    for arch in reversed(archives):                   # the winning archive first
        with io.open(arch, "rb") as fh:
            for e in ba2_index(fh):
                if e.name.replace("/", "\\").lower().startswith(key):
                    e.archive = arch
                    out.append(e)
    return out


BASE_PLUGINS = ("Fallout4.esm", "DLCRobot.esm", "DLCworkshop01.esm", "DLCCoast.esm", "DLCworkshop02.esm",
                "DLCworkshop03.esm", "DLCNukaWorld.esm")


def base_voice_types(archives: list[pathlib.Path]) -> set[str]:
    """Every voice type the base game and DLCs voice. A mod that also voices one
    of these (a few lines in a base-game voice) must not replace the reference built
    from the game's full set of that voice's lines."""
    out = set()
    for plugin in BASE_PLUGINS:
        out |= set(voice_types_in(voice_entries(archives, plugin)))
    return out


def voice_types_in(entries: list[Ba2Entry]) -> list[str]:
    return sorted({e.name.replace("/", "\\").lower().split("\\")[3] for e in entries
                   if e.name.count("/") + e.name.count("\\") >= 4})


def build_from(src: Mo2Sources, voice: str, plugin: str, out_dir, seconds: float = TARGET_SECONDS,
               entries: list[Ba2Entry] | None = None, min_seconds: float = 0.0, log=print) -> pathlib.Path | None:
    """build_reference through an MO2 profile: the plugin wherever it is installed,
    its voice files from whichever archive the game would use."""
    out_dir = pathlib.Path(out_dir)
    path = src.plugin(plugin)
    if path is None:
        log(f"{voice}: {plugin} not found - skipped")
        return None
    esm = path.read_bytes()
    entries = entries if entries is not None else src.voice_entries(plugin)
    strings = load_strings_for(src.data_dir, plugin) if is_localized(esm) else {}
    masters = [] if plugin.lower() == "fallout4.esm" else [(src.data_dir / "Fallout4.esm").read_bytes()]
    lines = lines_for(entries, voice, esm, strings, masters=masters, plugin=plugin, localized=is_localized(esm))
    candidates = sorted(((line_score(l), l) for l in lines if line_score(l) is not None),
                        key=lambda p: -p[0])[:MAX_DECODES]
    handles = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = pathlib.Path(tmp)
            for _s, l in candidates:
                l.wav = decode_xwm(fuz_audio(entry_bytes(l.entry, handles)), tmpdir / f"{l.formid:08X}_{l.index}.wav")
                try:
                    l.duration = wav_seconds(l.wav)
                except Exception:
                    l.duration = None
            chosen = choose_lines([l for _s, l in candidates if l.duration], seconds)
            total = sum(l.duration for l in chosen)
            if not chosen or total < min_seconds:
                log(f"{voice}: {len(lines)} lines, only {total:.1f}s usable - skipped")
                return None
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / f"{voice}.wav"
            concat_wavs([l.wav for l in chosen], out)
            normalise(out)
    finally:
        for fh in handles.values():
            fh.close()
    sources = sorted({l.entry.archive.name if hasattr(l.entry.archive, "name") else str(l.entry.archive)
                      for l in chosen})
    log(f"{voice}: {len(chosen)} lines, {total:.1f}s from {sources} -> {out}")
    for l in chosen:
        log(f"    [{l.emotion:>9}] {l.duration:4.1f}s  {l.text}")
    return out


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--data", required=True, help="the game's Data folder")
    p.add_argument("--out", required=True, help="folder the <voice>.wav files go to")
    p.add_argument("--voice", action="append", default=[], dest="voices",
                   help="voice type (reference name), repeatable")
    p.add_argument("--plugin", default="Fallout4.esm", help="plugin for --voice (default Fallout4.esm)")
    p.add_argument("--archive", default="Fallout4 - Voices.ba2", help="voice archive for --voice")
    p.add_argument("--followers", action="store_true", help="build every default companion voice")
    p.add_argument("--seconds", type=float, default=TARGET_SECONDS)
    p.add_argument("--mo2", help="MO2 folder: plugins and archives from --profile's enabled mods")
    p.add_argument("--profile", help="MO2 profile name (with --mo2)")
    p.add_argument("--mod-voices", action="append", default=[], dest="mod_voices",
                   help="with --mo2: every voice type this plugin's archives voice, repeatable")
    p.add_argument("--min-seconds", type=float, default=8.0,
                   help="with --mod-voices: skip a voice type with less usable speech than this")
    p.add_argument("--lively", action="store_true",
                   help="warm and confident lines first instead of calm ones (see LIVELY_RANK)")
    return p.parse_args(argv)


def console_safe(stream) -> None:
    """A mod's line text can hold characters the console's code page cannot show (cp1252 on most
    Windows consoles): printed as-is, one such line stopped the whole build with UnicodeEncodeError."""
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(errors="replace")


def main(argv=None) -> int:
    console_safe(sys.stdout)
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.lively:
        EMOTION_RANK.clear()
        EMOTION_RANK.update(LIVELY_RANK)
    jobs = [(v, args.plugin, args.archive) for v in args.voices]
    if args.followers:
        jobs += FOLLOWER_VOICES
    if not jobs and not args.mod_voices:
        print("nothing to do: give --voice, --followers or --mod-voices")
        return 1
    if args.mo2:
        src = Mo2Sources(args.mo2, args.profile, args.data)
        archives = src.archives()
        base_types = base_voice_types(archives) if args.mod_voices else set()
        for voice, plugin, _archive in jobs:
            build_from(src, voice, plugin, args.out, args.seconds)
        for plugin in args.mod_voices:
            entries = voice_entries(archives, plugin)
            types = [t for t in voice_types_in(entries) if t not in base_types]
            print(f"{plugin}: {len(types)} voice types of its own")
            for voice in types:
                build_from(src, voice, plugin, args.out, args.seconds, entries=entries, min_seconds=args.min_seconds)
        return 0
    for voice, plugin, archive in jobs:
        build_reference(args.data, voice, plugin, archive, args.out, args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
