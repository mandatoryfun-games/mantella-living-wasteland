"""The Characters page: give a named character another voice, or rewrite their background.

Served at /characters. Two things a player changes about a character, and nothing else on the form: who they
sound like, picked from the voices there are and played before it is saved, and their background, shown as it
ships so it is edited and not written from nothing. The changes are stored with the settings
(src/character_store.py).
"""
import html as _html
from urllib.parse import quote

from src.character_store import VOICE
from src.ui.nav import SHARED_CSS
from src.ui.picker import picker_html

OWN_VOICE = "Their own voice"
NOT_LISTED = "(not in the list of voices)"

# Plays one line in the voice picked in the form. The same request the Voices page makes.
_SCRIPT = """
(function () {
  var button = document.getElementById('hear'), pick = document.getElementById('advanced_voice_model');
  var heard = document.getElementById('heard'), player = new Audio();
  if (!button || !pick) { return; }
  function say(text, wrong) { heard.textContent = text; heard.className = wrong ? 'status wrong' : 'status'; }
  function busy(on) { if (on) { button.setAttribute('aria-disabled', 'true'); } else { button.removeAttribute('aria-disabled'); } }
  button.addEventListener('click', function () {
    if (button.getAttribute('aria-disabled')) { return; }
    var voice = pick.value || pick.getAttribute('data-own');
    if (!voice) { say('Their own voice is not one the voice server lists, so it cannot be played here.', true); return; }
    busy(true);
    say('Asking the voice server...', false);
    fetch('/voices/say?voice=' + encodeURIComponent(voice))
      .then(function (reply) {
        if (reply.ok) { return reply.blob(); }
        return reply.json().then(function (told) { throw new Error(told.fault || 'No sound came back.'); });
      })
      .then(function (sound) {
        player.src = URL.createObjectURL(sound);
        say('Playing ' + document.getElementById('voice-box').value + '.', false);
        return player.play();
      })
      .catch(function (error) { say('Not played: ' + error.message, true); })
      .then(function () { busy(false); });
  });
})();
"""

# the shared look (src/ui/nav.py), then what places this page's own parts
_CSS = SHARED_CSS + """
label { display: block; }
.part { margin: 0 0 0.7em; }
.part .hint { margin: 0 0 0.3em; }
.pick, .voice { display: flex; gap: 0.5em; align-items: stretch; max-width: 34em; }
textarea { min-height: 11em; }
.save { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5em 0.7em; }
.save .hint { margin: 0; flex: 1 1 14em; }
form.undo { margin: 0.9em 0 0; padding-top: 0.8em; border-top: 1px solid var(--mt-rule); }
/* everyone changed: who, what was changed, and the two things to do about it */
ul.changed { list-style: none; margin: 0; padding: 0; }
ul.changed > li { display: flex; flex-wrap: wrap; align-items: center; gap: 0.4em 1em; max-width: none;
  padding: 0.5em 0; border-top: 1px solid var(--mt-rule); }
ul.changed > li:first-child { border-top: 0; }
ul.changed .what { flex: 1 1 18em; min-width: 0; }
ul.changed .what p { margin: 0; }
ul.changed .acts { display: flex; gap: 0.5em; }
ul.changed form { margin: 0; }
"""


def _e(text) -> str:
    return _html.escape("" if text is None else str(text), quote=True)


def _excerpt(text, length: int = 140) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= length else text[:length].rstrip() + "..."


def _voice_name(value, voices) -> str:
    """A voice as the player knows it: one of their own by the name they gave it."""
    for _, group in voices:
        for name, shown in group:
            if name.lower() == str(value or "").lower():
                return shown
    return str(value or "")


def _world_field(world: str) -> str:
    """The playthrough the form was opened for, sent back with it: another save may be loaded meanwhile."""
    return f"<input type='hidden' name='world' value='{_e(world)}'>" if world else ""


