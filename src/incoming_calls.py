"""Incoming radio calls: someone calls the player.

The server cannot start anything in the game while no conversation runs, so the
game asks. Once per check interval, and only when the player is idle (no
conversation, combat, scene, menu or sleep), MantellaListenerScript sends an
"incoming check" with what only the game knows:
    game days, SKK's attack state (as for the distress beacon), the names of the
    player's current followers, the pilot's aircraft (fuel, hull, flying state).
IncomingCalls.decide() answers with one caller or none. The game then rings
("Incoming call: <name>") and keeps the offer for ANSWER_WINDOW_SECONDS: using the
Radio Handset in that time opens the call straight to the caller, who speaks first
with their reason in the prompt (game_manager's incoming mode). Unanswered, it is a
missed call: the caller remembers trying, and an urgent call may come again.

Who calls, most urgent first:
  1. attack   - a settlement of the player's is under attack (SKK): a contact last
                seen there, else a settler from the registry. Once per attack; does
                not count against the daily limit.
  2. pilot    - the vertibird is badly damaged or nearly out of fuel, the player not aboard.
  3. checkin  - a companion who is not following and has not talked with the player
                for CHECKIN_DAYS game days.
At most one non-urgent call per game day (MAX_CALLS_PER_DAY). Both figures are settings
(radio_checkin_days, radio_calls_per_day); 0 days turns check-ins off. The game's first check
comes one interval after a load, so a fresh load is never met by a ringing radio.
A settler from the registry has only the six-digit id (load index stripped): the game
resolves it (MantellaConversation.ResolveCaller) and answers with the full id, so
answers are matched on the lower 24 bits.

State (the daily count, when each contact last talked, missed calls) lives in
incoming_calls.json beside the contact book; each game's state is keyed by its
world id.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
import threading
from dataclasses import dataclass, field

import src.utils as utils
from src.radio_contacts import radio_persona

logger = utils.get_logger()

FILE_NAME = "incoming_calls.json"
ANSWER_WINDOW_SECONDS = 30.0
MAX_CALLS_PER_DAY = 1
CHECKIN_DAYS = 3.0
CHECKIN_CHANCE = 0.35          # per check once due: calls spread out instead of all at the hour mark
RETRY_URGENT_DAYS = 2 / 24     # an unanswered urgent call may come again two game hours later
PILOT_HULL_LOW = 35
PILOT_FUEL_LOW = 15
PILOT_COOLDOWN_SECONDS = 24 * 3600   # real time, per problem (fuel / hull)
# Names the player blocked on the contacts page: they never call (the player can still dial them).
# Its own file, written by the UI process and read fresh at every check, because the contact book
# itself is rewritten by the game process from memory and would drop a flag set from outside.
BLOCKED_FILE = "radio_blocked.json"


def _blocked_path(folder: str, world: str | None) -> str:
    from src import worlds
    return worlds.scoped_path(os.path.join(folder, BLOCKED_FILE), world)


def load_blocked(folder: str, world: str | None = None) -> set[str]:
    try:
        with open(_blocked_path(folder, world), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return set()
    return {n for n in data if isinstance(n, str)} if isinstance(data, list) else set()


def set_blocked(folder: str, name: str, blocked: bool, world: str | None = None) -> set[str]:
    """Block or unblock one name; returns the new set. Raises OSError if the file cannot be written."""
    names = load_blocked(folder, world)
    if blocked:
        names.add(name)
    else:
        names.discard(name)
    path = _blocked_path(folder, world)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sorted(names), f, indent=1)
    os.replace(tmp, path)
    return names


@dataclass
class Offer:
    name: str
    dial_ref_id: str            # full hex form id ("" = cannot be dialled)
    reason: str                 # attack | pilot | checkin
    reason_text: str            # put in the prompt when the call connects
    day: float
    persona: dict = field(default_factory=dict)
    offered_at: float = 0.0
    key: str = ""               # what this call is about (one call per attack / pilot problem)
    world_id: str = ""          # the playthrough it rang in

    @property
    def urgent(self) -> bool:
        # attacks only: a missed fuel call that comes back is a pilot ringing again and again
        # about the same fuel
        return self.reason == "attack"

    def answered_by(self, dial_ref_decimal) -> bool:
        """The game's answer (the caller's form id, decimal) is this call's. A registry settler from a light
        plugin is matched by their full id: the six-digit ref_id is not the low bits of their form id."""
        try:
            mine = int(self.dial_ref_id or self.persona.get("settler_full") or self.persona.get("ref_id", ""), 16)
            return mine & 0xFFFFFF == int(str(dial_ref_decimal).strip()) & 0xFFFFFF
        except ValueError:
            return False


def papyrus_form_id(hex_id: str) -> str:
    """A form id as Papyrus can read it: a SIGNED 32-bit decimal. 'FF06EBC7' is above 2**31
    and does not survive "as int" in Papyrus; its negative twin is the same bits for Game.GetForm."""
    v = int(hex_id, 16) & 0xFFFFFFFF
    return str(v - 0x100000000 if v >= 0x80000000 else v)


def _parse_pilot(raw: str) -> dict:
    """'fuel:40|hull:22|state:0|aboard:0' -> {'fuel': 40, 'hull': 22, 'state': 0, 'aboard': 0}"""
    out = {}
    for part in (raw or "").split("|"):
        k, _, v = part.partition(":")
        try:
            out[k.strip()] = int(float(v))
        except ValueError:
            pass
    return out


# Why they rang, one angle per call. Told only "check in: how they are, what they are up to, maybe something on
# your mind", three callers in one afternoon opened the same way - how long it had been, and a joke about the
# player being eaten by a mirelurk. Each call now has something of its own to say, and the opener everyone
# reaches for is named.
CHECKIN_ANGLES = (
    "You have a piece of news from where you are - something that happened there this week - and that is what "
    "you called to tell.",
    "You want their opinion on something you are weighing up where you are - a job, a trade, a repair, a person - "
    "and you ask it straight out.",
    "You are on watch or between jobs and bored, and theirs was the voice you felt like hearing. Say so plainly.",
    "A trader or a traveller told you something about them, and you want to know if it is true.",
    "You want to know when they are next coming through where you are, and you have a reason to ask.",
    "Something they said the last time you talked has stuck with you (your memories above): pick it up from there.",
    "Ask after whoever is with them - by name if you know - and what the two of them are doing.",
    "The weather, or the state of the place you are in, is worth a word: open with that, then ask how they are.",
    "You have a small favour to ask, or something to pass on. Say what it is in one line.",
    "A plain hello and how are you, nothing clever, and let them talk.",
)


REAL_HOOK_CHANCE = 0.75        # with something real to ring about, three calls in four are about it


def checkin_text(name: str, days: float, rng=None, hooks=()) -> str:
    """The caller's reason: one drawn from the save's real events and state (src/call_hooks.py) when there are
    any, else one of the general angles."""
    when = f"{int(days)} days" if days >= 2 else "a while"
    roll = (rng or random).random()
    hooks = list(hooks or ())
    if hooks and roll < REAL_HOOK_CHANCE:
        angle = hooks[int(roll / REAL_HOOK_CHANCE * len(hooks)) % len(hooks)]
    else:
        if hooks:
            # the rest of the roll spread over all the general angles - as it was, only the last quarter of
            # them could come up when there was something real to ring about
            roll = (roll - REAL_HOOK_CHANCE) / (1.0 - REAL_HOOK_CHANCE)
        angle = CHECKIN_ANGLES[int(roll * len(CHECKIN_ANGLES)) % len(CHECKIN_ANGLES)]
    return (f"You are radioing the player on your own initiative - nobody asked you to. You have not seen or "
            f"talked to them for {when}. {angle} Open the call the way you would start a radio call, in your own "
            f"words and your own voice. Do not open with how long it has been, and no joke about them being "
            f"dead, eaten or in trouble - that is what every caller says.")


KEY_CALL_FOR_HELP = "mantella_call_for_help"      # custom context value while an answered attack call is up


def help_call_line(offer) -> str:
    """The caller rang for help: they stay where the trouble is and the player comes to them.
    Without this a caller told "we're heading there" answered OnMyWay and walked away from the
    settlement under attack."""
    if offer is None or getattr(offer, "reason", "") != "attack":
        return ""
    return (f"You are the one who rang for help: {offer.reason_text.strip()} You are there and you stay "
            "there to hold it; the player is coming to you, not you to them. Never use OnMyWay on this "
            "call and never say you are setting off. If the player says they are on their way, tell them "
            "what you see, how many you face and how long you can hold. If you have already set off "
            "towards the player, turn back now: begin your reply with 'StayPut:' and say you are heading "
            "back to hold the place.")


def attack_text(place: str, step: str, names: list[str], alive: int) -> str:
    from src.distress_beacon import who
    if step == "attack":
        what = f"is under attack right now by {who(names)}" + (f", about {alive} of them" if alive > 1 else "")
    else:
        what = "is about to be attacked - hostiles have been seen closing in"
    return (f"You are radioing the player urgently: {place} {what}. You are there, or have just heard "
            f"it from there. Tell them and ask for help, in your own words - short and urgent.")


def pilot_text(hull: int, fuel: int) -> str:
    trouble = []
    if hull and hull <= PILOT_HULL_LOW:
        trouble.append(f"the aircraft is badly damaged (hull at about {hull}%)")
    if fuel and fuel <= PILOT_FUEL_LOW:
        trouble.append(f"fuel is nearly gone (about {fuel} left)")
    return (f"You are the player's vertibird pilot, radioing them about the aircraft: "
            f"{' and '.join(trouble) or 'something is wrong with it'}. Tell them plainly and ask what they "
            f"want you to do.")


def aircraft_on_call(status: tuple[dict, float] | None, now: float) -> str:
    """The pilot on the radio has no aircraft chart (the game sends it only when they are in
    the conversation); this is the last reading the call check took. Says how old it is and what it
    does not cover, so the pilot gives these figures or none."""
    if not status:
        return ("You have no gauge reading with you on this call. If asked for fuel or damage figures, "
                "say you would have to check the gauges - never give a number.")
    p, at = status
    age = max(0, int((now - at) // 60))
    parts = []
    if "fuel" in p:
        parts.append(f"the fusion core in use is at {p['fuel']}%")
    if "cores" in p:
        n = p["cores"]
        parts.append("no spare fusion core in the hold" if n == 0 else
                     f"{n} spare fusion core{'s' if n != 1 else ''} in the hold")
    if "hull" in p:
        parts.append(f"the hull is at {p['hull']}%")
    when = "just now" if age < 2 else f"about {age} minutes ago"
    spares_note = ("The aircraft switches to a spare core by itself when the core in use runs dry, so "
                   "with spares in the hold a low core is no emergency. "
                   if "cores" in p else
                   "Spare fusion cores in the cargo are not counted in that figure - the aircraft switches to "
                   "a spare by itself when the core in use runs dry, so with spares aboard a low figure is no "
                   "emergency. ")
    return (f"Your last look at the gauges ({when}): {', '.join(parts) or 'nothing readable'}. "
            + spares_note +
            "These are the only figures you have: give them as they are, never a different "
            "number, and if the player knows more (a refuel) take their word for it.")


def aircraft_on_call_key(text: str | None) -> str | None:
    """The text without its age, for the prompt-rebuild comparison: with
    the age in, the pilot's prompt was rebuilt every minute of a call."""
    if not text:
        return text
    return re.sub(r"\((just now|about \d+ minutes ago)\)", "(...)", text)


