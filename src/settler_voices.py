"""The voices unnamed settlers are given.

Only voice types every install has (the base game's Fallout4 - Voices.ba2 and
Settlers of the Commonwealth, which is part of the list), built into OmniVoice
references on the player's own PC by src/game_voice_references.py. Each was
heard saying the same settler line and kept; left out on purpose: the unique
NPC* voices (a settler must never sound like a named character), children,
announcers, combat-only types, voice types with no calm lines, four Settlers of
the Commonwealth voices that did not pass the listening test, and the ghoul
voices - those are for ghoul settlers only.
"""

SETTLER_VOICES: dict[str, tuple[str, ...]] = {
    "female": (
        "bosfemale01", "bosfemale02", "childrenofatomfemale01",
        "femaleboston", "femaleeventoned", "femaleold", "femalerough",
        "guardfemalevault81", "raiderfemale01", "synthgen3female01", "synthgen3female02",
        "f3dnpc_fo4settlervoice01", "f3dnpc_fo4settlervoice05", "f3dnpc_fo4settlervoice07",
        "f3dnpc_fo4settlervoice13", "f3dnpc_fo4settlervoice18",
        "f3dnpc_fo4settlervoice21", "f3dnpc_fo4settlervoice22",
        "f3dnpc_fo4settlervoice29", "f3dnpc_fo4settlervoice30", "f3dnpc_fo4settlervoice31",
        "f3dnpc_fo4settlervoice32",
    ),
    "male": (
        "bosmale01", "bosmale02", "childrenofatommale01", "childrenofatommale02",
        "maleboston", "maleeventoned", "maleold", "malerough",
        "guardmalediamondcity01", "guardmalediamondcity02", "guardmalevault81",
        "gunnersmale01", "gunnersmale02", "maletriggerman01",
        "raidermale01", "raidermale02", "synthgen3male01", "synthgen3male02",
        "f3dnpc_fo4settlervoice02", "f3dnpc_fo4settlervoice03", "f3dnpc_fo4settlervoice08",
        "f3dnpc_fo4settlervoice09", "f3dnpc_fo4settlervoice10", "f3dnpc_fo4settlervoice11",
        "f3dnpc_fo4settlervoice12", "f3dnpc_fo4settlervoice14", "f3dnpc_fo4settlervoice15",
        "f3dnpc_fo4settlervoice17", "f3dnpc_fo4settlervoice20", "f3dnpc_fo4settlervoice24",
        "f3dnpc_fo4settlervoice27", "f3dnpc_fo4settlervoice33", "f3dnpc_fo4settlervoice34",
        "f3dnpc_fo4settlervoice36",
    ),
}

# A ghoul settler with an ordinary human voice sounds wrong: ghouls only ever get these.
GHOUL_VOICES: dict[str, tuple[str, ...]] = {
    "female": ("femaleghoul",),
    "male": ("maleghoul",),
}


# A voice the player does not want new settlers to be given is switched off on the Settler Roster page and
# stored with the settings. The lists above are not changed: a settler who has such a voice keeps it.
DOCUMENT = "settler_voices"
_folder: str | None = None
_off: frozenset | None = None


def use_folder(save_folder) -> None:
    """Where the player's choice is stored. Without this call (a test, a tool) every voice is on."""
    global _folder, _off
    _folder = str(save_folder) if save_folder else None
    _off = None


def switched_off() -> frozenset:
    """The voices new settlers are not given."""
    global _off
    if _off is None:
        found: frozenset = frozenset()
        if _folder:
            try:
                import json
                from src.config import settings_store
                stored = settings_store.read_document(_folder, DOCUMENT)
                data = json.loads(stored[0]) if stored else {}
                found = frozenset(str(v).lower() for v in data.get("off", []) if isinstance(data, dict))
            except Exception:
                found = frozenset()
        _off = found
    return _off


def handed_out(gender: str) -> tuple[str, ...]:
    """The settler voices of a gender ("male" / "female") that new settlers may be given."""
    off = switched_off()
    return tuple(v for v in SETTLER_VOICES[gender] if v not in off)


def set_off(voice: str, off: bool) -> str:
    """Switches a settler voice off or back on for new settlers. The reason it was not done, or ""."""
    global _off
    voice = (voice or "").strip().lower()
    gender = next((g for g in SETTLER_VOICES if voice in SETTLER_VOICES[g]), None)
    if gender is None:
        return "That is not one of the settler voices."
    if not _folder:
        return "The choice cannot be stored: no Mantella folder is in use."
    now = set(switched_off())
    if off:
        if len([v for v in SETTLER_VOICES[gender] if v not in now and v != voice]) == 0:
            return "At least one voice of each gender stays on."
        now.add(voice)
    else:
        now.discard(voice)
    import json
    from src.config import settings_store
    settings_store.write_document(_folder, DOCUMENT, json.dumps({"off": sorted(now)}))
    _off = frozenset(now)
    return ""


def is_ghoul_race(race: str | None) -> bool:
    """Whether the game's race string is a ghoul (Ghoul, GhoulRace, FeralGhoulRace...).
    A ghoul child is a child first: is_child_race decides those."""
    return "ghoul" in (race or "").lower()


def chosen_voice(voice: str | None) -> bool:
    """A pool or ghoul voice the registry gave a settler. These are also game voice type names, so
    they must be passed on as the advanced voice to win over the settler's in-game voice type.
    (rand_ voices win by their prefix alone and are not included.)"""
    v = (voice or "").lower()
    return (v in SETTLER_VOICES["female"] or v in SETTLER_VOICES["male"]
            or v in GHOUL_VOICES["female"] or v in GHOUL_VOICES["male"])
