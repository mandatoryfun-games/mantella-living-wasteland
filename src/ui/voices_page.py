"""The Voices page: every voice in one place - hear it, add your own, choose what new settlers get.

Served at /voices. A player's own voices are clips uploaded here (src/voice_library.py); the settler voices
are the ones unnamed settlers are given (src/settler_voices.py); the rest are the voices the voice server
holds for the game's characters. Every voice has a Play button, which asks the voice server for one line in
that voice (src/voice_preview.py) - what is heard here is what a character would sound like.

The page is three jobs under one box that stays at the top of the window: the line Play speaks, and what
Play is doing. A voice is one row of a list that fills the width in as many columns as fit, so a name is
never broken; the two long lists - voices only settlers from before have, and the game's characters' voices
- are shut or behind their search box until asked for.
"""
import html as _html

from src.ui.nav import SHARED_CSS
from src.voice_preview import DEFAULT_LINE, MAX_CHARS

_CSS = SHARED_CSS + """
main section { scroll-margin-top: 9em; }
/* the line to speak and what Play is doing: in sight wherever a Play button is pressed */
#hear { position: sticky; top: 0; z-index: 20; padding: 0.5em 1em; background: var(--mt-chip);
  border-color: var(--mt-heading); box-shadow: 0 8px 18px rgba(0, 0, 0, 0.55); }
#hear .line { display: flex; flex-wrap: wrap; gap: 0.2em 0.7em; align-items: center; }
#hear .line input { flex: 1 1 16em; min-width: 0; }
#hear h2 { font-size: 1em; margin: 0; }
#heard { max-width: none; margin: 0.25em 0 0; }
/* a list of voices: as many columns as fit, a voice a row, its name on one line */
ul.voices { list-style: none; margin: 0; padding: 0; display: grid; gap: 0 1.4em;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 22em), 1fr)); }
ul.voices > li { display: flex; align-items: center; gap: 0.6em; min-height: 58px; min-width: 0; max-width: none;
  padding: 0.25em 0; border-top: 1px solid var(--mt-rule); }
ul.voices > li[hidden], ul.voices.idle > li { display: none; }
ul.voices .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
ul.voices .note { white-space: nowrap; margin: 0; }
ul.voices label.tick { min-width: 0; max-width: 100%; }
ul.voices form { flex: 0 1 auto; overflow: hidden; padding: 4px; margin: -4px; }
ul.voices li.off .name { color: var(--mt-dim); font-weight: 400; }
button.play { flex: 0 0 auto; margin-left: auto; }
/* a voice of the player's own: its name and facts, then what can be done with it */
ul.own { list-style: none; margin: 0; padding: 0; }
ul.own > li { max-width: none; padding: 0.6em 0; border-top: 1px solid var(--mt-rule); }
ul.own > li:first-child { border-top: 0; padding-top: 0; }
ul.own .who { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 0.7em; }
ul.own .name { font-size: 1.1em; white-space: nowrap; }
ul.own .facts { max-width: none; margin: 0.1em 0 0.4em; }
ul.own .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5em 0.7em; }
ul.own .acts form { margin: 0; }
ul.own .acts button.play { margin-left: 0; }
ul.own .acts form.away { margin-left: auto; }
.step { margin: 0 0 0.9em; max-width: 34em; }
.step label, .step legend { display: block; padding: 0; }
.step .hint { margin: 0 0 0.25em; }
.step input[type=text] { width: 100%; }
fieldset.step { border: 0; padding: 0; min-width: 0; }
fieldset.step legend { color: var(--mt-bright); font-weight: 600; }
fieldset.step .choices { display: flex; flex-wrap: wrap; gap: 0 1.6em; }
.save { margin-top: 0.4em; }
.save .hint { margin: 0.6em 0 0; }
.find { display: flex; flex-wrap: wrap; gap: 0.5em 0.7em; align-items: center; margin: 0 0 0.3em; }
.find input { flex: 1 1 14em; min-width: 0; }
details.group { margin: 0.7em 0 0; }
details.group > summary .count { margin-left: 0; }
"""

