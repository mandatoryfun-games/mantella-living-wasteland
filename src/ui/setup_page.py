"""The Setup page: what a new install still needs, and the boxes to supply it.

Served at /setup. The checks are src/setup_checks.py, run fresh for every request; the forms post back to
/setup/... and the page comes back with the result. Nothing here is typed into a file by hand, and the key is
never sent back to the browser.

One list, in the order a new install is set up: each line says whether it is done, and a line that a box on
this page settles has that box in it - what is wrong and where to put it right are in one place. The banner
above the list counts what is left and links to each line.
"""
import html as _html

from src.setup_checks import Check, OK, TODO, WARN, ready
from src.ui.nav import SHARED_CSS

# a state's sign and word: never the colour alone
_MARK = {OK: ("&#10004;", "ok", "Done"), TODO: ("&#10008;", "bad", "To do"), WARN: ("&#9888;", "warn", "Check")}

# the shared look (src/ui/nav.py), then what places this page's own parts
_CSS = SHARED_CSS + """
.top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.3em 1em;
  margin: 0 0 0.3em; }
.top h2, .top form { margin: 0; }
ol.checks { list-style: none; margin: 0; padding: 0; }
ol.checks > li { display: flex; gap: 0.8em; max-width: none; padding: 0.7em 0; border-top: 1px solid var(--mt-rule);
  scroll-margin-top: 1em; }
.mark { flex: 0 0 5.2em; font-weight: 700; white-space: nowrap; }
.what { flex: 1 1 auto; min-width: 0; }
.what .title { display: block; font-weight: 700; color: var(--mt-bright); }
.what .detail { color: var(--mt-dim); overflow-wrap: anywhere; }
.what .fix { color: var(--mt-warn); }
.what form { margin: 0.4em 0 0; }
.what form .hint { margin: 0 0 0.3em; overflow-wrap: anywhere; }
.row { display: flex; gap: 0.5em; flex-wrap: wrap; }
.row input { flex: 1 1 16em; min-width: 0; }
@media (max-width: 700px) { ol.checks > li { flex-direction: column; gap: 0.1em; } .mark { flex-basis: auto; } }
"""

KEY_PAGE = "openrouter.ai/keys"     # where a key is made: a link wherever a hint names it

# A line with something running behind it is fetched again every few seconds and swapped in on its own: a
# reload of the whole page would throw away what is half typed in another box.
_FOLLOW_JS = """
(function () {
  function tick() {
    fetch('/setup', {cache: 'no-store'}).then(function (r) { return r.text(); }).then(function (text) {
      var fresh = new DOMParser().parseFromString(text, 'text/html'), again = false;
      document.querySelectorAll('li[data-updating]').forEach(function (line) {
        var now = fresh.getElementById(line.id);
        if (!now) { return; }
        now = document.importNode(now, true);
        line.replaceWith(now);
        if (now.hasAttribute('data-updating')) { again = true; }
      });
      if (again) { setTimeout(tick, 2000); }
    }).catch(function () { setTimeout(tick, 5000); });
  }
  if (document.querySelector('li[data-updating]')) { setTimeout(tick, 2000); }
})();
"""

# (the check a box settles, where it posts, the field's name, its hint, the button, whether it is a secret)
_BOXES = [
    ("game", "/setup/game", "folder",
     "The folder that holds Fallout4VR.exe. A modlist plays from its own copy: the Stock Game folder in the "
     "list's install folder, not Steam's.",
     "Save folder", False),
    ("mod", "/setup/mod", "folder",
     "The Mantella mod's own folder inside the mod manager's mods folder: in a modlist, mods\\MantellaMod.",
     "Save folder", False),
    ("key", "/setup/key", "key",
     "Paste your OpenRouter key: make one at openrouter.ai/keys. It is kept in your Documents\\My Games\\Mantella "
     "folder and never shown here again.",
     "Save key", True),
    ("voice", "/setup/voice", "address",
     "Where the voice server answers, for example http://127.0.0.1:7860", "Save address", False),
    ("voices", "/setup/voices", "",
     "The companions, the settler voices, Rex Goodman, every named character and the characters your mods add "
     "(about 400 voices on their own, some 300 MB), made from your own game's voice files (they cannot be "
     "shipped). Kept with your settings; press again after adding or changing mods with voices.",
     "Build voices from your game", False),
]


def _box_id(action: str) -> str:
    return action.strip("/").replace("/", "-")


