"""The pilot's chart: what the pilot knows about the aircraft and where it can go.

The game sends one string, only when the pilot is in the conversation or
the player is seated aboard:

    fuel:87|hull:100|
    dest:Sanctuary Hills@Commonwealth@1850@NW;Sunshine Tidings Co-op@Commonwealth@6200@SW

Distances are metres from where the player stood when it was built, bearings
eight-point compass from there. It is built once and kept: whether the aircraft
flies is never read from it (scripts before v199 put the state and the pad it
stood on into it, and both stood for a whole flight) - describe_chart is given
the aircraft's state as the request carries it. The destinations are the player's own settlements - the
only places FPV will set the aircraft down - so "can we fly to X" has a
real answer: if X is not on the list, not yet. Far Harbor and Nuka-World
appear the day the player owns a settlement there.
"""
from dataclasses import dataclass, field

# How many same-region pads are named with distance and bearing. The rest
# are still named - every pad must appear, or the pilot refuses a place he
# can reach.
MAX_DESTINATIONS = 12

_STATE = {
    0: "parked on the ground",
    1: "taking off",
    2: "in the air, cruising",
    3: "in the air, hovering",
    4: "coming in to land",
}

_COMPASS = {
    "N": "north", "NE": "north-east", "E": "east", "SE": "south-east",
    "S": "south", "SW": "south-west", "W": "west", "NW": "north-west",
}


@dataclass
class Destination:
    name: str
    worldspace: str
    metres: int
    bearing: str


@dataclass
class Chart:
    fuel: int | None = None
    cores: int | None = None          # (v113) spare fusion cores in the hold
    hull: int | None = None
    state: int | None = None
    gun_ammo: int | None = None       # front-gun rounds aboard; -1 = this game's guns need none
    gun_ammo_type: str = ""
    home: str = ""
    destinations: list[Destination] = field(default_factory=list)


def parse_chart(raw: str) -> Chart | None:
    if not raw or not str(raw).strip():
        return None
    chart = Chart()
    for part in str(raw).split("|"):
        key, _, value = part.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "fuel":
            chart.fuel = _int(value)
        elif key == "cores":
            chart.cores = _int(value)
        elif key == "hull":
            chart.hull = _int(value)
        elif key == "state":
            chart.state = _int(value)
        elif key == "gunammo":
            chart.gun_ammo = _int(value)
        elif key == "gunammotype":
            chart.gun_ammo_type = value
        elif key == "home":
            chart.home = value
        elif key == "dest":
            for entry in value.split(";"):
                bits = entry.split("@")
                if len(bits) != 4 or not bits[0].strip():
                    continue
                metres = _int(bits[2])
                chart.destinations.append(Destination(
                    bits[0].strip(), bits[1].strip(), metres if metres is not None else 0,
                    bits[3].strip().upper()))
    chart.destinations.sort(key=lambda d: d.metres)
    return chart


def _int(value: str) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _distance(metres: int) -> str:
    if metres < 1000:
        return f"{max(metres, 50) // 50 * 50} m"
    return f"{metres / 1000:.1f} km"


