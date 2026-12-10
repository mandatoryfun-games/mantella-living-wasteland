"""Make a vertibird flight readable to the characters aboard.

The flying branch in game_manager replaced every in-game event with one fixed
sentence. That killed the noise but also killed the signal: a Super Mutant
Warlord shooting the vertibird down never reached the prompt, and the one
sentence never changed, so nobody had anything new to say between takeoff and
landing.

Three narrow helpers, kept out of game_manager so each is testable on its own.
"""
import re

from src.event_cooldown import should_report

# "Super Mutant Warlord hit Personal Vertibird with Pipe."
_HIT = re.compile(r"^(?P<attacker>.+?) hit (?P<target>.+?) with (?P<weapon>.+?)\.?\s*$")

# One report per attacker per engagement. Long enough that a firefight is a
# single line, short enough that a second ambush later in the flight still
# registers.
COMBAT_COOLDOWN = 90.0


def collapse_combat(events: list[str], allies=()) -> list[str]:
    """One line per attacker, however many times they connect.

    A fight arrives as one event per hit - fifteen in a single engagement was
    observed - and the generic cooldown cannot help because the weapon name is
    part of the text, so every weapon swap is a fresh key. Keying on the
    attacker and target instead means the first hit is reported and the rest of
    the burst is silent.

    `allies` are the NPCs in the conversation - companions at the player's
    side by definition. One of them connecting with the player (or another
    ally) is splash damage, not an attack: "<companion> hit the player with
    Missile Launcher" must not collapse to "<companion> is attacking the
    player", or the companion reads it and protests.
    """
    ally_names = {str(a).strip().lower() for a in (allies or ()) if a}
    out: list[str] = []
    # These are handed whatever the game sent, including nothing at all.
    for event in events or []:
        if not event:
            continue
        m = _HIT.match(event.strip())
        if not m:
            out.append(event)
            continue
        attacker = m.group("attacker").strip()
        target = m.group("target").strip()
        # Deliberately excludes the weapon: that is what defeated the old key.
        if not should_report(f"combat:{attacker.lower()}->{target.lower()}",
                             cooldown=COMBAT_COOLDOWN):
            continue
        friendly = (attacker.lower() in ally_names
                    and (target.lower() == "the player" or target.lower() in ally_names))
        if friendly:
            weapon = m.group("weapon").strip()
            out.append(f"{attacker}'s {weapon} caught {target} in the crossfire by accident. "
                       f"Friendly fire in the fight, not an attack on {target}.")
        else:
            out.append(f"{attacker} is attacking {target}.")
    return out


# FPV builds its vertibird seats out of power-armour furniture, so boarding
# reports "sat down on a Power Armor". Untrue on the ground and absurd when the
# character is already wearing a suit.
_SAT = re.compile(r"^(?P<who>.+?) sat down on a(?:n)? Power Armor\.?\s*$", re.I)
_STOOD = re.compile(r"^(?P<who>.+?) stopped interacting with Power Armor\.?\s*$", re.I)
# The PLAYER's furniture event is worded differently by the listener script
# ("The player rested on / used a(n) <furniture>.") and never matched _SAT,
# so the player boarding was silently dropped by the seat filter.
_PLAYER_SAT = re.compile(
    r"^The player rested on / used a" + chr(92) + "(n" + chr(92) + ") "
    r"(?P<what>[^.]*(?:Power Armor|Vertibird)[^.]*)" + chr(92) + ".?" + chr(92) + "s*$", re.I)


def rewrite_seat_events(events: list[str], is_flying: bool) -> list[str]:
    """Say 'took their seat' while airborne; leave real power armour alone."""
    if not is_flying:
        return [e for e in (events or []) if e]
    # Boarding is reported many times over - seven in one observed batch - so
    # identical lines are collapsed. Order is preserved; only exact repeats go.
    out, seen = [], set()
    for event in events or []:
        if not event:
            continue
        sat = _SAT.match(event.strip())
        stood = _STOOD.match(event.strip())
        player_sat = _PLAYER_SAT.match(event.strip())
        if player_sat:
            line = "The player took their seat in the vertibird."
        elif sat:
            line = f"{sat.group('who')} took their seat in the vertibird."
        elif stood:
            line = f"{stood.group('who')} left their seat."
        else:
            out.append(event)
            continue
        if line not in seen:
            seen.add(line)
            out.append(line)
    return out