class IncomingCalls:
    _offer_world = ""      # the playthrough of the last check: whose block list applies when it is answered

    def __init__(self, folder: str, rng: random.Random | None = None,
                 checkin_days: float = CHECKIN_DAYS, calls_per_day: int = MAX_CALLS_PER_DAY) -> None:
        self._folder = folder
        self.checkin_days = float(checkin_days)
        self.calls_per_day = int(calls_per_day)
        self._path = os.path.join(folder, FILE_NAME)
        self._lock = threading.Lock()
        self._rng = rng or random.Random()
        # (world_id, day, followers, caller) -> reasons to ring drawn from the save (src/call_hooks.py)
        self.hooks_for = None
        self._state = self._load()
        self.pending: Offer | None = None
        self.last_pilot_status: tuple[dict, float] | None = None

    # --- state -------------------------------------------------------------------------
    def _load(self) -> dict:
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        tmp = self._path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=1)
            os.replace(tmp, self._path)
        except OSError as e:
            logger.warning(f"Incoming calls: could not save {self._path}: {e}")

    def _world(self, world_id: str) -> dict:
        return self._state.setdefault(world_id or "default", {"calls": [], "talked": {}, "missed": {}, "done": []})

    def note_talked(self, names: list[str], day: float, world_id: str = "") -> None:
        """Contacts in a conversation with the player on this game day (called per request; saves on change)."""
        if not names or not day:
            return
        with self._lock:
            if self.pending is not None and self.pending.name in names:
                # face to face with the one whose call is ringing: that is the talk the call was for
                logger.log(23, f"Incoming call from {self.pending.name} withdrawn: talking face to face")
                self.pending = None
            w = self._world(world_id)
            changed = False
            for n in names:
                # standing in front of the player: the game finds them, whatever it reported before
                if w.get("unresolved_refs", {}).pop(n, None) is not None:
                    changed = True
                if w["talked"].get(n, -1) < int(day):
                    w["talked"][n] = int(day)
                    changed = True
            if changed:
                self._save()

    def withdraw(self, name: str, why: str) -> None:
        """The offer ringing for this caller, if there is one, is gone: no missed call, no retry."""
        with self._lock:
            if self.pending is not None and self.pending.name == (name or "").strip():
                logger.log(23, f"Incoming call from {self.pending.name} withdrawn: {why}")
                self.pending = None

    def mark_unresolved(self, name: str, world_id: str = "") -> None:
        """The game found no actor for this registry settler's id: never offered as a caller again
        in this world, and an offer still ringing for them is withdrawn."""
        name = (name or "").strip()
        if not name:
            return
        with self._lock:
            w = self._world(world_id)
            bad = w.setdefault("unresolved", [])
            if name not in bad:
                bad.append(name)
                self._save()
            # a contact: the id the game could not find. The contact stays out until the book holds
            # another id for them, which a meeting face to face writes
            if self.pending is not None and self.pending.name == name and self.pending.dial_ref_id:
                w.setdefault("unresolved_refs", {})[name] = self.pending.dial_ref_id
                self._save()
            if self.pending is not None and self.pending.name == name:
                logger.log(23, f"Incoming call from {name} withdrawn: the game found no actor for them")
                self.pending = None
        logger.log(23, f"Incoming calls: no actor for {name} - not offered again")

    def take_missed(self, name: str, world_id: str = "") -> str:
        """'You radioed the player ... they did not pick up' once, for a conversation with this contact."""
        with self._lock:
            w = self._world(world_id)
            m = w["missed"].pop(name, None)
            if m is None:
                return ""
            self._save()
        return (f"Earlier {name} radioed the player ({m.get('reason_short', 'to talk')}) and they did not "
                f"pick up; {name} may mention it.")

    # --- the offer -----------------------------------------------------------------------
    def _expire(self, now: float, world_id: str) -> None:
        o = self.pending
        if o and now - o.offered_at > ANSWER_WINDOW_SECONDS + 15:
            if not o.dial_ref_id:
                # A registry settler: the game may have found no actor for the six-digit id
                # (another load index, a settler from an earlier playthrough) and rung nobody.
                # Treated as missed, the bell came back every two game hours for the whole
                # attack and the settler later "remembered" a call they never made. One
                # offer per attack, no missed call; a settler the game could not find at all
                # is reported back and never offered again (mark_unresolved).
                logger.log(23, f"Incoming call from {o.name} ({o.reason}) not answered - a settler, not offered again this time")
                self.pending = None
                return
            logger.log(23, f"Incoming call from {o.name} ({o.reason}) not answered - missed")
            # the playthrough the call rang in, not the one of the check that noticed it went unanswered
            w = self._world(getattr(o, "world_id", "") or world_id)
            short = {"attack": "about the attack", "pilot": "about the aircraft", "checkin": "to check in"}[o.reason]
            w["missed"][o.name] = {"day": o.day, "reason": o.reason, "reason_short": short}
            if o.urgent:
                # an urgent call may come again later; a check-in does not
                w["done"] = [d for d in w["done"] if d.get("key") != o.key]
                w.setdefault("retry_after", {})[o.key] = o.day + RETRY_URGENT_DAYS
            self._save()
            self.pending = None

    def answer(self, dial_ref_decimal: str, now: float) -> Offer | None:
        """The player used the handset while this caller rang: the offer, or None if it was not theirs or is too old."""
        o = self.pending
        if o is None or now - o.offered_at > ANSWER_WINDOW_SECONDS + 15:
            return None
        if o.name in load_blocked(self._folder, self._offer_world):
            # blocked while it rang: the handset does not connect them
            logger.log(23, f"Incoming call from {o.name} not connected: blocked")
            self.pending = None
            return None
        if not o.answered_by(dial_ref_decimal):
            return None
        self.pending = None
        logger.log(23, f"Incoming call from {o.name} answered")
        return o

    def decide(self, check: dict, contacts: dict, registry_entries: list, now: float,
               world_id: str = "", player_at: str = "") -> Offer | None:
        """One caller for this check, or None. contacts = the contact book {name: entry};
        registry_entries = settler registry identities (for an attack with no contact there)."""
        self._offer_world = world_id
        blocked = load_blocked(self._folder, world_id)
        everyone = contacts                         # the check-in clocks keep running for blocked contacts
        if blocked:
            contacts = {n: e for n, e in contacts.items() if n not in blocked}
            registry_entries = [i for i in registry_entries if getattr(i, "assigned_name", "") not in blocked]
        with self._lock:
            # before the ring can count as missed: a blocked caller leaves no missed call either
            if self.pending is not None and self.pending.name in blocked:
                logger.log(23, f"Incoming call from {self.pending.name} dropped: blocked")
                self.pending = None
            self._expire(now, world_id)
            if self.pending is not None:
                return None
            try:
                day = float(check.get("mantella_game_days") or 0)
            except (TypeError, ValueError):
                day = 0.0
            if day <= 0:
                return None
            w = self._world(world_id)
            following = {n.strip() for n in str(check.get("mantella_followers", "")).split("|") if n.strip()}
            seen_before = dict(w["talked"])
            # people last seen in another playthrough do not call in this one
            here = world_id or "default"
            contacts = {n: e for n, e in contacts.items() if e.get("last_seen_world", "") in ("", here)}
            everyone = {n: e for n, e in everyone.items() if e.get("last_seen_world", "") in ("", here)}
            registry_entries = [i for i in registry_entries
                                if getattr(i, "last_seen_world", "") in ("", here)]
            # nor does a contact whose id the game found nobody behind, while the book still holds that id
            lost = w.get("unresolved_refs", {})
            if lost:
                contacts = {n: e for n, e in contacts.items() if lost.get(n) != e.get("dial_ref_id")}
                everyone = {n: e for n, e in everyone.items() if lost.get(n) != e.get("dial_ref_id")}
            offer = (self._attack(check, contacts, registry_entries, following, day, w)
                     or self._pilot(check, contacts, day, w, now)
                     or self._checkin(everyone, following, day, w, blocked, world_id, player_at))
            if offer is None:
                if w["talked"] != seen_before:      # companions seen for the first time: their clock starts now
                    self._save()
                return None
            offer.offered_at = now
            offer.world_id = world_id
            self.pending = offer
            if not offer.urgent:
                w["calls"].append(int(day))
            w["done"].append({"key": offer.key, "day": day})
            w["calls"] = w["calls"][-20:]
            w["done"] = w["done"][-50:]
            self._save()
            logger.log(23, f"Incoming call: {offer.name} ({offer.reason}) - {offer.key}")
            return offer

    def _done(self, w: dict, key: str, day: float) -> bool:
        if any(d.get("key") == key for d in w["done"]):
            return True
        return day < w.get("retry_after", {}).get(key, 0)

    def _reachable(self, entry: dict) -> bool:
        return bool(entry.get("dial_ref_id")) and not entry.get("unreachable")

    def _attack(self, check, contacts, registry_entries, following, day, w) -> Offer | None:
        from src.distress_beacon import parse
        state = parse(check.get("mantella_skk_attack"))
        if not state or not state[0] or not state[1]:
            return None
        step, place, names, alive = state
        key = f"attack:{place}:{int(day)}"
        if self._done(w, key, day):
            return None
        for name, e in contacts.items():
            if (e.get("last_seen") == place and name not in following and self._reachable(e)):
                return Offer(name, e["dial_ref_id"], "attack", attack_text(place, step, names, alive), day,
                             persona=radio_persona(name, e), key=key)
        unresolved = set(w.get("unresolved", []))
        for ident in registry_entries:
            if getattr(ident, "assigned_name", "") in unresolved:
                continue
            if getattr(ident, "last_seen_settlement", "") == place and getattr(ident, "ref_id", ""):
                # the full id with its load index when the registry has it: for a settler from a light
                # (FE) plugin the six digits keep only the last three of the record, and neither form the
                # game is sent could find them
                full = str(getattr(ident, "console_ref_id", "") or "").strip().upper()
                full = full if len(full) == 8 and all(ch in "0123456789ABCDEF" for ch in full) else ""
                persona = {"name": ident.assigned_name, "voice_model": ident.voice_model, "bio": ident.bio,
                           "ref_id": ident.ref_id, "dial_ref_id": "", "settler_ref": ident.ref_id,
                           "settler_full": full,
                           "gender": ident.gender, "is_companion": False, "is_pilot": False}
                return Offer(ident.assigned_name, "", "attack", attack_text(place, step, names, alive), day,
                             persona=radio_persona(ident.assigned_name, persona), key=key)
        return None

    def _pilot(self, check, contacts, day, w, now: float = 0.0) -> Offer | None:
        p = _parse_pilot(check.get("mantella_pilot_status", ""))
        if p:
            # kept for the call itself: on the radio the pilot otherwise has no figures at all and
            # invents them - see aircraft_on_call()
            self.last_pilot_status = (dict(p), time.time())
        if not p or p.get("aboard"):
            return None
        hull, fuel = p.get("hull", 100), p.get("fuel", 100)
        # a low core in use with spares in the hold is no call: the aircraft loads
        # a spare by itself. Scripts v113 send "cores"; without it (older scripts) the old rule.
        spares = p.get("cores")
        low_hull = 0 < hull <= PILOT_HULL_LOW
        low_fuel = 0 <= fuel <= PILOT_FUEL_LOW and "fuel" in p and not (spares is not None and spares > 0)
        if not (low_hull or low_fuel):
            return None
        kind = "hull" if low_hull else "fuel"
        # once per PILOT_COOLDOWN_SECONDS of real time per problem, a reminder rather than nagging;
        # a game day passes in about an hour of play
        last = w.setdefault("pilot_last", {}).get(kind)
        if last is not None and now - last < PILOT_COOLDOWN_SECONDS:
            return None
        # the pilot of the aircraft that was measured (scripts v91 send its pilot's form id);
        # without it, the first pilot in the book as before
        pilot_ref = p.get("pilot")
        pilots = [(n, e) for n, e in contacts.items() if e.get("is_pilot") and self._reachable(e)]
        if pilot_ref is not None:
            # the measured aircraft's own pilot or nobody: otherwise one pilot could call about
            # another pilot's aircraft when that pilot is not in the book
            pilots = [(n, e) for n, e in pilots
                      if (int(e["dial_ref_id"], 16) & 0xFFFFFF) == (int(pilot_ref) & 0xFFFFFF)]
        if not pilots:
            return None
        name, e = pilots[0]
        w["pilot_last"][kind] = now
        return Offer(name, e["dial_ref_id"], "pilot", pilot_text(hull if low_hull else 0, fuel if low_fuel else 0),
                     day, persona=radio_persona(name, e), key=f"pilot:{kind}:{int(now)}")

    def _checkin(self, contacts, following, day, w, blocked=frozenset(), world_id: str = "",
                 player_at: str = "") -> Offer | None:
        if self.checkin_days <= 0 or self.calls_per_day <= 0:
            return None                     # check-ins switched off; the clocks below still run
        if sum(1 for d in w["calls"] if d == int(day)) >= self.calls_per_day:
            return None
        due = []
        for name, e in contacts.items():
            if not e.get("is_companion") or name in following or not self._reachable(e):
                continue
            last = w["talked"].get(name)
            if last is None:
                # first time this contact is seen in this game: start counting from today
                w["talked"][name] = int(day)
                continue
            # a blocked contact is never the caller, but their clock runs: unblocked, they are where they would be
            if name in blocked:
                continue
            # nobody radios to check in from the settlement the player is standing in
            if player_at:
                from src.call_hooks import _same_place
                if _same_place(e.get("last_seen", ""), player_at):
                    continue
            if day - last >= self.checkin_days and not self._done(w, f"checkin:{name}:{int(day)}", day):
                due.append((day - last, name, e))
        if not due or self._rng.random() > CHECKIN_CHANCE:
            return None
        gap, name, e = max(due)
        hooks: list[str] = []
        if self.hooks_for is not None:
            try:
                hooks = list(self.hooks_for(world_id, day, following, name, e.get("last_seen", "")) or [])
            except Exception as why:
                logger.debug(f"Call hooks not read: {why}")
        return Offer(name, e["dial_ref_id"], "checkin", checkin_text(name, gap, self._rng, hooks), day,
                     persona=radio_persona(name, e), key=f"checkin:{name}:{int(day)}")
