"""Videos of the Wasteland films showing near an NPC.

Scripts v49 report a screen only when VOTW has a VIDEO placed on it: the
media player places a video activator on the display while a tape plays and
deletes it when playback stops, so a placed video is a picture. Up to v48
the display's on/off actor value was used, and it stays set on a dark
screen after a reload - a projector with no tape in it was reported as a
film for hours. Readings without "src:video" come
from those older scripts and are ignored.

The tape's name is known: every pack registers videos and tapes in
lockstep, so the video's list index is the tape's. It is a pack's label
("Nosferatu Part 01", "[VotWH] GoCRefresh - PlaneCrazy"), passed on as-is
with the NPC told it is the tape's label, not something they have watched.

Wire format (empty when nothing is showing in range):

    type:<television|projector>|src:video[|title:<tape name>]
"""
from __future__ import annotations

# The old on/off signal is never trusted again; only a placed video counts.
SCREEN_CONTEXT_ENABLED = True

_KINDS = {
    "television": "A television is switched on close by and you can see the picture from "
                  "where you are standing - a film playing, flickering away in the corner.",
    "projector": "A projector is running close by and you can see the picture it is throwing "
                 "on the screen - someone has set up a film.",
}
# Phrased so the NPC knows the screen is in view: saying only that one was
# "nearby" left NPCs answering "I can't see it from here" in front of a
# working set. And what they do NOT know has to be stated, or the model
# fills the gap (an NPC guessed at what the film was about).
_TITLED = (" The tape in it is labelled '{title}' - that is its name, so you can call "
           "it that, but you have not seen it before: talk about what is on the "
           "screen right now, or ask the player about it.")
_UNTITLED = (" You cannot tell what film it is by looking - do not invent a title or a "
             "plot. If the player has told you what it is, use that; otherwise talk "
             "about what you can see on the screen, or ask them.")


def parse_screen(raw: str | None) -> dict[str, str]:
    """The wire fields, or {} for nothing showing / an untrusted reading."""
    fields: dict[str, str] = {}
    for part in (raw or "").split("|"):
        if ":" in part:
            k, _, v = part.partition(":")
            fields[k.strip().lower()] = v.strip()
    if fields.get("src") != "video" or fields.get("type", "").lower() not in _KINDS:
        return {}
    return fields


def describe_screen(raw: str | None) -> str:
    """One sentence about a film showing near this NPC, or "" for none."""
    if not SCREEN_CONTEXT_ENABLED:
        return ""
    fields = parse_screen(raw)
    if not fields:
        return ""
    text = _KINDS[fields["type"].lower()]
    title = fields.get("title", "")
    return text + (_TITLED.format(title=title) if title else _UNTITLED)


def screen_change_event(old_raw: str | None, new_raw: str | None) -> str | None:
    """The one-line event for a film starting or stopping, or None when
    nothing that matters changed (an untrusted reading counts as nothing)."""
    if not SCREEN_CONTEXT_ENABLED:
        return None
    old, new = parse_screen(old_raw), parse_screen(new_raw)
    if old == new:
        return None
    if new:
        kind = new["type"].lower()
        title = new.get("title", "")
        if title:
            return (f"The {kind} nearby has started playing a tape labelled '{title}'. "
                    f"Whatever was on before has finished.")
        return (f"The {kind} nearby has started playing something new. Whatever was "
                f"on before has finished - you do not know what this one is unless "
                f"the player tells you.")
    return "The screen nearby has stopped - the picture is off."