# Each line has a {place} slot for the BIG area - the worldspace, from
# ObjectReference.GetWorldSpace(). Not the location Papyrus reports for normal
# play: that is settlement-level ("Graygarden", "Egret Tours Marina") and churns
# constantly while flying over them. A worldspace changes only at a DLC
# boundary, which is the granularity that reads correctly from the air.
_FLIGHT_LINES = [
    "You and the player are riding together in a vertibird{over}. The ground is "
    "far below and the rotors are loud.",
    "The vertibird drones on{over}. Wind pulls at the open doorway and the "
    "ground slides past underneath.",
    "You are still in the air{over}. The engine noise makes conversation an "
    "effort, and there is nothing to do but wait.",
    "The vertibird banks slightly{over}. Ruins and scrub pass below, small with "
    "distance.",
]


def flight_line(index: int, place: str = "") -> str:
    """The flight description, varying so it is not the same sentence forever.

    `place` is the worldspace name and may be absent - older Papyrus builds do
    not send one - in which case the sentence has to read naturally without it,
    hence the slot rather than a suffix.
    """
    template = _FLIGHT_LINES[index % len(_FLIGHT_LINES)]
    place = (place or "").strip()
    return template.format(over=f" over {place}" if place else "")

class FlightTransition:
    """Emit a line on the frame the vertibird leaves or reaches the ground.

    The flight line states an ongoing condition, which an NPC stops noticing.
    The change is the newsworthy part, so it is reported exactly once.

    The very first observation is silent: a conversation that opens mid-flight
    has no takeoff to report.
    """

    TAKEOFF = "The vertibird has taken off and is now in the air."
    LANDED = "The vertibird has landed and is back on the ground."

    def __init__(self, takeoff: str | None = None, landed: str | None = None):
        # Overridable lines: the unmanned tracker (bird on a mission without
        # the player) words its reports differently.
        if takeoff:
            self.TAKEOFF = takeoff
        if landed:
            self.LANDED = landed
        self._was_flying = None

    @property
    def was_flying(self):
        """The state as of the LAST observation (None before the first).
        The unmanned wiring needs the manned tracker's PREVIOUS state: on the
        landing batch both flags drop together, so gating on the current
        batch's is_flying no longer suppresses and two contradictory landing
        lines went out."""
        return self._was_flying

    def observe(self, is_flying) -> str:
        if is_flying is None:
            # The batch carried no context values - it says nothing about
            # flight, so it must not be read as "on the ground".
            return ""
        is_flying = bool(is_flying)
        previous, self._was_flying = self._was_flying, is_flying
        if previous is None or previous == is_flying:
            return ""
        return self.TAKEOFF if is_flying else self.LANDED

def once_per_gift(events):
    """Identical gift notices in one batch told once (a single hand-over can arrive as
    several copies - one per copy of the effect script on the actor - and the NPC would thank
    the player more than once). Only gift lines: other repeats are counted elsewhere."""
    out, seen = [], set()
    for e in events or []:
        if isinstance(e, str) and e.startswith(("The player handed ", "The player took from ")):
            if e in seen:
                continue
            seen.add(e)
        out.append(e)
    return out


def drop_malformed_events(events):
    """Remove combat events whose actor name is missing.

    An explosion or scripted hit can report with an empty aggressor, arriving
    as " damaged <companion>." or "  hit the player with Missile Launcher.". The hit
    itself is still news - someone got hurt - only the attribution is missing,
    so these are rewritten with an anonymous subject rather than dropped.

    BENIGN spell contacts the engine reports as hits ARE dropped: an
    Automatron's healing cloak arrived as "hit the player with
    DLC01EnchBot_Cloak_HealSpell", which reads as the bot attacking.
    """
    import re
    benign = re.compile(r"hit .* with .*(heal|repair)", re.I)
    nameless = re.compile(r"^\s*(damaged|hit|attacked|killed)\b")
    armed = re.compile(r"\bwith \S")
    out = []
    for e in events or []:
        if not e:
            continue
        e = e or ""
        if benign.search(e):
            continue
        if nameless.match(e):
            # A named weapon implies an attacker exists - "an unseen enemy"
            # is accurate. Bare "damaged" could be fire, a trap or a fall,
            # so it stays "Something" rather than inventing an enemy.
            subject = "An unseen enemy " if armed.search(e) else "Something "
            e = subject + e.strip()
        out.append(e.strip())
    return out


