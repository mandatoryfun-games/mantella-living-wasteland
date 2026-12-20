"""The farter (easter egg).

One adult settler in 100 is the farter. Now and then, answering the player, they let one go just
before their line - a real sample in front of their voice, in the same audio file, so it comes out
of them - and their line opens by reacting to it.

Who is the farter is fixed by ref id, so it is always the same people. Settlers only: no named
characters, no children, no faction NPCs (Gunners, Raiders).

Samples: data/sounds/farts/fart_*.wav, CC0 (see SOURCE.txt there).
"""
from __future__ import annotations

import hashlib
import random
import threading
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

FARTER_ODDS = 100          # one settler in this many
FART_CHANCE = 1 / 6        # per player turn they are in
COOLDOWN_SECONDS = 300     # per farter, so it stays a surprise
PENDING_SECONDS = 60       # a fart not used by then is dropped

FART_DIR = Path(__file__).resolve().parent.parent / "data" / "sounds" / "farts"

NOTE = ("{name} lets out a loud fart right before speaking - everyone here hears it. If {name} speaks this "
        "turn, their first line opens by reacting to it in a few words, in character (embarrassed, "
        "unbothered, proud, blaming the brahmin - whatever suits them), then carries on. If {name} does "
        "not speak this turn, nobody mentions it.")


def is_farter(npc) -> bool:
    """A settler whose ref id lands on the one-in-FARTER_ODDS slot."""
    try:
        if npc.is_player_character:
            return False
        ref_id = str(npc.ref_id or "")
        if not ref_id:
            return False
        from src.generic_npc_registry import is_child_race, faction_of, is_generic_name
        # a settler given a name by the registry has is_generic_npc False
        # (fallout4.py), so the game's own name ("Settler") is what marks one
        game_name = getattr(npc, "game_name", "") or ""
        if not (npc.is_generic_npc or is_generic_name(game_name)):
            return False
        if is_child_race(npc.race) or faction_of(game_name):
            return False
        digest = hashlib.sha1(f"farter:{ref_id.upper()}".encode()).hexdigest()
        return int(digest, 16) % FARTER_ODDS == 0
    except Exception:
        return False


def samples() -> list[Path]:
    return sorted(FART_DIR.glob("fart_*.wav"))


class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.pending: dict[str, tuple[Path, float]] = {}   # speaker name -> (sample, when)
        self.last: dict[str, float] = {}                    # ref id -> last fart


_state = _State()


def roll(npcs, now: float | None = None, rng: random.Random | None = None) -> str | None:
    """On a player turn: maybe one farter here farts. Returns the note for the model, or None."""
    now = time.time() if now is None else now
    rng = rng or random
    with _state.lock:
        _state.pending = {k: v for k, v in _state.pending.items() if now - v[1] < PENDING_SECONDS}
        for npc in npcs:
            if not is_farter(npc):
                continue
            ref_id = str(npc.ref_id).upper()
            if now - _state.last.get(ref_id, -1e9) < COOLDOWN_SECONDS or rng.random() >= FART_CHANCE:
                continue
            files = samples()
            if not files:
                return None
            _state.last[ref_id] = now
            _state.pending[npc.name] = (rng.choice(files), now)
            logger.log(23, f"[FARTER] {npc.name} farts this turn")
            return NOTE.format(name=npc.prompt_name or npc.name)
    return None


def take(speaker_name: str, now: float | None = None) -> Path | None:
    """The sample to put in front of this speaker's line, once."""
    now = time.time() if now is None else now
    with _state.lock:
        hit = _state.pending.pop(speaker_name, None)
    if hit and now - hit[1] < PENDING_SECONDS:
        return hit[0]
    return None