def _box(action: str, name: str, hint: str, value: str, button: str, secret: bool, told: str = "",
         wanted: bool = False) -> str:
    """One box and its button. told: the ids of what the line says about it, read out with the box.
    wanted: the line is still to do, so its button is the one to press."""
    kind, shown = ("password", "") if secret else ("text", _html.escape(value, quote=True))
    auto = " autocomplete='off'" if secret else ""
    box = _box_id(action)
    hint_html = _html.escape(hint).replace(
        KEY_PAGE, f"<a href='https://{KEY_PAGE}' target='_blank' rel='noopener'>{KEY_PAGE}</a>")
    if not name:
        # a button with nothing to type: it starts something
        return (f"<form method='post' action='{action}'><div class='hint' id='{box}-hint'>{hint_html}</div>"
                f"<div class='row'><button type='submit' aria-describedby='{(told + ' ') if told else ''}{box}-hint'"
                f"{' class=' + chr(39) + 'primary' + chr(39) if wanted else ''}>{_html.escape(button)}</button>"
                f"</div></form>")
    return (f"<form method='post' action='{action}'><div class='hint' id='{box}-hint'>{hint_html}</div>"
            f"<div class='row'><input type='{kind}' id='{box}' name='{name}' value='{shown}'{auto} "
            f"aria-describedby='{(told + ' ') if told else ''}{box}-hint' spellcheck='false'>"
            f"<button type='submit'{' class=' + chr(39) + 'primary' + chr(39) if wanted else ''}>"
            f"{_html.escape(button)}</button></div></form>")


def _check_row(check: Check, box=None, value: str = "") -> str:
    """box: the entry of _BOXES this line has, if any; value: what is in it now."""
    sign, colour, word = _MARK[check.state]
    if check.updating:
        sign, word = "&#8635;", "Working"   # not "Check": a player read that word as the button to press
    key = _html.escape(check.key, quote=True)
    told, form = [], ""
    detail = check.detail
    if box and check.state == OK and detail == value:
        detail = ""                         # the box below shows it
    lines = ""
    if detail:
        told.append(f"said-{key}")
        lines += f"<div class='detail' id='said-{key}'>{_html.escape(detail)}</div>"
    if check.fix:
        told.append(f"fix-{key}")
        lines += f"<div class='fix' id='fix-{key}'>{_html.escape(check.fix)}</div>"
    if box:
        _, action, name, hint, button, secret = box
        form = _box(action, name, hint, value, button, secret, " ".join(told), wanted=check.state == TODO)
        title = f"<label class='title' for='{_box_id(action)}'>{_html.escape(check.title)}</label>"
    else:
        title = f"<span class='title'>{_html.escape(check.title)}</span>"
    updating = " data-updating='1' aria-live='polite'" if check.updating else ""
    return (f"<li class='{check.state}' data-check='{key}' id='check-{key}'{updating}>"
            f"<span class='mark {colour}'><span aria-hidden='true'>{sign}</span> {word}</span>"
            f"<div class='what'>{title}{lines}{form}</div></li>")


def build_setup_html(checks: list[Check], game_folder: str = "", mod_folder: str = "", voice_address: str = "",
                     message: str = "", fault: str = "") -> str:
    todo = [c for c in checks if c.state == TODO]
    if ready(checks):
        banner = ("<div class='banner ready' role='status'>Ready. Start the game and talk to someone. What you "
                  "can say to them is on the <a href='/cheatsheet'>Cheatsheet</a>.</div>")
    else:
        links = "".join(f"<li><a href='#check-{_html.escape(c.key, quote=True)}'>{_html.escape(c.title)}</a></li>"
                        for c in todo)
        banner = (f"<div class='banner notyet' role='status'>{len(todo)} thing{'s' if len(todo) != 1 else ''} to do "
                  f"before the game is answered properly.<ul>{links}</ul></div>")
    note = ""
    if fault:
        note = f"<div class='banner notyet' id='fault' role='alert'>Not saved. {_html.escape(fault)}</div>"
    elif message:
        note = f"<div class='banner saved' id='message' role='status'>{_html.escape(message)}</div>"
    values = {"game": game_folder, "mod": mod_folder, "key": "", "voice": voice_address, "voices": ""}
    boxes = {box[0]: box for box in _BOXES}
    # a box goes into the first line of its check; a check that was not run leaves its box under the list
    placed, rows = set(), ""
    for check in checks:
        box = boxes.get(check.key) if check.key not in placed else None
        if box or check.fixed:
            placed.add(check.key)
        if check.fixed:
            box = None                      # set by the install itself: nothing to change here
        rows += _check_row(check, box, values.get(check.key, ""))
    for key, action, name, hint, button, secret in _BOXES:
        if key not in placed:
            title = {"game": "Fallout 4 VR folder", "mod": "Mantella mod folder", "key": "Language model key",
                     "voice": "Voice server address", "voices": "Voices"}[key]
            rows += (f"<li class='unchecked' data-box='{key}'><span class='mark'></span><div class='what'>"
                     f"<label class='title' for='{_box_id(action)}'>{title}</label>"
                     f"{_box(action, name, hint, values[key], button, secret)}</div></li>")
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Setup - Mantella</title>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{_CSS}</style></head><body><main>"
            "<h1>Setup</h1><p class='lead'>What Mantella needs before the game is answered. Put right each line "
            "marked \"To do\" in its own box; every line is checked again each time this page opens.</p>"
            f"{note}{banner}<section class='card'><div class='top'><h2>Checklist</h2>"
            "<form method='get' action='/setup'><button type='submit' class='secondary'>Check again</button></form></div>"
            f"<ol class='checks'>{rows}</ol></section></main><script>{_FOLLOW_JS}</script></body></html>")