# "Personal Vertibird damaged <companion>." - the player's own aircraft
# clipping a companion while it manoeuvres. The game reports it exactly like
# an assault, and it is the PLAYER's vertibird flown by the PLAYER's pilot,
# so a companion reading that concludes they were attacked (a few seconds
# of clipping can produce half a dozen of these).
_OWN_VEHICLE_DAMAGE = re.compile(
    r"^\s*(?P<vehicle>[\w' -]*vertibird)\s+damaged\s+(?P<victim>.+?)\.?\s*$",
    re.I)

# One report per person per engagement. Being clipped repeatedly is one
# event, not six.
OWN_VEHICLE_DAMAGE_COOLDOWN = 120.0


def soften_own_vehicle_damage(events, now: float | None = None) -> list[str]:
    """Report the player's vertibird hurting a companion as the accident it is.

    Not dropped - a companion getting hurt is real news and they should have
    something to say about it. It just stops reading as an attack, and stops
    repeating.
    """
    out: list[str] = []
    for event in events or []:
        if not event:
            continue
        match = _OWN_VEHICLE_DAMAGE.match(str(event))
        if not match:
            out.append(event)
            continue
        victim = match.group("victim").strip()
        if not should_report(f"vertibird_bump:{victim.lower()}", now=now,
                             cooldown=OWN_VEHICLE_DAMAGE_COOLDOWN):
            continue
        out.append(
            f"The vertibird clipped {victim} while manoeuvring and hurt them. "
            f"It was an accident of flying too close, not an attack by anyone.")
    return out


# Anything that is about the AIRCRAFT rather than about the ground going past
# underneath. Boarding and leaving matter to the people aboard; a firefight a
# kilometre below does not.
_ABOARD_MARKERS = ("vertibird", "took their seat", "stood up from")


def overheard_while_airborne(overheard, airborne: bool) -> list[str]:
    """Overheard game dialogue obeys the flight gate like every other event.

    In flight no ground event reaches the prompt, but the pilot's combat
    barks while the door gun works ("What the...!?", "Find 'em!") would
    arrive as overheard lines, appended after the gate, and companions would
    react to a fight on the ground. Aboard, the people worth hearing are
    in the conversation already; what the capture hears is the aircraft.
    """
    if airborne:
        return []
    return list(overheard or [])


# Actor.GetFlyingState() on the aircraft, sent by the game as
# mantella_vertibird_flying_state: 0 grounded, 1 taking off, 2 cruising,
# 3 hovering, 4 landing. None = an older script that does not send it.
GROUNDED, TAKING_OFF, CRUISING, HOVERING, LANDING = 0, 1, 2, 3, 4