# Plays one line in the voice of the button pressed, with the words of the box at the top of the page; saves
# a tick as it is ticked, without the page loading again; shows the long list as its box is typed in.
# No library: the page works offline.
_SCRIPT = """
(function () {
  var heard = document.getElementById('heard'), player = new Audio(), busy = null;
  function say(text, wrong) { heard.textContent = text; heard.className = wrong ? 'status wrong' : 'status'; }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('button.play');
    if (!button || busy) { return; }
    busy = button; button.setAttribute('aria-disabled', 'true');
    var voice = button.getAttribute('data-voice'), name = button.getAttribute('data-name') || voice;
    var line = document.getElementById('line').value;
    say('Asking the voice server for ' + name + '...', false);
    fetch('/voices/say?voice=' + encodeURIComponent(voice) + '&text=' + encodeURIComponent(line))
      .then(function (reply) {
        if (reply.ok) { return reply.blob(); }
        return reply.json().then(function (told) { throw new Error(told.fault || 'No sound came back.'); });
      })
      .then(function (sound) {
        player.src = URL.createObjectURL(sound);
        say('Playing ' + name + '.', false);
        return player.play();
      })
      .catch(function (error) { say('Not played: ' + error.message, true); })
      .then(function () { button.removeAttribute('aria-disabled'); busy = null; });
  });

  // how many of a group's voices are ticked, in its heading
  function recount(row) {
    var group = row.closest('details.group'), count = group ? group.querySelector('.count') : null;
    if (!count) { return; }
    var boxes = group.querySelectorAll('input[type=checkbox]'), on = group.querySelectorAll('input[type=checkbox]:checked');
    count.textContent = on.length + ' of ' + boxes.length + ' given out';
  }

  document.addEventListener('change', function (event) {
    var box = event.target;
    if (!box.matches || !box.matches('form.tickform input[type=checkbox]')) { return; }
    var form = box.form, row = box.closest('li'), name = row.getAttribute('data-name') || row.getAttribute('data-voice');
    fetch(form.action, { method: 'POST', body: new FormData(form) })
      .then(function (reply) {
        if (!reply.ok) { throw new Error('not saved'); }
        // refused: the page that says why
        if (reply.url.indexOf('fault=') !== -1) { window.location.href = reply.url; return; }
        row.classList.toggle('off', !box.checked);
        var note = row.querySelector('.offnote');
        if (note) { note.hidden = box.checked; }
        recount(row);
        say(box.checked ? 'Saved: new settlers may be given ' + name + '.'
                        : 'Saved: no new settler is given ' + name + '.', false);
      })
      .catch(function () { form.submit(); });
  });

  var find = document.getElementById('find'), others = document.getElementById('others');
  var all = document.getElementById('showall'), found = document.getElementById('found');
  if (find && others) {
    var rows = Array.prototype.slice.call(others.querySelectorAll('li[data-voice]'));
    var shown = false;
    function show() {
      var wanted = find.value.trim().toLowerCase(), count = 0;
      others.classList.toggle('idle', !wanted && !shown);
      rows.forEach(function (row) {
        var match = row.getAttribute('data-voice').indexOf(wanted) !== -1;
        row.hidden = !match;
        if (match) { count += 1; }
      });
      all.textContent = shown ? 'Hide the list' : 'Show all ' + rows.length;
      all.setAttribute('aria-expanded', shown ? 'true' : 'false');
      found.textContent = wanted ? (count ? count + (count === 1 ? ' voice matches.' : ' voices match.')
                                          : 'No voice has that in its name.')
                                 : (shown ? 'All ' + rows.length + ' voices.' : '');
    }
    all.hidden = false;
    find.addEventListener('input', show);
    all.addEventListener('click', function () { shown = !shown; show(); });
    show();
  }
})();
"""


