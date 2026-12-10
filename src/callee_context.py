"""Where the person on the other end of the handset actually is.

During a call the prompt used to describe the PLAYER's surroundings to the
callee - "You are at <player's location> ... trust this over anything your
memories suggest" was sent to a callee whose contact entry placed them
somewhere else entirely. This module renders the game's own report of the
callee instead, so the two ends of a call can be in different places and
each knows it.

Wire format (Papyrus MantellaRepository.BuildCalleeState), "" when unknown:

    name:<Name>|at:<location>|near:<map marker>|ws:<worldspace>|km:<float>
    name:<Name>|travel:1|from:<origin>|near:<map marker>|eta:<int>|left:<int>
    name:<Name>|arrived:1

  at     the callee's current Location name ("" for an unnamed cell)
  near   nearest entry of the major-marker list to their position
  ws     worldspace name ("" indoors)
  km     straight-line distance to the player, kilometres, one decimal
  from   where they were summoned from (a settlement or interior name when
         there is one, else the nearest marker)
  eta    in-game minutes still to go
  left   percent of the journey still to go (100, 75, 50, 25)
"""
from __future__ import annotations


# A location that is only the region names no place: a vertibird parked outside a settlement's
# location reads "Commonwealth" - the pilot said they were "at Commonwealth", with the
# nearest map marker sent beside it unused.
REGION_NAMES = {"commonwealth", "the commonwealth", "far harbor", "the island", "nuka-world", "nuka world"}



TOGETHER_KM = 0.05      # a caller this close (50 m) is with the player, not "elsewhere"

def parse_callee_state(raw: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not raw:
        return out
    for part in str(raw).split("|"):
        if ":" in part:
            k, _, v = part.partition(":")
            out[k.strip()] = v.strip()
    at = out.get("at", "")
    if at and (at.lower() in REGION_NAMES or at.lower() == out.get("ws", "").lower()):
        del out["at"]                 # the nearest marker ("near") says where, if there is one
    return out


def callee_unreachable(raw: str | None) -> str | None:
    """Why the dialled contact cannot answer: "dead" or "hostile" (from
    `name:<Name>|dead:1` / `|hostile:1`), or None when they can."""
    f = parse_callee_state(raw)
    if f.get("dead") == "1":
        return "dead"
    if f.get("hostile") == "1":
        return "hostile"
    return None


def callee_location(raw: str | None, fallback: str = "") -> str:
    """The place name to put where the prompt says "in {location}".

    Travelling: the origin they left, since "near X" is a road, not a place.
    Otherwise their Location, or the nearest marker, or the fallback (the
    contact book's last sighting), or a wording that at least does not
    borrow the player's location.
    """
    f = parse_callee_state(raw)
    if f.get("arrived") == "1":
        return "beside the player, having just arrived"
    if f.get("travel") == "1":
        near = f.get("near") or f.get("from")
        return f"on the road near {near}" if near else "on the road"
    return f.get("at") or f.get("near") or fallback or "somewhere else, away from the player"


def describe_callee(raw: str | None, fallback_location: str = "") -> str:
    """The === WHERE YOU ARE === section for a call, or "" for no data."""
    f = parse_callee_state(raw)
    if not f and not fallback_location:
        return ""
    name = f.get("name", "You")
    if f.get("arrived") == "1":
        return (f"You have reached the player and are walking up to them now. "
                f"The call is over in all but name - say so and hang up.")
    if f.get("travel") == "1":
        origin = f.get("from") or "where you were"
        near = f.get("near")
        eta = f.get("eta")
        left = f.get("left")
        line = f"You are on your way to the player, on foot, from {origin}."
        if near and near != origin:
            line += f" Right now you are near {near}."
        elif near:
            line += f" You have only just set out."
        if eta:
            try:
                minutes = int(float(eta))
                line += (f" You reckon about {minutes} minutes more"
                         + (f" ({left}% of the way still to go)." if left else "."))
            except ValueError:
                pass
        line += (" You are travelling, so you can see the road and whatever is "
                 "around you on it - not the player's surroundings. If asked "
                 "where you are or how long, answer from this.")
        return line
    at = f.get("at") or fallback_location
    near = f.get("near")
    ws = f.get("ws")
    km = f.get("km")
    if not at and not near:
        return ("You are wherever your own business has taken you, away from the "
                "player. You cannot see anything around them.")
    line = f"You are at {at}." if at else f"You are near {near}."
    if near and at and near != at:
        line += f" The nearest landmark is {near}."
    if ws and ws not in (at or "") and ws.lower() not in ("commonwealth",):
        line += f" That is in {ws}."
    if km:
        try:
            d = float(km)
            if d < TOGETHER_KM:
                # the player is with them - aboard the pilot's own vertibird, or walked up:
                # "they are somewhere else ... you cannot see anything around them" had the pilot
                # claiming to see nothing with the player in the cabin
                return (line + " The player is right here with you now - you can see each other and what "
                        "is around you both. You are still talking on the radio headsets.")
            if d >= 0.3:
                line += f" The player is about {d:g} km away from you."
            else:
                line += " The player is not far from you, but you cannot see them."
        except ValueError:
            pass
    line += (" This is YOUR location, not the player's - they are somewhere else, "
             "on the other end of the radio. You cannot see anything around them.")
    return line


def normalise_for_regen(raw: str | None) -> str:
    """What about the callee's state is worth rebuilding the prompt over.

    The distance field ticks every poll while either party moves; a
    rebuilt system message on every tick is the same fault the settlement
    radio had. Name, place, travel stage and ETA are the prompt-visible
    facts; the kilometre figure is folded to whole kilometres.
    """
    f = parse_callee_state(raw)
    if not f:
        return ""
    keep = []
    # Not "eta": in game minutes it counts down every few real seconds, and
    # the walk's quarter stages ("left") already mark the moments worth a
    # rebuild. The prompt still shows the latest figure when it is rebuilt.
    for key in ("name", "at", "near", "ws", "travel", "from", "left", "arrived"):
        if f.get(key):
            keep.append(f"{key}:{f[key]}")
    if f.get("km"):
        try:
            keep.append(f"km:{int(float(f['km']))}")
        except ValueError:
            pass
    return "|".join(keep)