def journey_line(origin: str | None, destination: str | None,
                 flying_state: int | None = None, landed: bool = False) -> str:
    """The one thing worth saying while aboard: where from, where to.

    Flying from A to B, all anyone aboard needs to know is A and B. The
    worldspaces crossed on the way are noise - a vertibird covers a lot of
    them - and so is combat on the ground, which is stale before anybody
    finishes a sentence about it.

    The seat is the only reliable "aboard" signal, and it is set before
    the wheels leave the pad - so "in the air" could be said while parked
    and companions would admire the view. The engine's
    flying state settles it when the game sends one.
    """
    a = (origin or "").strip()
    b = (destination or "").strip()
    # The destination is only the CURRENT location, and for the first
    # seconds of a flight that is still the origin: "flying from A to A"
    # reads as flying back. Same place = destination not known yet.
    if a and b and a.lower() == b.lower():
        b = ""
    if flying_state == GROUNDED and landed:
        # Grounded AFTER the flight, still in the seat: the wheels are at the
        # destination, not the origin. Without this the landing poll reads
        # "on the ground at A, bound for B. It has not taken off" with the
        # aircraft parked at B, and the pilot insists they never left.
        here = b or a
        where = f" at {here}" if here else ""
        left = f" after the flight from {a}" if a and b else ""
        return (f"The vertibird has landed{where}{left}. You are still seated "
                f"aboard, on the ground.")
    if flying_state == GROUNDED:
        where = f" at {a}" if a else ""
        bound = f", bound for {b}" if b else ""
        return (f"You are seated in the vertibird on the ground{where}{bound}. "
                f"It has not taken off.")
    if flying_state == TAKING_OFF:
        where = f" from {a}" if a else ""
        bound = f", bound for {b}" if b else ""
        return f"The vertibird is taking off{where}{bound}."
    if flying_state == LANDING:
        where = f" at {b}" if b else (f", having left {a}" if a else "")
        return f"The vertibird is coming in to land{where}."
    if a and b:
        return (f"You are aboard the vertibird in the air, flying from {a} "
                f"to {b}.")
    if a:
        return f"You are aboard the vertibird in the air, having left {a}."
    if b:
        return f"You are aboard the vertibird in the air, heading for {b}."
    return "You are aboard the vertibird, in the air between settlements."


def remaining_line(remaining_m: int, total_m: int = 0, flying_state: int | None = None) -> str:
    """How far the destination still is, to follow the journey line while
    the aircraft is up. "" on the ground, while landing, or when the game
    sends no distance (scripts before v77).

    The journey line alone says "flying from A to B" for the whole flight,
    and the pilot would announce the descent and touchdown far too early."""
    if remaining_m is None or remaining_m < 0 or flying_state in (GROUNDED, LANDING):
        return ""
    if remaining_m < 1000:
        left = f"{max(remaining_m, 50) // 50 * 50} m"
    else:
        left = f"{remaining_m / 1000:.1f} km"
    whole = ""
    if total_m and total_m >= 400 and total_m >= remaining_m:
        done = round(100 * (total_m - remaining_m) / total_m / 10) * 10
        whole = f" of about {total_m / 1000:.1f} km - roughly {done}% of the way there"
    return (f" Still {left} to go{whole}. This figure comes from the aircraft's instruments and is "
            f"the answer to 'how far' or 'how long'. Nobody aboard announces the approach, the descent "
            f"or the landing until this section says the vertibird is coming in to land.")


def landing_line(location: str | None) -> str:
    """The first ground poll after a flight: where the aircraft set down.

    Held location notices in flight are right, but they left the landing
    itself unsaid - the place does not change after touchdown, so NPCs
    could only guess where they were.
    """
    where = (location or "").strip()
    if where:
        return f"The vertibird has set down at {where}. You are on the ground at {where} now."
    return "The vertibird has set down. You are on the ground now."


def events_while_airborne(events, origin: str | None,
                          destination: str | None,
                          flying_state: int | None = None,
                          landed: bool = False) -> list[str]:
    """Everything an NPC should know while aboard the aircraft.

    The journey, plus anything about the aircraft itself. Nothing else.
    The journey line is kept first so the caller can lift it out: game
    events are deduplicated against the game's cumulative
    array, and a line that is the same every poll counts as already
    delivered - it belongs in the prompt as a standing section, not here.
    """
    kept = [journey_line(origin, destination, flying_state, landed=landed)]
    for event in events or []:
        text = str(event or "")
        if any(marker in text.lower() for marker in _ABOARD_MARKERS):
            kept.append(event)
    return kept


# (scripts v199) who the aircraft carries, by their names in the game, "|"-joined - asked of the aircraft with every
# request. The flags sent with each person came only with a full rebuild, and a pilot flying the aircraft was told
# "nobody here is aboard it".
KEY_RIDERS = "mantella_vb_riders"