def _row(entry: dict, voices, world: str = "") -> str:
    name, base_id = entry.get("name", ""), entry.get("base_id", "")
    link = f"/characters?name={quote(str(name))}"
    voice = entry.get(VOICE) or entry.get("voice_model") or ""
    said = f"Voice: {_e(_voice_name(voice, voices))}." if voice else "Voice: their own."
    told = f"Background: {_e(_excerpt(entry.get('bio')))}" if entry.get("bio") else "Background: not changed."
    return (f"<li data-name='{_e(name)}'><div class='what'><span class='name'>{_e(name)}</span>"
            f"<p class='hint'>{said}</p><p class='hint'>{told}</p></div>"
            f"<div class='acts'><a class='button' href='{_e(link)}#edit' aria-label='Change {_e(name)}'>Change</a>"
            "<form method='post' action='/characters/remove'>"
            f"<input type='hidden' name='name' value='{_e(name)}'><input type='hidden' name='base_id' value='{_e(base_id)}'>"
            f"{_world_field(world)}"
            f"<button class='remove' type='submit' data-again='Press again to undo' aria-live='polite' "
            f"aria-label='Undo changes to {_e(name)}'>Undo changes</button></form></div></li>")


def voice_choices(value, voices, own: str = "") -> list:
    """The voice picker's choices, in groups: first the voice they have as they come - by its name when it
    is known, and it plays - then a voice set before that is not among the voices (kept, and said to be
    unknown), then the voices there are. voices: (group title, [(the voice's name on the server, how it is
    shown)])."""
    value = str(value or "")
    known = {name.lower() for _, group in voices for name, _ in group}
    first = [("", f"{OWN_VOICE}{' (' + own + ')' if own else ''}")]
    if value and value.lower() not in known:
        first.append((value, f"{value} {NOT_LISTED}"))
    return [("", first)] + [(title, list(group)) for title, group in voices if group]


def _voice_picker(value, voices, own: str = "") -> str:
    """The voice as a choice from the voices there are - a typed name that is a letter off is a silent wrong
    voice. The hidden input of the field's name carries the pick (and, as data-own, the voice Play plays
    while the first choice is picked)."""
    value = str(value or "")
    choices = voice_choices(value, voices, own)
    # a voice is set by its name on the server, whatever the case it was stored in
    set_now = next((name for _, group in choices for name, _ in group if name.lower() == value.lower()), value)
    return ("<div class='part'><label for='voice-box'>Voice</label>"
            "<p class='hint' id='voice-hint'>Who they sound like. Type part of a name or open the list, then press "
            "Play to hear the one picked.</p><div class='voice'>"
            + picker_html(VOICE, "voice-box", choices, set_now, carrier_id=VOICE,
                          carrier_attrs=f"data-own='{_e(own)}'", describedby="voice-hint")
            + "<button type='button' id='hear'>Play</button></div>"
            "<p class='status' id='heard' role='status' aria-live='polite'></p></div>")


def _pick_form(names, voice: str, voices) -> str:
    """Nobody chosen yet: the one box is who. Picking a name from its list opens them."""
    carried = ""
    lead = "Type part of a name and pick them from the list."
    if voice:
        carried = f"<input type='hidden' name='voice' value='{_e(voice)}'>"
        lead = f"Who gets the voice {_e(_voice_name(voice, voices))}? Type part of a name and pick them from the list."
    return (f"<form method='get' action='/characters'>{carried}<label for='name'>Character</label>"
            f"<p class='hint' id='name-hint'>{lead}</p><div class='pick'>"
            + picker_html("name", "name", [("", [(n, n) for n in names])], free=True, submit=True,
                          describedby="name-hint", placeholder="A name")
            + "<button type='submit' class='primary'>Open</button></div></form>")