def describe_chart(raw: str, flying_state: int | None = None) -> str:
    """The prompt section. Empty when there is nothing to say. `flying_state` is the aircraft's own, sent with the
    request (0 on the ground, 1 taking off, 2 cruising, 3 hovering, 4 landing; None not known); a state or home
    written into the chart by older scripts is never read - it was the pad's, and stood all flight."""
    chart = parse_chart(raw)
    if not chart:
        return ""
    up = flying_state in (1, 2, 3, 4)
    lines = ["What the pilot knows about the aircraft:"]
    status = []
    if chart.fuel is not None:
        status.append(f"fuel {chart.fuel}% on the core in use")
    if chart.cores is not None:
        status.append("no spare fusion core in the hold" if chart.cores == 0 else
                      f"{chart.cores} spare fusion core{'s' if chart.cores != 1 else ''} in the hold (it loads one by itself when the core runs dry)")
    if chart.hull is not None:
        status.append(f"hull {chart.hull}%")
    if flying_state in _STATE:
        status.append(_STATE[flying_state])
    if status:
        lines.append("The vertibird is " + ", ".join(status) + ".")
        if chart.gun_ammo == 0:
            # FPV will not orbit or patrol with empty front guns; without this line the pilot
            # never says why the aircraft stays put
            what = chart.gun_ammo_type or "ammunition for her front guns"
            if up:
                lines.append(f"Her front guns are EMPTY: she cannot circle or patrol until someone loads {what} "
                             f"into her cargo. Say so when asked to.")
            else:
                # with the guns empty FPV does not lift off at all - the pilot must not "fly" in words
                lines.append(f"Her front guns are EMPTY: she will not take off - no flight, no circling, no patrol - "
                             f"until someone loads {what} into her cargo. Say so when asked to fly; never talk as if "
                             "she lifted off.")
        if flying_state == 0:
            # On the ground an order not yet understood flies nothing; without this the pilot
            # talks about passes over the area as if they were happening.
            lines.append("She is on the ground, not flying. The same goes for orders (circle overhead, patrol, "
                         "pick-up): until you are told the order is being carried out, do not talk about passes, "
                         "circling or patrolling as if they were happening.")
    if chart.destinations and up:
        # the distances and bearings were taken where the chart was built, before take-off: in the air they are
        # wrong from the first minute (the distance to where she is going comes with the flight itself)
        same_region = [d.name for d in chart.destinations if d.bearing != "FAR"]
        if same_region:
            lines.append("Places she can set down in this region - the player's own settlements: "
                         + ", ".join(same_region) + ".")
        away_up: dict[str, list[str]] = {}
        for d in chart.destinations:
            if d.bearing == "FAR":
                away_up.setdefault(d.worldspace or "elsewhere", []).append(d.name)
        for region, names in away_up.items():
            label = {"commonwealth": "back in the Commonwealth", "the island": "on The Island (Far Harbor)",
                     "nuka-world": "in Nuka-World"}.get(region.lower(), f"in {region}")
            lines.append(f"Further afield, {label}, she can set down at: " + ", ".join(names) + ".")
    elif chart.destinations:
        # Here: distance and bearing. Elsewhere: grouped by region - a
        # bearing means nothing across a worldspace border, and at Nuka-World
        # the whole Commonwealth was 30 lines of "in another region".
        same_region = [d for d in chart.destinations if d.bearing != "FAR"]
        here = same_region[:MAX_DESTINATIONS]
        rest = same_region[MAX_DESTINATIONS:]
        away: dict[str, list[str]] = {}
        for d in chart.destinations:
            if d.bearing == "FAR":
                away.setdefault(d.worldspace or "elsewhere", []).append(d.name)
        if here:
            places = [f"{d.name}, {_distance(d.metres)} {_COMPASS.get(d.bearing, d.bearing.lower())}"
                      for d in here]
            lines.append("Places she can set down in this region, nearest first - the player's "
                         "own settlements: " + "; ".join(places) + ".")
        if rest:
            lines.append("Also hers to land at in this region, further out: "
                         + ", ".join(d.name for d in rest) + ".")
        for region, names in away.items():
            label = {"commonwealth": "back in the Commonwealth", "the island": "on The Island (Far Harbor)",
                     "nuka-world": "in Nuka-World"}.get(region.lower(), f"in {region}")
            lines.append(f"Further afield, {label}, she can set down at: " + ", ".join(names) + ".")
    else:
        lines.append("There is nowhere she can set down yet: the player owns no settlement with a landing site.")
    lines.append("Anywhere not on that list has no landing site the pilot can use yet. Far Harbor "
                 "and Nuka-World open up only once the player owns a settlement there. The pilot "
                 "answers 'can we fly to X' from this list, not from memory.")
    if up:
        # in the air: a new course is set the same way, but she is flying - "until that event she is on the
        # ground" stood in this section for a whole flight and the pilot said they had not left the pad
        lines.append("How a new course is set: the pilot never turns on his own say-so. The player names a "
                     "destination, the pilot reads it back and asks them to say when, and only a 'Course set' "
                     "event means she has turned towards it. Never announce 'course set' yourself.")
    elif flying_state == 0:
        lines.append("How a flight starts: the pilot never takes off on his own say-so. The player names "
                     "a destination, the pilot reads it back and asks them to say when, and only a "
                     "'Course set' event means the aircraft is actually moving. Until that event "
                     "arrives she is on the ground, whatever was said - so do not describe engines, "
                     "rotors or lift-off, and never announce 'course set' yourself; say what is still "
                     "needed (a destination, or 'ready').")
    else:
        lines.append("How a flight starts: the pilot never takes off on his own say-so. The player names "
                     "a destination, the pilot reads it back and asks them to say when, and only a "
                     "'Course set' event means the aircraft is moving to it. Never announce 'course set' "
                     "yourself; say what is still needed (a destination, or 'ready').")
    # Hovering and manual control are not orders the aircraft can be given; list the real ones so
    # the pilot does not pretend to carry out anything else
    from src.flight_command import ORDERS
    can = "; ".join(readback for readback, _ in ORDERS.values())
    lines.append(f"Besides a flight to a destination, the only orders the aircraft takes are: {can}. "
                 "Anything else - holding still in one spot, switching to manual, handing over the "
                 "controls - cannot be done from the pilot's seat: say so plainly instead of pretending "
                 "it happened. The nearest thing to hovering is patrolling over this spot. When the "
                 "player flies by hand, they are flying, not you.")
    # without this the pilot invents a different ammo count each time he is asked
    lines.append("Fuel, hull and what is in the aircraft's hold come only from what is written here and in "
                 "the cargo list. Never make up a number: if it is not listed, say you would have to check.")
    return "\n".join(lines)