# the aircraft's values a request carries (scripts v198/v199), kept from one request to the next
AIRCRAFT_KEYS = ("mantella_vertibird_airborne", "mantella_vertibird_flying_state", "mantella_player_aboard_vertibird",
                 "mantella_is_flying", "mantella_vertibird_destination", "mantella_vertibird_remaining",
                 "mantella_location_now", KEY_RIDERS)


def riders(values: dict | None) -> set[str] | None:
    """The names the aircraft carries, or None when the request did not say."""
    if not values or KEY_RIDERS not in values:
        return None
    return {n.strip().lower() for n in str(values.get(KEY_RIDERS) or "").split("|") if n.strip()}


def just_ordered_line(aboard: bool, location: str | None, what: str) -> str:
    """The standing line on the turn the word or an order was given, the aircraft still on the ground: the line it
    replaces said "waits for the player's word, you are not taking off" next to the event "it takes off now"."""
    where = (location or "").strip()
    at = f" at {where}" if where else ""
    if aboard:
        return f"You are seated in the vertibird{at}. The player has just given the word - {what}: it lifts off now."
    return (f"The player is on the ground{at}. The player has just given the order - {what}: the aircraft carries it "
            f"out now. The next report here says where it is.")


def call_aircraft_state(flying_state: int | None, destination: str = "") -> str:
    """The pilot on the radio, told what her aircraft is doing now. Empty when the request did not say."""
    if flying_state is None or flying_state < 0:
        return ""
    bound = f", bound for {destination}" if destination else ""
    if flying_state == GROUNDED:
        return "Your vertibird is on the ground."
    if flying_state == TAKING_OFF:
        return f"Your vertibird is taking off{bound}."
    if flying_state == LANDING:
        return "Your vertibird is coming in to land."
    return f"Your vertibird is in the air{bound}."


class AboardWhileUp:
    """The player aboard the vertibird, as the game reports it with every request - held only while the aircraft is
    in the air: nobody steps out of a flying aircraft, so a false reading up there (a worldspace jump re-seats the
    player) is no landing. On the ground the game's word stands at once: held for a few requests after the player
    got out, the pilot was still told they sat aboard."""

    def __init__(self) -> None:
        self.__aboard = False

    def update(self, raw_aboard: bool, aircraft_up: bool) -> bool:
        self.__aboard = bool(raw_aboard) or (self.__aboard and bool(aircraft_up))
        return self.__aboard

    @property
    def aboard(self) -> bool:
        """As it stands, for a request that did not say (a start by voice from older scripts): not "got out"."""
        return self.__aboard


SUMMONS_TAKEOFF = "The vertibird you called has taken off and is on its way here."
SUMMONS_LANDED = "The vertibird you called has landed here."


class PickupWatch:
    """Remembers, for the length of one unmanned flight, that the bird is
    flying to the PLAYER: FPV's destination marker sits in the player's own
    location then (the smoke-grenade recall). Remembered rather than read
    at the time, because on the landing poll the destination is already
    cleared (destination "", state 0), and the landing line would say "at
    its destination", read as the companions themselves having arrived."""

    def __init__(self) -> None:
        self._pickup = False
        self._order: str | None = None

    def observe(self, airborne, destination, player_location, aboard: bool = False,
                order: str | None = None) -> bool:
        """Called every poll. True while the current flight is a pickup,
        and once more on the landing poll; then forgotten.

        Never while the player is aboard: on arrival the player's location
        IS the destination, and the landing read "The vertibird you called
        has landed here" to the people who had just flown in on it.

        `order` is the last order the player gave the aircraft (src/pending_actions). A patrol
        or orbit over the player's own spot has the player's location as its destination too,
        and would read as "the vertibird you called ... is on its way here", with the
        companions then talking as if aboard. Only a pickup, or a flight
        the player did not order (the smoke grenade), is a pickup."""
        if aboard:
            self._pickup = False
            return False
        if not airborne:
            was, self._pickup = self._pickup, False
            self._order = None
            return was
        if self._order is None and order:
            self._order = str(order).strip().lower()
        if self._order and self._order != "pickup":
            return False
        dest = str(destination or "").strip().lower()
        here = str(player_location or "").strip().lower()
        if dest and here and dest == here:
            self._pickup = True
        return self._pickup