def _edit_form(chosen: dict, voices, live: bool, world: str = "") -> str:
    when = ("Used from the next conversation with them." if live else
            "Used the next time you play this playthrough.")
    undo = ""
    if chosen.get("changed"):
        undo = ("<form class='undo' method='post' action='/characters/remove'>"
                f"<input type='hidden' name='name' value='{_e(chosen.get('name'))}'>"
                f"<input type='hidden' name='base_id' value='{_e(chosen.get('base_id', ''))}'>{_world_field(world)}"
                "<button class='remove' type='submit' data-again='Press again to undo' aria-live='polite'>Undo changes"
                "</button> <span class='hint'>Gives them back the voice and background they came with.</span></form>")
    return ("<form method='post' action='/characters/save' id='change'>"
            f"<input type='hidden' name='name' value='{_e(chosen.get('name'))}'>"
            f"<input type='hidden' name='base_id' value='{_e(chosen.get('base_id', ''))}'>{_world_field(world)}"
            f"{_voice_picker(chosen.get('voice', ''), voices, chosen.get('own_voice', ''))}"
            "<div class='part'><label for='bio'>Background</label>"
            "<p class='hint' id='bio-hint'>Who they are, as the character is told. This is the one they have now: "
            "change what you like.</p>"
            f"<textarea id='bio' name='bio' aria-describedby='bio-hint'>{_e(chosen.get('bio', ''))}</textarea></div>"
            f"<div class='save'><button type='submit' class='primary'>Save</button> "
            f"<a class='button secondary' href='/characters'>Someone else</a>"
            f"<span class='hint'>{when}</span></div></form>{undo}")


def build_characters_html(entries: list[dict], names=(), chosen: dict | None = None, voices=(), message: str = "",
                          fault: str = "", live: bool = False, voice: str = "", world: str = "",
                          playthrough: str = "") -> str:
    """entries: the stored changes. names: every named character, offered while typing. chosen: the character
    in the form - name, voice, bio (the background they have now), changed (whether anything is stored for them)
    - or None for the one box that asks who. voices: the voices to pick from, in groups (see voice_choices).
    voice: a voice picked on the Voices page, waiting for its character. live: the game is running in the
    playthrough shown. world: the id of the playthrough shown, playthrough: its name - both empty before there is
    any."""
    whose = (f"<p class='hint' id='whose'>These changes are for the playthrough <strong>{_e(playthrough)}</strong>. "
             "Your other playthroughs keep their own.</p>" if playthrough else "")
    banner = ""
    if fault:
        banner = f"<div class='banner wrong' id='fault' role='alert'>{_e(fault)}</div>"
    elif message:
        banner = f"<div class='banner saved' id='message' role='status'>{_e(message)}</div>"
    if entries:
        listing = f"<ul class='changed'>{''.join(_row(e, voices, world) for e in entries)}</ul>"
    else:
        listing = "<p class='hint'>Nobody yet. Every character is as the game and the modlist ship them.</p>"
    if chosen and chosen.get("name"):
        title, form = _e(chosen["name"]), _edit_form(chosen, voices, live, world)
    else:
        title, form = "Change a character", _pick_form(names, voice, voices)
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Characters - Mantella</title>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{_CSS}</style></head><body><main>"
            "<h1>Characters</h1><p class='lead'>Give a named character another voice, or rewrite their background. "
            f"Anyone not listed below is as the game and the modlist ship them.</p>{whose}"
            f"{banner}<section class='card' id='edit'><h2>{title}</h2>{form}</section>"
            f"<section class='card'><h2>Characters you have changed</h2>{listing}</section></main>"
            f"<script>{_SCRIPT}</script></body></html>")


def _same_text(a, b) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def entry_from_form(form: dict, existing: dict | None = None, shipped_bio: str = "") -> dict:
    """What to store for this character: their name, and only what differs from how they ship. A background
    left as shipped (or emptied) and no voice picked gives the name alone - nothing to store. Anything stored
    for them that the page does not show (set in a file read in earlier) is kept."""
    shown = ("bio", VOICE, "name", "base_id")
    entry = {k: v for k, v in (existing or {}).items() if k not in shown}
    entry["name"] = " ".join(str(form.get("name", "")).split())
    base_id = str(form.get("base_id", "")).strip()
    if base_id:
        entry["base_id"] = base_id
    voice = str(form.get(VOICE, "")).strip()
    if voice:
        entry[VOICE] = voice
    bio = str(form.get("bio", "")).replace("\r\n", "\n").strip()
    if bio and not _same_text(bio, shipped_bio):
        entry["bio"] = bio
    return entry


def is_a_change(entry: dict) -> bool:
    return any(k not in ("name", "base_id") for k in entry)
