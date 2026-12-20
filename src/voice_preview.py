"""One line spoken in one voice, for a page's Play button.

It asks the voice server directly, so a voice can be heard before the game has ever connected. A voice the
server holds is asked for by name; one it does not hold - a clip uploaded on the Voices page - is sent with the
request, the way the voice engine does for a line in the game (src/tts/omnivoice.py).
"""
import json
from pathlib import Path

import requests

import src.utils as utils

logger = utils.get_logger()

MAX_CHARS = 300
DEFAULT_LINE = "Another settlement needs our help. I'll mark it on your map."
_LAMBDA_DEFAULTS = [2.0, 12, 1.1, 0]            # guidance, steps, speed, seed: the server's own usual values


def _is_wav(content: bytes) -> bool:
    return content[:4] == b"RIFF"


def _by_name(base: str, stem: str, text: str) -> bytes | None:
    r = requests.post(f"{base}/tts_to_audio", json={"text": text, "speaker_wav": stem, "language": "en"}, timeout=60)
    return r.content if r.status_code == 200 and _is_wav(r.content) else None


def _with_sample(base: str, stem: str, text: str, sample: Path) -> bytes | None:
    with open(sample, "rb") as f:
        sent = requests.post(f"{base}/gradio_api/upload", files={"files": (f"{stem}.wav", f, "audio/wav")}, timeout=60)
    sent.raise_for_status()
    file_data = {"path": sent.json()[0], "meta": {"_type": "gradio.FileData"}}
    settings = list(_LAMBDA_DEFAULTS)
    try:
        info = requests.get(f"{base}/gradio_api/info", timeout=10).json()
        got = [p.get("parameter_default") for p in info["named_endpoints"]["/lambda"]["parameters"][2:6]]
        if len(got) == 4 and all(isinstance(v, (int, float)) for v in got):
            settings = got
    except Exception:
        pass
    call = requests.post(f"{base}/gradio_api/call/lambda", json={"data": [text, file_data] + settings}, timeout=30)
    call.raise_for_status()
    done = requests.get(f"{base}/gradio_api/call/lambda/{call.json()['event_id']}", timeout=120)
    done.raise_for_status()
    payload = None
    for row in done.text.splitlines():
        if row.startswith("data:"):
            payload = row[5:].strip()
    try:
        result = json.loads(payload)[0] if payload and payload != "null" else None
    except (ValueError, IndexError, TypeError):
        result = None
    if not isinstance(result, dict) or not (result.get("path") or result.get("url")):
        return None
    # by path through THIS address: the url the server gives names its own idea of its host
    url = f"{base}/gradio_api/file={result['path']}" if result.get("path") else result["url"]
    audio = requests.get(url, timeout=60)
    return audio.content if audio.status_code == 200 and _is_wav(audio.content) else None


def speak(base_url: str, stem: str, text: str = "", sample: Path | None = None) -> tuple[bytes | None, str]:
    """(the line as a wav, why there is none). sample: the voice's clip on this PC, for a voice the server does
    not hold by name."""
    base = (base_url or "").rstrip("/")
    text = " ".join((text or "").split())[:MAX_CHARS] or DEFAULT_LINE
    if not base:
        return None, "No voice server address is set (Setup page)."
    if not stem:
        return None, "No voice was named."
    try:
        if sample is None:
            wav = _by_name(base, stem, text)
            return (wav, "") if wav else (None, f"The voice server has no voice called {stem}.")
        wav = _with_sample(base, stem, text, sample)
        return (wav, "") if wav else (None, "The voice server took the clip but gave no sound back.")
    except requests.RequestException as e:
        logger.warning(f"voice preview: {stem}: {e}")
        return None, f"The voice server at {base} did not answer. Is it running?"