def aboard_wording(line: str, tracker: "FlightTransition") -> str:
    """The unmanned tracker's line when the player is in fact ABOARD.

    The manned tracker follows FPVFlyingStatus, which is manual flight
    only, so a passenger flight with the pilot at the stick is reported by
    the unmanned tracker: "taken off on its mission" with the player in the
    back seat. Aboard, it is simply the
    aircraft taking off or landing."""
    if line == tracker.TAKEOFF:
        return FlightTransition.TAKEOFF
    if line == tracker.LANDED:
        return FlightTransition.LANDED
    return line


def summons_wording(line: str, tracker: "FlightTransition", pickup: bool) -> str:
    """The unmanned tracker's line, reworded when the flight is a pickup.
    "On its mission" is wrong for a bird the player has just called.
    Any other line passes through."""
    if not pickup:
        return line
    if line == tracker.TAKEOFF:
        return SUMMONS_TAKEOFF
    if line == tracker.LANDED:
        return SUMMONS_LANDED
    return line


def ground_line(flying_state: int, location: str | None, pilot_aboard: bool = False) -> str:
    """The aircraft's real state while the player is on the ground with the pilot in the
    conversation. Without it the pilot "lifts off" and "circles" in words alone after a bare "Take off."
    and everyone talks as if airborne while standing in a settlement. `pilot_aboard`: the aircraft carries her (scripts
    v199 say so with every request) - she flies it, and was told "nobody here is aboard"."""
    where = (location or "").strip()
    at = f" at {where}" if where else ""
    if flying_state != GROUNDED and pilot_aboard:
        return (f"The player is on the ground{at}. The vertibird is in the air nearby carrying out its last order, "
                f"and the pilot is aboard flying it - she talks to the player over the radio. Nobody else in this "
                f"conversation is aboard: the others are on the ground with the player, not flying, patrolling or "
                f"landing.")
    if flying_state == GROUNDED:
        return (f"Everyone, the pilot included, is on the ground{at}. The vertibird is parked and is NOT "
                f"flying. It only moves when an order to it is actually carried out; until this section "
                f"says otherwise, nobody talks as if it were taking off, flying or circling.")
    # no "with the pilot flying it": the server cannot tell who is at the stick, and with the
    # pilot standing beside the player he would talk as if at the controls.
    # Said outright that nobody here is on it: with softer wording companions on the ground
    # talk as if airborne, patrolling or touching down while the aircraft flies alone.
    return (f"The player is on the ground{at}, and so is everyone in this conversation. The vertibird "
            f"is in the air nearby carrying out its last order, and the pilot is heard over the radio. "
            f"Nobody here is aboard it: you are not flying, patrolling, landing or touching down, you did "
            f"not take off, and you do not describe the flight as something you are part of.")


def is_ground_line(text: str) -> bool:
    """A ground_line (player on the ground), not a journey line - it gets its own heading."""
    t = (text or "").lstrip()
    return t.startswith("Everyone, the pilot included, is on the ground") or t.startswith("The player is on the ground")


KEY_ACTOR_ABOARD = "mantella_actor_aboard"      # scripts v120: this NPC is in the vertibird right now


def aboard_line(airborne: bool, player_aboard: bool, aboard: list[str], on_ground: list[str]) -> str:
    """Who is in the vertibird and who is not - without it a pilot circling overhead with the
    player on the ground may announce "Touchdown! We're on the ground" while still in the air."""
    if not airborne and not aboard and not player_aboard:
        return ""
    where = "in the air" if airborne else "on the ground"
    inside = (["the player"] if player_aboard else []) + list(aboard)
    outside = ([] if player_aboard else ["the player"]) + list(on_ground)
    parts = [f"The vertibird is {where}."]
    parts.append("Aboard it: " + (", ".join(inside) if inside else "nobody") + ".")
    if outside:
        parts.append("Not aboard, on the ground: " + ", ".join(outside) + ".")
    parts.append("Speak from where you are. Nobody says the aircraft took off, landed or touched down unless "
                 "this says so or the game reports it.")
    return " ".join(parts)