def where_recordings_go(server: str) -> str:
    """What happens to an uploaded recording, said for the voice server that is set: it is sent there whenever
    a line is spoken in that voice, and only a server on this PC keeps it from leaving the PC."""
    import ipaddress
    from urllib.parse import urlparse
    host = (urlparse(server if "//" in (server or "") else f"//{server or ''}").hostname or "").lower()
    kept = "The recording is kept on this PC"
    if not host:
        return (f"{kept}. It is sent to the voice server whenever a line is spoken in this voice: no voice server "
                "address is set yet (Setup page).")
    try:
        address = ipaddress.ip_address(host)
        on_this_pc, on_the_network = address.is_loopback, address.is_private
    except ValueError:
        on_this_pc, on_the_network = host == "localhost", False
    if on_this_pc:
        return f"{kept} and goes no further: your voice server ({host}) runs on this PC."
    if on_the_network:
        return (f"{kept} and is sent to your voice server at {host}, a machine on your own network, whenever a line "
                "is spoken in this voice.")
    return (f"{kept} and is sent to your voice server at {host} whenever a line is spoken in this voice. That "
            "machine is not on your network: if it is rented, the recording is on someone else's computer.")


def _e(text) -> str:
    return _html.escape("" if text is None else str(text), quote=True)


def _play(voice: str, name: str = "") -> str:
    """name: what the player calls the voice, where that is not the voice's name on the server."""
    known = f" data-name='{_e(name)}'" if name else ""
    return (f"<button type='button' class='play' data-voice='{_e(voice)}'{known} "
            f"aria-label='Play {_e(name or voice)}'>Play</button>")


def _settlers(voice: str, used: dict) -> str:
    """How many settlers of the playthrough shown speak with this voice - said only when there are any.
    Settlers only: it says nothing of the game's named characters, who each have a voice of their own from
    the start."""
    count = used.get(voice, 0)
    return f"{count} settler{'s' if count != 1 else ''}" if count else ""


def _tick(action: str, voice: str, on: bool, words: str) -> str:
    """A tick box that decides whether new settlers may be given this voice, with the words beside it (they
    are what is pressed). It saves as it is ticked (the page's script; without it, the Save button). The
    hidden 0 is what an unticked box sends."""
    return (f"<form class='tickform' method='post' action='{action}'><input type='hidden' name='voice' value='{_e(voice)}'>"
            "<input type='hidden' name='on' value='0'><label class='tick'>"
            f"<input type='checkbox' name='on' value='1'{' checked' if on else ''} "
            f"aria-label='New settlers may be given {_e(voice)}'>{words}</label>"
            "<noscript><button type='submit'>Save</button></noscript></form>")


def _own_rows(own: list[dict], used: dict, given: dict) -> str:
    rows = ""
    for voice in own:
        stem, name = voice["stem"], voice["name"]
        facts = [f"Given to {', '.join(_e(n) for n in given[stem])}" if given.get(stem) else "Not given to a character yet"]
        if _settlers(stem, used):
            facts.append(f"{_settlers(stem, used)} with it")
        rows += (f"<li data-voice='{_e(stem)}' data-name='{_e(name)}'><div class='who'><span class='name'>{_e(name)}</span>"
                 f"<span class='hint'>{_e(voice['gender'])}, {_e(voice['seconds'])} s</span></div>"
                 f"<p class='hint facts'>{'. '.join(facts)}.</p><div class='acts'>{_play(stem, name)}"
                 f"<a class='button give' href='/characters?voice={_e(stem)}#edit'>Give to a character</a>"
                 f"{_tick('/voices/settlers', stem, voice['new_settlers'], 'New settlers may get it')}"
                 "<form class='away' method='post' action='/voices/remove'>"
                 f"<input type='hidden' name='voice' value='{_e(stem)}'>"
                 f"<button class='remove' type='submit' data-again='Press again to delete' aria-live='polite'>Delete</button>"
                 "</form></div></li>")
    return rows


