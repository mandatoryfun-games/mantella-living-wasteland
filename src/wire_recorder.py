"""Record every exchange between the game and Mantella, for offline replay.

The whole game-to-Python interface is one endpoint taking one JSON object
and returning another. That makes it the natural place to capture a session:
write down what arrived and what went back, and the sequence can be replayed
later with no game running.

This exists because the expensive bugs are the ones BETWEEN requests. Each
request handled in isolation was correct; what broke was a second radio call
inheriting the first call's switchboard, an event cooldown spent by one read
and lost by the next, a hang-up followed by a redial. A recorded session
catches those. A unit test never will.

Turn it on with an environment variable:

    set MANTELLA_RECORD_WIRE=D:\\recordings\\session.jsonl
    python main.py

Then play. The file is JSON Lines - one exchange per line - so a session
that ends in a crash still leaves everything up to the crash readable, which
is usually the part worth having.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import src.utils as utils

logger = utils.get_logger()

ENVIRONMENT_SWITCH = "MANTELLA_RECORD_WIRE"

# Substrings that mark a value as a credential. A recording is meant to be
# shareable - attached to a bug report, committed as a test fixture - so
# anything that looks like a key is replaced rather than written down.
_SECRET_HINTS = ("api_key", "apikey", "secret", "token", "password",
                 "authorization", "auth")
REDACTED = "<redacted>"


@dataclass
class Exchange:
    """One request and the reply it produced."""
    seq: int
    request: dict
    response: dict
    t: float = 0.0


def _redact(value):
    """Copy a payload with anything credential-shaped removed."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if isinstance(key, str) and any(h in key.lower() for h in _SECRET_HINTS):
                out[key] = REDACTED
            else:
                out[key] = _redact(item)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item) for item in value]
    return value


class WireRecorder:
    """Appends exchanges to a JSON Lines file.

    Every method swallows its own errors. This is a diagnostic attached to a
    live conversation: it may cost a recording, never a session.
    """

    def __init__(self, path: Path | str):
        self.__path = Path(path)
        self.__seq = 0
        self.__lock = Lock()
        self.__warned = False

    @property
    def path(self) -> Path:
        return self.__path

    def record(self, request, response) -> None:
        try:
            with self.__lock:
                seq = self.__seq
                self.__seq += 1
                line = json.dumps({
                    "seq": seq,
                    "t": round(time.time(), 3),
                    "request": _redact(request),
                    "response": _redact(response),
                }, default=str)
                self.__path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.__path, "a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except Exception as e:
            # Once per recorder: a broken path would otherwise log on every
            # single request for the rest of the session.
            if not self.__warned:
                self.__warned = True
                logger.warning(f"Wire recording to {self.__path} failed and is "
                               f"being skipped for this session: {e}")


def recorder_from_environment() -> WireRecorder | None:
    """A recorder if the environment asks for one, otherwise nothing."""
    target = os.environ.get(ENVIRONMENT_SWITCH, "").strip()
    if not target:
        return None
    logger.info(f"Recording the game/Mantella wire to {target}")
    return WireRecorder(target)


def load_recording(path: Path | str) -> list[Exchange]:
    """Read a recording back.

    A trailing partial line is dropped rather than raising: a session that
    ended in a crash stops mid-write, and that is exactly the session worth
    replaying.
    """
    path = Path(path)
    if not path.is_file():
        return []
    exchanges: list[Exchange] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            logger.warning(f"{path.name}: ignoring incomplete line {number + 1}")
            continue
        exchanges.append(Exchange(
            seq=entry.get("seq", number),
            request=entry.get("request") or {},
            response=entry.get("response") or {},
            t=entry.get("t", 0.0),
        ))
    return exchanges
