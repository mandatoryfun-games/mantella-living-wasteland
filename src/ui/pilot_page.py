"""The vertibird pilot page: everything the player can say to the pilot.

Served at /pilot. Every phrase list is the one src/flight_command.py listens
for (TRIGGERS, READY_PHRASES, CANCEL_PHRASES, THERE_TRIGGERS, the "how far"
leads), so the page cannot promise a phrase the parser does not take
(tests/test_pilot_page.py says each shown phrase to the parser). Laid out like
the cheatsheet: it is read in the headset through a browser overlay.
"""
import html as _html

from src import flight_command as fc
from src.ui.nav import SHARED_CSS

_e = _html.escape


def _chips(words) -> str:
    seen, out = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(f'<span class="say">{_e(w)}</span>')
    return " ".join(out)


def _examples(lines) -> str:
    return "".join(f'<div class="ex"><span class="who">{_e(who)}</span> {_e(text)}</div>' for who, text in lines)


ORDER_TITLES = {"pickup": "Come and pick me up", "home": "Fly home", "home_unload": "Fly home and unload",
                "unload_return": "Unload and come back", "orbit": "Circle overhead / follow me",
                "patrol": "Patrol here", "stop_combat": "Stop fighting", "land": "Land (in flight)"}


def build_pilot_html() -> str:
    confirm_s = int(fc.CONFIRM_TIMEOUT_SECONDS)
    there_min = int(fc.PLACE_MEMORY_SECONDS // 60)
    sections = [
        ("The short version",
         "Two lines, to the pilot: where, then go. The pilot reads the place back in between - "
         "nothing takes off until you say go.",
         "",
         _examples([("You:", "Take us to Greentop Nursery."),
                     ("Pilot:", "Setting the location for Greentop Nursery - say when."),
                     ("You:", "Ready."),
                     ("Pilot:", "Lifting off.")])),
        ("Stuck?",
         "If the pilot asks you to confirm again and again, say the whole request once more with one of "
         "the phrases below - 'take us to' and the place - then 'ready'. The pilot can talk as if a course "
         "is set when it is not; only a read-back of the place you named means it is. When the pilot asks "
         "'where to?', the next place you name is taken as the answer.",
         "", ""),
        ("Before you start",
         "Flights are taken only from what you say to the pilot, with the pilot in the "
         "conversation (FPV's pilot - 'My Pilot' in game). A place named to anyone else does "
         "nothing, and a request is dropped when the pilot leaves the conversation.",
         "", ""),
        ("1. Say where to",
         "One of these, then the place. Any of your settlements, or any named place on the map "
         "(whether you have found it, and whether there is room to land, is decided in game). "
         "Close is enough - speech recognition garbles names, and 'nakano residents' still finds "
         "Nakano Residence. Just the name on its own works too, as the answer to 'where to?'.",
         _chips(fc.TRIGGERS),
         _examples([("You:", "Take us to Diamond City."),
                     ("Pilot:", "Setting the location for Diamond City. We'll take off when you're ready - say when.")])),
        ("2. Say go",
         "Nothing takes off until you confirm. The pilot reads the place back first, so a misheard "
         "name costs nothing. Keep it short - a few words.",
         _chips(fc.READY_PHRASES),
         _examples([("You:", "Ready."), ("Pilot:", "Taking off.")])),
        ("Or call it off",
         f"Any of these drops the request and the aircraft stays put. Unanswered, a request "
         f"expires after {confirm_s} seconds. A sentence with 'don't', 'not', 'wait' or 'stop' in it "
         f"is never taken as a go - 'you don't have to go' keeps you on the ground.",
         _chips(fc.CANCEL_PHRASES), ""),
        ("Wrong place?",
         "Start with 'no' or 'not' and say the right one - the last place you name is the one taken.",
         "",
         _examples([("You:", "No, Sanctuary Hills."), ("You:", "Not Goodneighbor, the Castle.")])),
        ("Ask first, fly after",
         f"Ask about a place, then send the aircraft there without naming it again - 'there' means "
         f"the last place you talked about, for {there_min} minutes.",
         _chips(list(fc._MENTION_LEAD) + list(fc.THERE_TRIGGERS)),
         _examples([("You:", "How far is Spectacle Island?"), ("Pilot:", "About four kilometres east."),
                     ("You:", "Take us there.")])),
        ("Orders - near or far",
         "Things the pilot does with the aircraft without you aboard, in person or over the radio "
         "(the Radio Handset): an order goes at once, no read-back and no 'go' - only a flight to a "
         "named place is read back. It goes to the aircraft of the pilot you are talking to, even with "
         "two vertibirds. Say it on its own or start the line with it - 'Pilot, come pick me up'.",
         "".join(f'<div class="order"><b>{_e(ORDER_TITLES.get(key, key))}</b> '
                 f'<div class="chips">{_chips(phrases)}</div></div>'
                 for key, (_, phrases) in fc.ORDERS.items()),
         ""),
        ("Let your companions choose",
         "Aboard with the pilot and a companion, hand them the choice. The first companion line that names a "
         "place on the chart is the request, and the aircraft goes there at once - no read-back, you already "
         "said go. Name one to let them choose ('it's up to Curie', 'wherever Piper wants'); if a companion "
         "named a place in the last two minutes, that is their choice and the aircraft goes there. "
         "They pick for a reason of their own: somewhere they have been, someone they know there. "
         "The pilot's own word counts too: if he says 'Diamond City it is', that place is held for your 'go'.",
         _chips(list(fc._PICK_PHRASES)),
         _examples([("You:", "You pick where we go, Curie."), ("Curie:", "Spectacle Island - I want to see the old lighthouse again."),
                    ("Pilot:", "Spectacle Island it is. Lifting off.")])),
        ("A place they remember",
         "Once a flight, when the aircraft passes over somewhere the pilot or a companion aboard has been "
         "with you before, they say a line about it - from what was actually said there, nothing made up. "
         "Not the place you took off from, not where you are landing.",
         "",
         _examples([("Pilot:", "That's Abernathy Farm down there - lost half their crop to bloatflies, as I recall.")])),
        ("Fly somewhere without you",
         "Over the radio, 'take us to Sanctuary' sends the aircraft there on its own - the pilot "
         "reads it back and goes on your word, the same as aboard.",
         "", ""),
        ("Ask the pilot anything",
         "The pilot knows their aircraft while talking to you: fuel, hull, whether it is parked "
         "or up, its home pad, and every settlement of yours with the distance and direction from "
         "where you stand. In flight they know how far is left and how much of the way is done, "
         "and they do not call the descent until the aircraft is really coming in to land.",
         _chips(["where can we fly?", "how's the fuel?", "how far is Sanctuary?", "how far now?",
                 "how long till we land?", "can we get to Nuka-World?"]), ""),
        ("Pilot on the radio",
         "Automatic. When your vertibird is away - following, orbiting, on a job - the pilot "
         "answers over the radio, in your ear.",
         "", ""),
    ]
    # The short version spans the page, and so does a card with a long list of phrases (in a narrow card
    # eighty of them were thirty lines); the rest are cards side by side where there is room. What a card is
    # about comes first: here the lists are every phrase that is taken, too long to stand before it.
    def spans(number: int, chips: str) -> bool:
        return number == 0 or chips.count('class="say"') > 12

    body = "".join(
        f'<section{" class=" + chr(34) + "whole" + chr(34) if spans(number, chips) else ""}><h2>{_e(title)}</h2>'
        + f'<p>{_e(text)}</p>'
        + (f'<div class="chips">{chips}</div>' if chips else "")
        + (f'<div class="exs">{ex}</div>' if ex else "")
        + "</section>"
        for number, (title, text, chips, ex) in enumerate(sections))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vertibird Pilot - Mantella</title>
<style>
{SHARED_CSS}
  /* read at a glance in a headset: a card per thing to do, side by side where the window has the room */
  .sheet {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 24em), 1fr)); gap: 0.7em;
            align-items: start; }}
  .sheet section {{ margin: 0; }}
  .sheet section.whole {{ grid-column: 1 / -1; }}
  .sheet .chips {{ margin: 0.5em 0 0; }}
  .sheet p {{ margin: 0; }}
  .exs {{ margin-top: 0.6em; border-left: 4px solid var(--mt-line); padding-left: 0.7em; color: var(--mt-bright); }}
  .order {{ width: 100%; margin: 0 0 0.3em; }}
  .order b {{ display: block; color: var(--mt-bright); margin-bottom: 0.25em; }}
  .order .chips {{ margin: 0; }}
  .who {{ font-family: var(--mt-mono); color: var(--mt-dim); font-weight: 600; }}
</style>
</head>
<body>
<main>
  <h1>Vertibird Pilot</h1>
  <p class="sub">What to say to the pilot of your Flyable Personal Vertibird, out loud. The words in boxes are
    the ones that work.</p>
  <div class="sheet">{body}</div>
</main>
</body>
</html>"""
