"""An add-on form id only means something with its plugin.

The Fallout wiki writes an add-on id as ``{{DLC ID|xxxxxx}}`` because the
two-digit load-order prefix depends on the player's load order. What the
game needs is the six-digit local id plus the plugin it belongs to, for
``Game.GetFormFromFile``. This module reads the wiki's hints about which
add-on that is: the infobox ``games`` code, the editor-id prefix, or the
section heading on the quests overview page.

Wire format between server and game: a base-game quest is sent as its
decimal form id; an add-on quest as ``<decimal local id>@<plugin>``.
"""
from __future__ import annotations

import re

BASE_PLUGIN = "Fallout4.esm"

# The wiki's 'games' codes for the six add-ons.
GAMES_TO_PLUGIN: dict[str, str] = {
    "FO4AUT": "DLCRobot.esm",
    "FO4WW": "DLCworkshop01.esm",
    "FO4FH": "DLCCoast.esm",
    "FO4CW": "DLCworkshop02.esm",
    "FO4VW": "DLCworkshop03.esm",
    "FO4NW": "DLCNukaWorld.esm",
}

# Editor ids are prefixed by the add-on's number.
EDID_PREFIX_TO_PLUGIN: dict[str, str] = {
    "DLC01": "DLCRobot.esm",
    "DLC02": "DLCworkshop01.esm",
    "DLC03": "DLCCoast.esm",
    "DLC04": "DLCNukaWorld.esm",
    "DLC05": "DLCworkshop02.esm",
    "DLC06": "DLCworkshop03.esm",
}

# Section headings on the "Fallout 4 quests" overview page.
HEADER_TO_PLUGIN: dict[str, str] = {
    "automatron": "DLCRobot.esm",
    "wasteland workshop": "DLCworkshop01.esm",
    "far harbor": "DLCCoast.esm",
    "contraptions workshop": "DLCworkshop02.esm",
    "vault-tec workshop": "DLCworkshop03.esm",
    "nuka-world": "DLCNukaWorld.esm",
}

_DLC_TEMPLATE = re.compile(r"\{\{\s*DLC ID\s*\|\s*([0-9A-Fa-f]{1,6})", re.I)
_BASE_TEMPLATE = re.compile(r"\{\{\s*ID\s*\|\s*([0-9A-Fa-f]{1,8})", re.I)
_BARE_HEX8 = re.compile(r"^\s*([0-9A-Fa-f]{8})\s*$")
_SPLIT = re.compile(r"<br\s*/?>", re.I)


def plugin_from_games(games: str | None) -> str | None:
    """The plugin named by a wiki 'games' value ("FO4FH, FOSO" -> DLCCoast.esm)."""
    if not games:
        return None
    for code in re.split(r"[,\s]+", games.upper()):
        if code in GAMES_TO_PLUGIN:
            return GAMES_TO_PLUGIN[code]
    return None


def plugin_from_edid(edid: str | None) -> str | None:
    """The plugin an editor id's DLCnn prefix points at."""
    if not edid:
        return None
    return EDID_PREFIX_TO_PLUGIN.get(edid.strip()[:5].upper())


def plugin_from_header(text: str | None) -> str | None:
    """The plugin an overview-page section heading names, if it names one."""
    if not text:
        return None
    low = text.lower()
    for key, plugin in HEADER_TO_PLUGIN.items():
        if key in low:
            return plugin
    return None


def parse_formid_field(raw: str | None) -> list[tuple[str, bool]]:
    """Every usable id in a wiki form-id field, in order.

    Returns ``[(hex_id, is_addon), ...]``. A base-game id comes back as
    eight hex digits, an add-on id as six (zero-padded). Creation Club ids
    and stray text yield nothing. A field with several ids separated by
    ``<br />`` (Rogue Robot lists nine) yields each of them.
    """
    if not raw:
        return []
    out: list[tuple[str, bool]] = []
    for piece in _SPLIT.split(raw):
        m = _DLC_TEMPLATE.search(piece)
        if m:
            out.append((m.group(1).upper().zfill(6), True))
            continue
        m = _BASE_TEMPLATE.search(piece)
        if m:
            out.append((m.group(1).upper().zfill(8), False))
            continue
        m = _BARE_HEX8.match(piece)
        if m:
            out.append((m.group(1).upper(), False))
    return out


def format_id_for_game(hex_id: str, plugin: str | None) -> str:
    """Wire form: decimal for the base game, ``decimal@plugin`` for an add-on."""
    value = int(hex_id, 16)
    if plugin and plugin != BASE_PLUGIN:
        return f"{value}@{plugin}"
    return str(value)


def split_id_field(field: str) -> tuple[str, str | None]:
    """The inverse of format_id_for_game: ``("161540", "DLCNukaWorld.esm")``
    for an add-on, ``("1703964", None)`` for the base game."""
    text = (field or "").strip()
    if "@" in text:
        dec, _, plugin = text.partition("@")
        return dec.strip(), (plugin.strip() or None)
    return text, None


def hex_for(decimal: str | int, plugin: str | None) -> str:
    """The wiki-table spelling of an id: six digits for an add-on, eight otherwise."""
    value = int(decimal)
    if plugin and plugin != BASE_PLUGIN:
        return f"{value:06X}"
    return f"{value:08X}"