def _pool_group(title: str, voices: list, used: dict) -> str:
    """voices: (name, whether new settlers may be given it)."""
    rows = ""
    for name, on in voices:
        count = _settlers(name, used)
        rows += (f"<li data-voice='{_e(name)}' class='{'' if on else 'off'}'>"
                 f"{_tick('/voices/pool', name, on, f'<span class={chr(39)}name{chr(39)}>{_e(name)}</span>')}"
                 f"<span class='hint note offnote'{' hidden' if on else ''}>off</span>"
                 + (f"<span class='hint note used'>{count}</span>" if count else "")
                 + f"{_play(name)}</li>")
    on_count = sum(1 for _, on in voices if on)
    return (f"<details class='group' open><summary><h3>{_e(title)}</h3>"
            f"<span class='count'>{on_count} of {len(voices)} given out</span></summary>"
            f"<ul class='voices'>{rows}</ul></details>")


def build_voices_html(own: list[dict], pool: dict, others: list[str], used: dict | None = None, message: str = "",
                      fault: str = "", line: str = "", typed: dict | None = None, server: str = "",
                      given: dict | None = None) -> str:
    """own: the player's uploaded voices (src/voice_library.listing). pool: {"female": [(voice, on)], "male": [...]}
    - the settler voices and whether new settlers may be given each. others: every other voice the voice server
    holds. used: voice -> how many settlers of the shown playthrough have it. typed: the upload form as it was
    sent, when it was refused."""
    used, typed, given = used or {}, typed or {}, given or {}
    banner = ""
    if fault:
        banner = f"<div class='banner wrong' id='fault' role='alert'>{_e(fault)}</div>"
    elif message:
        banner = f"<div class='banner saved' id='message' role='status'>{_e(message)}</div>"
    if own:
        own_list = f"<ul class='own'>{_own_rows(own, used, given)}</ul>"
    else:
        own_list = ("<p class='hint'>None yet. Everyone speaks with a voice that came with the game. To add one "
                    "of your own, use the form below.</p>")
    gender = typed.get("gender", "")
    upload = (
        "<form method='post' action='/voices/add' enctype='multipart/form-data'>"
        "<div class='step'><label for='clip'>1. Choose the recording</label>"
        "<p class='hint' id='clip-hint'>10 to 40 seconds of one person talking, with no music behind them.</p>"
        "<input type='file' id='clip' name='clip' aria-describedby='clip-hint' "
        "accept='audio/*,video/*,.wav,.mp3,.m4a,.ogg,.flac'></div>"
        "<div class='step'><label for='name'>2. Name the voice</label>"
        "<p class='hint' id='name-hint'>What you will see it called on these pages.</p>"
        f"<input type='text' id='name' name='name' value='{_e(typed.get('name', ''))}' autocomplete='off' "
        "aria-describedby='name-hint'></div>"
        "<fieldset class='step'><legend>3. Is it a woman's voice or a man's?</legend>"
        "<p class='hint'>A settler is only given a voice that matches them.</p><div class='choices'>"
        f"<label class='tick'><input type='radio' name='gender' value='female'{' checked' if gender == 'female' else ''}> Female</label>"
        f"<label class='tick'><input type='radio' name='gender' value='male'{' checked' if gender == 'male' else ''}> Male</label>"
        "</div></fieldset>"
        "<div class='step'><label class='tick'><input type='checkbox' name='new_settlers' value='1'"
        f"{' checked' if typed.get('new_settlers') else ''}> New settlers may get it</label></div>"
        "<div class='save'><button type='submit' class='primary'>Make this voice</button><p class='hint' id='where'>Use "
        f"only a voice you have the right to use. {_e(where_recordings_go(server))}</p></div></form>")
    about = ("<p>Upload a recording of someone talking and Mantella makes a voice from it: anyone you give that "
             "voice to then speaks every line sounding like the recording.</p>"
             "<p class='hint'>Once made, it is listed under Your voices. Press Play there to hear it, then press "
             "Give to a character, or tick \"New settlers may get it\".</p>")
    # Settlers can have a voice that is not one of those given out: one from an earlier setup of the voices,
    # or one set by hand on the roster. Those are settler voices too, and are shown with them.
    handed = {v for group in pool.values() for v, _ in group} | {v["stem"] for v in own}
    earlier = sorted((n for n in others if used.get(n)), key=lambda n: (-used[n], n))
    others = [n for n in others if not used.get(n)]
    total = sum(used.values())
    with_handed = sum(count for voice, count in used.items() if voice in handed)
    if total:
        summary = (f"<p class='hint' id='summary'>You have met {total} settler{'s' if total != 1 else ''} in this "
                   f"playthrough: {with_handed} with one of the voices below")
        summary += (f", {total - with_handed} with a voice that is no longer given out (listed after them).</p>"
                    if total - with_handed else ".</p>")
    else:
        summary = "<p class='hint' id='summary'>You have not met a settler in this playthrough yet.</p>"
    earlier_list = ""
    if earlier:
        earlier_rows = "".join(f"<li data-voice='{_e(name)}'><span class='name'>{_e(name)}</span>"
                               f"<span class='hint note used'>{_settlers(name, used)}</span>{_play(name)}</li>"
                               for name in earlier)
        earlier_list = ("<details class='group' id='earlier'><summary><h3>Voices no longer given out</h3>"
                        f"<span class='count'>{len(earlier)} voices, {total - with_handed} settlers</span></summary>"
                        "<p class='hint'>From an earlier setup of the voices, or set by hand on the Settler Roster. "
                        "The settlers who have them keep them.</p>"
                        f"<ul class='voices'>{earlier_rows}</ul></details>")

    def other_row(name: str) -> str:
        yours = (f"<span class='hint note'>you gave it to {', '.join(_e(n) for n in given[name])}</span>"
                 if given.get(name) else "")
        return f"<li data-voice='{_e(name)}'><span class='name'>{_e(name)}</span>{yours}{_play(name)}</li>"

    others_rows = "".join(other_row(name) for name in others)
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Voices - Mantella</title>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{_CSS}</style></head><body><main>"
            "<h1>Voices</h1><p class='lead'>Hear any voice, make one from a recording of your own, and choose "
            "which voices unnamed settlers get.</p>"
            f"{banner}<section class='card' id='hear'><div class='line'><h2><label for='line'>Play says</label></h2>"
            f"<input type='text' id='line' maxlength='{MAX_CHARS}' value='{_e(line or DEFAULT_LINE)}' "
            "aria-describedby='heard'></div>"
            "<p class='status' id='heard' role='status' aria-live='polite'>Press Play beside any voice. The voice "
            "server must be running.</p></section>"
            f"<section class='card' id='own'><h2>Your voices</h2>{own_list}</section>"
            f"<section class='card' id='add'><h2>Make a voice from a recording</h2>{about}{upload}</section>"
            "<section class='card' id='pool'><h2>Settler voices</h2><p>Each unnamed settler you meet is given one "
            "of the ticked voices at random. Untick a voice you do not like and nobody new gets it. A settler who "
            "already has it keeps it: change theirs on the <a href='/roster'>Settler Roster</a>.</p>"
            f"{summary}{_pool_group('Female', pool.get('female', []), used)}"
            f"{_pool_group('Male', pool.get('male', []), used)}{earlier_list}</section>"
            f"<section class='card' id='game'><h2>Voices of the game's characters<span class='count'>{len(others)}</span></h2>"
            "<p>Each named character speaks with their own voice from this list, and the singers with theirs. "
            "To give one to somebody else, pick it for them on the <a href='/characters'>Characters</a> page.</p>"
            "<div class='find'><label for='find'>Find a voice</label>"
            "<input type='search' id='find' placeholder='Type part of its name' autocomplete='off' aria-describedby='found'>"
            "<button type='button' class='secondary' id='showall' aria-controls='others' hidden>Show all</button></div>"
            "<p class='hint' id='found' role='status' aria-live='polite'></p>"
            f"<ul class='voices' id='others'>{others_rows}</ul></section>"
            f"</main><script>{_SCRIPT}</script></body></html>")
