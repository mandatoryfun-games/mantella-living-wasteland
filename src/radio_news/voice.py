"""Rex's voice files: a line through OmniVoice with his reference sample, at the station's loudness, as the radio
plays a DJ line - .xwm (as Backlot Radio's DJ) and .fuz (as Diamond City Radio's). Used by the station's build
(tools/wrvr/build.py) and by the news on air (src/radio_news/broadcast.py).
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import requests

# LUFS: Rex at -22.7 (as loud as Backlot's DJ) was too quiet against the songs (-16 to -18); -20 was heard as right
REX_LOUDNESS = -20.0
DEFAULT_SLIDERS = [2.0, 12, 1.1, 0]
# the tools run without a console window: from the server's background thread one would flash up over the game
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


_session: dict[tuple[str, str], tuple[list, dict]] = {}     # (server, sample) -> (slider defaults, uploaded sample)


def _prepare(base_url: str, reference: pathlib.Path, fresh: bool = False) -> tuple[list, dict]:
    """The server's slider defaults and the uploaded sample, once per server and sample."""
    key = (base_url, str(reference))
    if key in _session and not fresh:
        return _session[key]
    sliders = list(DEFAULT_SLIDERS)
    try:
        info = requests.get(f"{base_url}/gradio_api/info", timeout=10).json()
        got = [p.get("parameter_default") for p in info["named_endpoints"]["/lambda"]["parameters"][2:6]]
        if len(got) == 4 and all(isinstance(v, (int, float)) for v in got):
            sliders = got
    except Exception:
        pass
    with open(reference, "rb") as f:
        up = requests.post(f"{base_url}/gradio_api/upload", files={"files": (reference.name, f, "audio/wav")},
                           timeout=60)
    up.raise_for_status()
    _session[key] = (sliders, {"path": up.json()[0], "meta": {"_type": "gradio.FileData"}})
    return _session[key]


def synth(base_url: str, reference: pathlib.Path, text: str) -> bytes:
    """One line in the reference's voice (the server's own slider defaults), as WAV bytes. A server that lost the
    uploaded sample (it restarted) gets it once more."""
    base_url = base_url.rstrip("/")
    try:
        return _synth(base_url, reference, text, *_prepare(base_url, reference))
    except (requests.RequestException, RuntimeError, ValueError, KeyError):
        return _synth(base_url, reference, text, *_prepare(base_url, reference, fresh=True))


def _synth(base_url: str, reference: pathlib.Path, text: str, sliders: list, ref: dict) -> bytes:
    r = requests.post(f"{base_url}/gradio_api/call/lambda", json={"data": [text, ref] + sliders}, timeout=30)
    r.raise_for_status()
    r = requests.get(f"{base_url}/gradio_api/call/lambda/{r.json()['event_id']}", timeout=300)
    rows = [row[5:].strip() for row in r.text.splitlines() if row.startswith("data:")]
    result = json.loads(rows[-1])[0] if rows and rows[-1] != "null" else None
    if not isinstance(result, dict) or not result.get("path"):
        raise RuntimeError("OmniVoice returned no audio")
    wav = requests.get(f"{base_url}/gradio_api/file={result['path']}", timeout=60).content
    if wav[:4] != b"RIFF":
        raise RuntimeError("OmniVoice returned no audio")
    return wav


def to_pcm(wav_bytes: bytes, out: pathlib.Path) -> pathlib.Path:
    """PCM 16-bit 44.1 kHz mono - the songs' own format - at REX_LOUDNESS, peaks kept under -1 dBTP."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = pathlib.Path(tmp) / "raw.wav"
        raw.write_bytes(wav_bytes)
        # in this process: a player has no ffmpeg program (src/audio_tools.py)
        from src.audio_tools import convert
        convert(raw, out, 44100, 1, f"loudnorm=I={REX_LOUDNESS}:TP=-1:LRA=11")
    if not out.exists() or out.stat().st_size <= 1000:
        raise RuntimeError(f"no audio made: {out}")
    return out


def encode(wav: pathlib.Path, text: str, tools: pathlib.Path, xwm: pathlib.Path, fuz: pathlib.Path) -> None:
    """The line's .xwm and .fuz (with lip data when FaceFXWrapper makes it) from a PCM wav."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        lip = tmp / "line.lip"
        subprocess.run([str(tools / "FaceFXWrapper.exe"), "Fallout4", "USEnglish", str(tools / "FonixData.cdf"),
                        str(wav), str(tmp / "line_r.wav"), str(lip), text], cwd=str(tools), check=False, timeout=600,
                       capture_output=True, **NO_WINDOW)
        tmp_xwm, tmp_fuz = tmp / "line.xwm", tmp / "line.fuz"
        subprocess.run([str(tools / "xWMAEncode.exe"), str(wav), str(tmp_xwm)], check=True, timeout=600,
                       capture_output=True, **NO_WINDOW)
        subprocess.run([str(tools / "fuz_extractor.exe"), "-c", str(tmp_fuz)] + ([str(lip)] if lip.exists() else [])
                       + [str(tmp_xwm)], check=True, timeout=600, capture_output=True, **NO_WINDOW)
        for f in (tmp_xwm, tmp_fuz):
            if not f.exists() or f.stat().st_size <= 1000:
                raise RuntimeError(f"no voice file made: {f.name}")
        # into place only once both exist: the game never finds half a line
        xwm.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tmp_xwm, xwm)
        shutil.copy2(tmp_fuz, fuz)


def voice_line(base_url: str, reference: pathlib.Path, text: str, tools: pathlib.Path,
               xwm: pathlib.Path, fuz: pathlib.Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        wav = to_pcm(synth(base_url, reference, text), pathlib.Path(tmp) / "line.wav")
        encode(wav, text, tools, xwm, fuz)
