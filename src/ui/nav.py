"""The companion pages' shared header and shared look.

The header: one bar at the top of every page, its links in four named groups (GROUPS), opened in the same
tab. with_nav(html, here) puts the bar right after <body> of a plain HTML page, with the pages' shared
script; nav_html(here) is the bar itself, for the Gradio pages (gr.HTML), which take the script through
PAGE_HEAD.

The look: THEME names one of the looks in _LOOKS. Every colour, font, corner and border of every page comes
from that one entry - the plain pages through SHARED_CSS (included at the top of each page's stylesheet),
the Gradio pages through page_theme() and PAGE_CSS, the bar through the same values. Change THEME and every
page follows; a page's own stylesheet only places things. Every page is set in one type size (SIZE): what a
page shows more or less of is decided by its layout, not by smaller or larger letters."""
import re

from src.ui.picker import PICKER_CSS, PICKER_JS, picker_html

# The one switch. "terminal": pale green on near-black, a monospace page title, square corners.
# "plain": the neutral dark look, with a colour per page in the bar.
THEME = "terminal"

# The one type size of every page: large enough to read through a headset overlay.
SIZE = "24px"
# The bar is set a little smaller, so that its thirteen links take two lines of a 1280 window at most.
BAR_SIZE = "18px"

_SANS = "'Segoe UI', system-ui, sans-serif"
_MONO = "Consolas, 'Lucida Console', 'Courier New', monospace"

_LOOKS = {
    "plain": dict(
        bg="#16181d", bar="#111317", card="#1e2128", chip="#262b34", input_bg="#11131a",
        text="#e8e6e0", bright="#f2efe8", dim="#a9afb8",
        line="#5d6675", rule="#2c313a", input_line="#8a93a3",
        title="#7fd47f", heading="#b9e2ff", link="#b9e2ff", focus="#ffffff",
        ok="#b6f0a2", ok_bg="#24361f", ok_line="#b6f0a2", hover_text="#10140f", hover_bg="#b6f0a2",
        warn="#f0d6a2", warn_bg="#332a1e", warn_line="#f0d6a2",
        bad="#f0b9b9", bad_bg="#38201e", bad_line="#f0b9b9", bad_hover_text="#1a0f0e", bad_hover_bg="#f0b9b9",
        font=_SANS, head_font=_SANS, mono=_MONO,
        radius="14px", ctl_radius="10px",
        icon_filter="none", bar_icons=True, per_page_colours=True),
    "terminal": dict(
        bg="#0a120c", bar="#060c08", card="#0e1a11", chip="#17291d", input_bg="#050a06",
        text="#d3f2d9", bright="#f3fff5", dim="#9ccaa7",
        line="#3f9f5c", rule="#245338", input_line="#62c481",
        title="#a9f7b9", heading="#86f09c", link="#a9f7b9", focus="#f3fff5",
        ok="#86f09c", ok_bg="#0e1a11", ok_line="#86f09c", hover_text="#06100a", hover_bg="#86f09c",
        warn="#ffc45e", warn_bg="#1f1708", warn_line="#ffc45e",
        bad="#ff9488", bad_bg="#1f0d0b", bad_line="#ff9488", bad_hover_text="#06100a", bad_hover_bg="#ff9488",
        font=_SANS, head_font=_MONO, mono=_MONO,
        radius="4px", ctl_radius="3px",
        icon_filter="grayscale(1) sepia(1) hue-rotate(75deg) saturate(3.5) brightness(0.95)",
        bar_icons=False, per_page_colours=False),
}
_T = _LOOKS.get(THEME, _LOOKS["plain"])

# the look's values by name, for the pages and the Gradio theme
PAGE_BG, PAGE_TEXT, PAGE_DIM, PAGE_BRIGHT = _T["bg"], _T["text"], _T["dim"], _T["bright"]
BAR_BG = _T["bar"]
CARD_BG, CARD_BORDER, CARD_RADIUS = _T["card"], _T["line"], _T["radius"]
CHIP_BG, INPUT_BG, INPUT_BORDER = _T["chip"], _T["input_bg"], _T["input_line"]
CONTROL_RADIUS = _T["ctl_radius"]
TITLE_COLOUR, HEADING_COLOUR = _T["title"], _T["heading"]
OK_TEXT, OK_BG, OK_BORDER = _T["ok"], _T["ok_bg"], _T["ok_line"]
WARN_TEXT, WARN_BG, WARN_BORDER = _T["warn"], _T["warn_bg"], _T["warn_line"]
BAD_TEXT, BAD_BG, BAD_BORDER = _T["bad"], _T["bad_bg"], _T["bad_line"]
PAGE_FONT, HEAD_FONT, MONO_FONT = _T["font"], _T["head_font"], _T["mono"]
PAGE_WIDTH = "1360px"

# the same values as CSS custom properties (--mt-bg, --mt-head-font, ...): what the stylesheets below read
TOKENS_CSS = (":root { color-scheme: dark; "
              + " ".join(f"--mt-{name.replace('_', '-')}: {value};" for name, value in _T.items()
                         if isinstance(value, str))
              + f" --mt-width: {PAGE_WIDTH}; --mt-size: {SIZE}; }}\n")

# a tick, drawn in the page's dark colour on a filled box
_TICK = ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath "
         "d='M3 8.5l3.2 3.2L13 4.6' fill='none' stroke='%2306100a' stroke-width='2.6'/%3E%3C/svg%3E\")")

# Every plain page starts its stylesheet with this: the page column, headings, cards, tables, boxes,
# buttons, banners, the drop-down. One type size; sizes are in em of it. Anything pressed is at least 44px
# high (a laser pointer in a headset), and whatever has the keyboard is outlined. A page adds only what
# places its own parts.
SHARED_CSS = TOKENS_CSS + """
*, *::before, *::after { box-sizing: border-box; }
html { background: var(--mt-bg); scrollbar-color: var(--mt-line) var(--mt-bar); }
body { margin: 0; background: var(--mt-bg); color: var(--mt-text); font-family: var(--mt-font);
       font-size: var(--mt-size); line-height: 1.45; }
main { max-width: var(--mt-width); margin: 0 auto; padding: 1em 24px 4em; }
h1, h2, h3 { font-weight: 700; overflow-wrap: break-word; }
h1 { font-family: var(--mt-head-font); font-size: 1.6em; line-height: 1.15; margin: 0 0 0.3em; color: var(--mt-title); }
h2 { font-size: 1.2em; line-height: 1.2; margin: 0 0 0.45em; color: var(--mt-heading); }
h3 { font-size: 1em; line-height: 1.25; margin: 1em 0 0.3em; color: var(--mt-bright); }
p { margin: 0 0 0.6em; }
/* running text is kept to a line a reader can follow */
p, .lead, .sub, .hint, main li { max-width: 72ch; }
a { color: var(--mt-link); text-underline-offset: 0.15em; }
::selection { background: var(--mt-ok); color: var(--mt-bg); }
.lead, .sub { margin: 0 0 1em; }
.hint, .dim, small { color: var(--mt-dim); }
.hint, small { font-size: 0.85em; }
.hint { margin: 0 0 0.5em; }
main section, .card { background: var(--mt-card); border: 1px solid var(--mt-line); border-radius: var(--mt-radius);
                      padding: 0.8em 1em; margin: 0 0 0.8em; }
.count { font-family: var(--mt-mono); font-size: 0.7em; font-weight: 400; color: var(--mt-dim);
         background: var(--mt-chip); border: 1px solid var(--mt-rule); border-radius: var(--mt-ctl-radius);
         padding: 0.1em 0.5em; margin-left: 0.6em; vertical-align: middle; white-space: nowrap; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; color: var(--mt-dim); font-size: 0.85em; font-weight: 600; padding: 0.2em 0.9em 0.4em 0;
     white-space: nowrap; border-bottom: 1px solid var(--mt-line); }
td { padding: 0.4em 0.9em 0.4em 0; border-top: 1px solid var(--mt-rule); vertical-align: middle; }
th:last-child, td:last-child { padding-right: 0; }
.name { font-weight: 600; color: var(--mt-bright); }
label { color: var(--mt-bright); font-weight: 600; }
h2 label, h3 label { color: inherit; font-weight: inherit; }
input[type=text], input[type=password], input[type=search], input[type=number], input:not([type]), select,
textarea {
  font: inherit; line-height: 1.35; color: var(--mt-bright); min-height: 44px;
  background: var(--mt-input-bg); border: 2px solid var(--mt-input-line); border-radius: var(--mt-ctl-radius);
  padding: 0.3em 0.6em; max-width: 100%; }
textarea { width: 100%; resize: vertical; }
input::placeholder, textarea::placeholder { color: var(--mt-dim); opacity: 1; }
input[type=file] { font: inherit; font-size: 0.85em; color: var(--mt-text); max-width: 100%; min-height: 44px; }
input[type=file]::file-selector-button {
  font: inherit; font-weight: 700; min-height: 44px; margin-right: 0.7em; padding: 0.2em 0.9em; cursor: pointer;
  color: var(--mt-text); background: var(--mt-chip); border: 2px solid var(--mt-input-line);
  border-radius: var(--mt-ctl-radius); }
input[type=checkbox], input[type=radio] {
  appearance: none; -webkit-appearance: none; flex: 0 0 auto; width: 30px; height: 30px; margin: 0;
  vertical-align: middle; cursor: pointer; background: var(--mt-input-bg); border: 2px solid var(--mt-input-line);
  border-radius: var(--mt-ctl-radius); }
input[type=radio] { border-radius: 50%; }
input[type=checkbox]:checked { background: var(--mt-ok) """ + _TICK + """ center / 100% no-repeat;
                               border-color: var(--mt-ok); }
input[type=radio]:checked { background: radial-gradient(circle, var(--mt-ok) 0 45%, var(--mt-input-bg) 50%);
                            border-color: var(--mt-ok); }
/* a tick box or a choice with its words: one target, as high as a button */
label.tick { display: inline-flex; align-items: center; gap: 0.5em; min-height: 44px; cursor: pointer;
             font-weight: 400; color: var(--mt-text); }
input:focus-visible, select:focus-visible, textarea:focus-visible, a:focus-visible, button:focus-visible,
summary:focus-visible, [tabindex]:focus-visible { outline: 3px solid var(--mt-focus); outline-offset: 2px; }
#mt-content:focus { outline: none; }
button, a.button { display: inline-flex; align-items: center; justify-content: center; min-height: 44px;
                   font: inherit; font-weight: 700; line-height: 1.2; padding: 0.25em 0.9em;
                   color: var(--mt-ok); background: var(--mt-ok-bg); border: 2px solid var(--mt-ok-line);
                   border-radius: var(--mt-ctl-radius); cursor: pointer; text-decoration: none; white-space: nowrap; }
button:hover, a.button:hover { color: var(--mt-hover-text); background: var(--mt-hover-bg); }
/* the one thing a page is there to do: filled in */
button.primary, a.button.primary { color: var(--mt-hover-text); background: var(--mt-hover-bg);
                                   border-color: var(--mt-hover-bg); }
button.primary:hover, a.button.primary:hover { filter: brightness(1.15); }
button:disabled, button[aria-disabled=true] { opacity: 0.6; cursor: default; }
button.remove, button.block, button.danger { color: var(--mt-bad); background: var(--mt-bad-bg);
                                             border-color: var(--mt-bad-line); }
button.remove:hover, button.block:hover, button.danger:hover {
  color: var(--mt-bad-hover-text); background: var(--mt-bad-hover-bg); }
button.secondary, a.button.secondary { color: var(--mt-text); background: var(--mt-chip);
                                       border-color: var(--mt-input-line); }
button.secondary:hover, a.button.secondary:hover { color: var(--mt-hover-text); background: var(--mt-hover-bg); }
.banner { border: 2px solid var(--mt-line); border-radius: var(--mt-radius); padding: 0.6em 0.9em; margin: 0 0 0.8em;
          font-weight: 600; background: var(--mt-chip); color: var(--mt-text); }
.banner.ready, .banner.saved { background: var(--mt-ok-bg); color: var(--mt-ok); border-color: var(--mt-ok-line); }
.banner.notyet, .banner.wrong { background: var(--mt-bad-bg); color: var(--mt-bad); border-color: var(--mt-bad-line); }
.banner ul { margin: 0.3em 0 0 1.1em; padding: 0; font-weight: 400; }
.banner a { color: inherit; }
.ok { color: var(--mt-ok); }
.warn { color: var(--mt-warn); }
.bad { color: var(--mt-bad); }
code, pre { font-family: var(--mt-mono); font-size: 0.85em; background: var(--mt-chip);
            border-radius: var(--mt-ctl-radius); padding: 0.05em 0.4em; }
pre { padding: 0.6em 0.8em; white-space: pre-wrap; overflow-wrap: anywhere; }
.chips { display: flex; flex-wrap: wrap; gap: 0.45em; }
.say { display: inline-block; font-family: var(--mt-mono); font-weight: 700; color: var(--mt-ok);
       background: var(--mt-ok-bg); border: 2px solid var(--mt-ok-line); border-radius: var(--mt-ctl-radius);
       padding: 0.15em 0.55em; }
.say::before { content: "\\201C"; color: var(--mt-dim); }
.say::after { content: "\\201D"; color: var(--mt-dim); }
.ico { filter: var(--mt-icon-filter); }
/* a part of a page that opens and closes: its heading is the whole bar that is pressed */
details > summary { cursor: pointer; list-style: none; display: flex; align-items: center; flex-wrap: wrap;
                    gap: 0.2em 0.5em; min-height: 44px; }
details > summary::-webkit-details-marker { display: none; }
details > summary::before { content: ""; flex: 0 0 auto; width: 0.5em; height: 0.5em; margin: 0 0.25em 0 0.1em;
                            border: solid var(--mt-heading); border-width: 0 3px 3px 0; transform: rotate(-45deg); }
details[open] > summary::before { transform: rotate(45deg); }
details > summary h2, details > summary h3 { margin: 0; }
details > summary .hint { margin: 0; }
details[open] > summary { margin-bottom: 0.5em; }
/* what a page says while it works (playing, saved, not saved) */
.status { min-height: 1.5em; margin: 0.3em 0 0; color: var(--mt-text); }
.status.wrong { color: var(--mt-bad); font-weight: 600; }
.unseen { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
}
""" + PICKER_CSS

# (address, the picture and name of the link, and - for a look with a colour per page - its colours)
PAGES = [
    ("/setup", "&#9989; Setup", "#1f3324", "#a2f0b6", "#335c3d"),
    ("/ui?__theme=dark", "&#9881; Settings", "#262b34", "#e8e6e0", "#3a4150"),
    ("/models", "&#129504; Models", "#2b2638", "#cdb9f0", "#4d3d6c"),
    ("/characters", "&#127917; Characters", "#33261e", "#f0cba2", "#6c4b33"),
    ("/voices", "&#128266; Voices", "#1e3330", "#a2f0e0", "#335c55"),
    ("/roster", "&#129489; Settler Roster", "#1e2a38", "#b9e2ff", "#33506c"),
    ("/contacts", "&#128225; Radio Contacts", "#38201e", "#f0b9b9", "#6c3833"),
    ("/singers", "&#127908; Bar Singers", "#1e3336", "#a2ecf0", "#33666c"),
    ("/cheatsheet", "&#128172; Cheatsheet", "#24361f", "#b6f0a2", "#3d5c33"),
    ("/pilot", "&#128641; Vertibird Pilot", "#36301e", "#f0c674", "#6c5c33"),
    ("/diary?__theme=dark", "&#127968; Settlement Board", "#2e1e33", "#e2b9f0", "#5c336c"),
    ("/memory", "&#128279; Memory Links", "#2a2433", "#e2b9f0", "#4a3d5c"),
]

# The bar's groups, in the order a player needs them: getting started, the people of the game, what is read
# while playing, and what has happened so far. Every page of PAGES is in exactly one.
GROUPS = [
    ("Start", ["/setup", "/ui?__theme=dark", "/models"]),
    ("People", ["/characters", "/voices", "/roster", "/contacts", "/singers"]),
    ("In game", ["/cheatsheet", "/pilot"]),
    ("Story", ["/diary?__theme=dark", "/memory"]),
]


def add_page(href: str, label: str, group: str) -> None:
    """A page from an add-on pack: its link in the bar, in the named group (a new group at the end if none has
    the name), in the look's neutral colours."""
    if any(h == href for h, *_ in PAGES):
        return
    PAGES.append((href, label, _T["chip"], _T["text"], _T["line"]))
    for title, addresses in GROUPS:
        if title == group:
            addresses.append(href)
            return
    GROUPS.append((group, [href]))


_save_folder = None


def set_nav_folder(save_folder) -> None:
    """Where the register of playthroughs is, for the switcher in the bar."""
    global _save_folder
    _save_folder = save_folder


def world_label(world: str, info: dict) -> str:
    """A playthrough's name in the list: the player and when it was started, to the minute
    (two new games as Nate on one day stay apart)."""
    import time
    who = (info or {}).get("player") or "New game"
    made = (info or {}).get("created")
    when = time.strftime("%d %b %Y %H:%M", time.localtime(float(made))) if made else ""
    return f"{who} - started {when}" if when else who


def world_bar(here: str = "") -> str:
    """The playthrough every page is showing, as the last group of the bar: a list that switches them all
    at once. Nothing while no playthrough is known."""
    if not _save_folder:
        return ""
    import html
    from urllib.parse import quote
    from src import worlds
    from src.ui.viewed_world import viewed
    known = worlds.played(_save_folder)
    if not known:
        return ""
    shown = viewed(_save_folder)
    back = next((href for href, *_ in PAGES if here and _section(href) == _section(here)), here or "/roster")

    def address(world: str) -> str:
        return f"/world/{html.escape(world)}?back={quote(back, safe='')}"

    choices = [(address(world), world_label(world, info)) for world, info in known]
    now = next((address(world) for world, _ in known if world == shown), "")
    return ('<div class="mt-nav-group mt-nav-world"><label class="mt-nav-label" for="mt-world">Playthrough</label>'
            + picker_html("", "mt-world", [("", choices)], now, navigate=True) + "</div>")


def _section(path: str) -> str:
    return path.split("?", 1)[0].rstrip("/").split("/")[1] if path.strip("/") else ""


# The bar's own stylesheet, sent with the bar: the Gradio pages get the bar as a piece of HTML, and their
# own stylesheets would otherwise restyle its links. The current page is filled in and set bolder; a link
# under the pointer is outlined brighter; the link the keyboard is on has the pages' focus outline.
_NAV_STYLE = f"""<style>
.mt-skip {{ position: absolute; left: 8px; top: -120px; z-index: 200; padding: 10px 16px; font: 700 {BAR_SIZE} {PAGE_FONT};
  color: {_T['hover_text']} !important; background: {_T['hover_bg']}; border-radius: {CONTROL_RADIUS}; text-decoration: none; }}
.mt-skip:focus {{ top: 8px; outline: 3px solid {_T['focus']}; outline-offset: 2px; }}
nav.mantella-nav, nav.mantella-nav * {{ box-sizing: border-box; }}
nav.mantella-nav {{ display: flex; flex-wrap: wrap; align-items: flex-end; gap: 8px 20px; width: 100%;
  padding: 6px 16px 10px; background: {BAR_BG}; border-bottom: 1px solid {CARD_BORDER};
  font-family: {PAGE_FONT}; font-size: {BAR_SIZE}; line-height: 1.2; text-align: left; }}
nav.mantella-nav .mt-nav-group {{ display: flex; flex-direction: column; gap: 2px; min-width: 0; }}
nav.mantella-nav .mt-nav-label {{ font-family: {MONO_FONT}; font-size: 0.9em; font-weight: 400; color: {PAGE_DIM};
  padding-left: 2px; }}
nav.mantella-nav .mt-nav-links {{ display: flex; flex-wrap: wrap; gap: 6px; }}
nav.mantella-nav a {{ display: inline-flex; align-items: center; min-height: 44px; padding: 0 10px;
  font-family: {PAGE_FONT}; font-size: {BAR_SIZE}; font-weight: 600; white-space: nowrap;
  text-decoration: none !important; border-radius: {CONTROL_RADIUS};
  color: var(--mt-link-fg, {PAGE_TEXT}) !important; background: var(--mt-link-bg, transparent);
  border: 1px solid var(--mt-link-line, {CARD_BORDER}); }}
nav.mantella-nav a:hover {{ background: {CHIP_BG}; border-color: {PAGE_BRIGHT}; }}
nav.mantella-nav a:focus-visible {{ outline: 3px solid {_T['focus']}; outline-offset: 2px; }}
nav.mantella-nav a[aria-current=page] {{ font-weight: 700; color: {_T['hover_text']} !important;
  background: var(--mt-link-fg, {_T['hover_bg']}); border-color: var(--mt-link-fg, {_T['hover_bg']}); }}
/* the playthrough: at the right, as wide as the line has room for (its list is as wide as its names) */
nav.mantella-nav .mt-nav-world {{ margin-left: auto; flex: 1 1 12em; min-width: 12em; max-width: 21em; }}
nav.mantella-nav .mt-nav-world .mt-picker-list {{ left: auto; min-width: min(21em, 90vw); }}
/* the same box on every page: the pages set in larger type (and the Gradio ones, with styles of their own
   for every input) drew it taller and in their own size */
nav.mantella-nav .mt-nav-world input[role=combobox] {{ font-size: {BAR_SIZE} !important; line-height: 1.2 !important;
  height: 44px !important; min-height: 44px !important; box-sizing: border-box !important; }}
</style>"""


def nav_html(here: str = "") -> str:
    """here: the current path (e.g. "/roster/settler/00D157"); its page's link is marked. First a link that
    jumps over the bar (seen when the keyboard reaches it), last the place it jumps to."""
    current = _section(here)
    by_address = {href: (label, bg, fg, border) for href, label, bg, fg, border in PAGES}
    groups = []
    for number, (title, addresses) in enumerate(GROUPS):
        links = []
        for href in addresses:
            label, bg, fg, border = by_address[href]
            on = _section(href) == current
            icon, _, words = label.partition(" ")
            # a look without pictures in the bar leaves them out: a colour picture does not sit in a
            # one-colour bar
            shown = (f'<span aria-hidden="true">{icon} </span>' if _T["bar_icons"] else "") + words
            colours = (f' style="--mt-link-bg:{bg}; --mt-link-fg:{fg}; --mt-link-line:{border};"'
                       if _T["per_page_colours"] else "")
            links.append(f'<a href="{href}"{colours}{" aria-current=" + chr(34) + "page" + chr(34) if on else ""}>'
                         f'{shown}</a>')
        groups.append(f'<div class="mt-nav-group" role="group" aria-labelledby="mt-nav-group-{number}">'
                      f'<span class="mt-nav-label" id="mt-nav-group-{number}">{title}</span>'
                      f'<div class="mt-nav-links">{"".join(links)}</div></div>')
    return ('<a class="mt-skip" href="#mt-content">Skip to the page</a>'
            '<nav class="mantella-nav" aria-label="Pages">' + "".join(groups) + world_bar(here) + "</nav>"
            + _NAV_STYLE + '<div id="mt-content" tabindex="-1"></div>')


# What every page's buttons share: one that undoes or deletes something asks to be pressed a second time
# (data-again holds what it says meanwhile), so that a slip of a laser pointer costs nothing. Without the
# script the first press does it.
PAGE_JS = PICKER_JS + """
(function () {
  if (window.mtPageReady) { return; }
  window.mtPageReady = true;
  document.addEventListener('click', function (event) {
    var button = event.target.closest ? event.target.closest('button[data-again]') : null;
    if (!button || button.mtAsked) { return; }
    event.preventDefault();
    var words = button.textContent;
    button.mtAsked = true;
    button.textContent = button.getAttribute('data-again');
    setTimeout(function () { button.mtAsked = false; button.textContent = words; }, 6000);
  });
})();
"""

# for a Gradio page's <head> (gr.Blocks(head=PAGE_HEAD)): the bar reaches such a page as HTML set into it,
# and a script inside that HTML would never run
PAGE_HEAD = f"<script>{PAGE_JS}</script>"

NAV_ELEM_ID = "mantella-nav-block"
# on the Gradio pages the bar sat in a padded, bordered block inside the page margin and
# looked like a different header from the plain pages'. This strips the block and pulls the bar out to
# the page edges (Gradio 4 pads the app with --size-4). Nothing of it may cut off the bar's drop-down.
NAV_CSS = f"""
#{NAV_ELEM_ID}, #{NAV_ELEM_ID} > * {{
    padding: 0 !important; margin: 0 !important; border: none !important; border-radius: 0 !important;
    background: transparent !important; box-shadow: none !important; max-width: none !important;
    overflow: visible !important;
}}
#{NAV_ELEM_ID} {{
    margin: calc(-1 * var(--size-4, 16px)) calc(-1 * var(--size-4, 16px)) 0 !important;
    width: auto !important; position: relative; z-index: 50;
}}
#{NAV_ELEM_ID} .mantella-nav {{ border-radius: 0 !important; }}
#{NAV_ELEM_ID} .mantella-nav a, #{NAV_ELEM_ID} .mantella-nav a:hover {{ text-decoration: none !important; }}
"""


def nav_block(here: str):
    """The bar as a Gradio component, for the Gradio pages: pair with NAV_CSS in the Blocks' css and
    PAGE_HEAD as its head."""
    import gradio as gr
    # a callable: worked out each time the page opens, the page itself is built at server start
    return gr.HTML(lambda: nav_html(here), elem_id=NAV_ELEM_ID)


# The Gradio pages (settings, board) get the same look as a theme (page_theme) plus this
# stylesheet: the bar across the whole window with the page in the same centred column as the plain pages,
# the pages' one type size, and what the theme cannot reach (tabs, tooltips, the board's own HTML).
PAGE_CSS = TOKENS_CSS + PICKER_CSS + f"""
.gradio-container, .dark .gradio-container, body {{ background: {PAGE_BG} !important; color: {PAGE_TEXT} !important; }}
.gradio-container, .gradio-container * {{ font-family: {PAGE_FONT}; }}
.gradio-container {{ max-width: none !important; padding: var(--size-4, 16px) !important; font-size: var(--mt-size); }}
.gradio-container .contain > div {{ padding-bottom: 64px; }}
.gradio-container .contain > div > *:not(#{NAV_ELEM_ID}) {{
    max-width: calc(var(--mt-width) - 48px); width: 100%; margin-left: auto !important; margin-right: auto !important;
}}
.gradio-container .prose, .gradio-container .prose * {{ color: {PAGE_TEXT}; }}
.gradio-container .prose {{ font-size: var(--mt-size); line-height: 1.45; }}
.gradio-container .prose p {{ max-width: 72ch; }}
.gradio-container .prose h1, .gradio-container h1 {{ font-family: var(--mt-head-font); color: var(--mt-title);
    font-size: 1.6em; line-height: 1.15; margin: 0.4em 0 0.3em; }}
.gradio-container .prose h2, .gradio-container .prose h3, .gradio-container h2, .gradio-container h3 {{
    color: var(--mt-heading);
}}
.gradio-container label > span, .gradio-container .label-wrap > span,
.gradio-container span[data-testid="block-info"] {{ color: {PAGE_BRIGHT} !important; font-weight: 600; }}
.gradio-container .tab-nav button {{ font-size: var(--mt-size) !important; min-height: 44px; color: {PAGE_TEXT}; }}
.gradio-container .tab-nav button.selected {{ color: var(--mt-title); border-color: var(--mt-line); font-weight: 700; }}
.gradio-container input, .gradio-container textarea {{ font-size: var(--mt-size) !important; color: var(--mt-bright) !important; }}
.gradio-container input[type=text], .gradio-container input:not([type]) {{ min-height: 44px; }}
.gradio-container input::placeholder, .gradio-container textarea::placeholder {{ color: {PAGE_DIM} !important; opacity: 1; }}
.gradio-container button.lg, .gradio-container button.sm {{ min-height: 44px; font-weight: 700; }}
.gradio-container button.primary:hover, .gradio-container button.secondary:hover {{
    background: var(--mt-hover-bg) !important; color: var(--mt-hover-text) !important;
}}
.gradio-container button.stop {{ background: var(--mt-bad-bg) !important; color: var(--mt-bad) !important;
                                 border: 1px solid var(--mt-bad-line) !important; }}
.gradio-container button.stop:hover {{
    background: var(--mt-bad-hover-bg) !important; color: var(--mt-bad-hover-text) !important;
}}
/* whatever has the keyboard is outlined; said three times over, to win over the components' own rules */
.gradio-container.gradio-container.gradio-container input:focus-visible,
.gradio-container.gradio-container.gradio-container textarea:focus-visible,
.gradio-container.gradio-container.gradio-container button:focus-visible,
.gradio-container.gradio-container.gradio-container a:focus-visible,
.gradio-container.gradio-container.gradio-container [tabindex]:focus-visible {{
    outline: 3px solid var(--mt-focus) !important; outline-offset: 2px !important; }}
.gradio-container button.label-wrap {{ min-height: 44px; align-items: center; }}
.gradio-container ul.options li {{ font-size: var(--mt-size); min-height: 44px; }}
.gradio-container input[type=checkbox], .gradio-container input[type=radio] {{ width: 30px; height: 30px; }}
.gradio-container label:has(> input[type=checkbox]) {{ min-height: 44px; }}
footer {{ display: none !important; }}
.gradio-container button.mt-refresh {{ align-self: flex-end; }}
.mt-board {{ font-size: var(--mt-size); line-height: 1.45; }}
.mt-board h1 {{ font-size: 1.6em; line-height: 1.15; margin: 0 0 0.3em; }}
.mt-board h2 {{ font-size: 1.2em; line-height: 1.2; margin: 0 0 0.3em; }}
.mt-board .who {{ color: var(--mt-bright); }}
#mt-content:focus {{ outline: none; }}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition: none !important; animation: none !important; }}
}}
"""


def page_theme():
    """The Gradio theme of the look, in the pages' one type size."""
    import gradio as gr
    size = int(SIZE.rstrip("px"))
    # Gradio sets its labels and notes in the smaller steps: none is far below the body's size
    text = gr.themes.Size(name="mt_text", xxs=f"{size - 6}px", xs=f"{size - 5}px", sm=f"{size - 3}px", md=SIZE,
                          lg=SIZE, xl=f"{size + 4}px", xxl=f"{size + 8}px")
    return gr.themes.Soft(primary_hue="green", secondary_hue="zinc", neutral_hue="zinc",
                          text_size=text,
                          font=["Segoe UI", "system-ui", "sans-serif"],
                          font_mono=["Consolas", "ui-monospace", "monospace"]).set(
        body_background_fill=PAGE_BG, body_background_fill_dark=PAGE_BG,
        body_text_color=PAGE_TEXT, body_text_color_dark=PAGE_TEXT,
        body_text_color_subdued=PAGE_DIM, body_text_color_subdued_dark=PAGE_DIM,
        background_fill_primary=CARD_BG, background_fill_primary_dark=CARD_BG,
        background_fill_secondary=CHIP_BG, background_fill_secondary_dark=CHIP_BG,
        block_background_fill=CARD_BG, block_background_fill_dark=CARD_BG,
        block_border_color=CARD_BORDER, block_border_color_dark=CARD_BORDER,
        block_radius=CARD_RADIUS, block_shadow="none", block_shadow_dark="none",
        block_label_background_fill=CARD_BG, block_label_background_fill_dark=CARD_BG,
        block_label_text_color=PAGE_BRIGHT, block_label_text_color_dark=PAGE_BRIGHT,
        block_title_text_color=PAGE_BRIGHT, block_title_text_color_dark=PAGE_BRIGHT,
        border_color_primary=CARD_BORDER, border_color_primary_dark=CARD_BORDER,
        border_color_accent=OK_BORDER, border_color_accent_dark=OK_BORDER,
        color_accent_soft=CHIP_BG, color_accent_soft_dark=CHIP_BG,
        panel_background_fill=CARD_BG, panel_background_fill_dark=CARD_BG,
        panel_border_color=CARD_BORDER, panel_border_color_dark=CARD_BORDER,
        panel_border_width="1px", panel_border_width_dark="1px",
        container_radius=CARD_RADIUS,
        input_background_fill=INPUT_BG, input_background_fill_dark=INPUT_BG,
        input_border_color=INPUT_BORDER, input_border_color_dark=INPUT_BORDER,
        input_border_color_focus=_T["focus"], input_border_color_focus_dark=_T["focus"],
        input_border_width="2px", input_border_width_dark="2px",
        input_shadow="none", input_shadow_dark="none", input_shadow_focus="none", input_shadow_focus_dark="none",
        input_radius=CONTROL_RADIUS,
        checkbox_background_color=INPUT_BG, checkbox_background_color_dark=INPUT_BG,
        checkbox_border_color=INPUT_BORDER, checkbox_border_color_dark=INPUT_BORDER,
        checkbox_background_color_selected=OK_TEXT, checkbox_background_color_selected_dark=OK_TEXT,
        checkbox_border_color_selected=OK_TEXT, checkbox_border_color_selected_dark=OK_TEXT,
        checkbox_border_radius=f"min(4px, {CONTROL_RADIUS})",
        checkbox_border_width="2px", checkbox_border_width_dark="2px",
        button_primary_background_fill=_T["hover_bg"], button_primary_background_fill_dark=_T["hover_bg"],
        button_primary_background_fill_hover=_T["hover_bg"], button_primary_background_fill_hover_dark=_T["hover_bg"],
        button_primary_text_color=_T["hover_text"], button_primary_text_color_dark=_T["hover_text"],
        button_primary_text_color_hover=_T["hover_text"], button_primary_text_color_hover_dark=_T["hover_text"],
        button_primary_border_color=OK_BORDER, button_primary_border_color_dark=OK_BORDER,
        button_secondary_background_fill=CHIP_BG, button_secondary_background_fill_dark=CHIP_BG,
        button_secondary_background_fill_hover=_T["hover_bg"], button_secondary_background_fill_hover_dark=_T["hover_bg"],
        button_secondary_text_color=PAGE_TEXT, button_secondary_text_color_dark=PAGE_TEXT,
        button_secondary_text_color_hover=_T["hover_text"], button_secondary_text_color_hover_dark=_T["hover_text"],
        button_secondary_border_color=INPUT_BORDER, button_secondary_border_color_dark=INPUT_BORDER,
        button_shadow="none", button_shadow_hover="none", button_shadow_active="none",
        button_large_radius=CONTROL_RADIUS, button_small_radius=CONTROL_RADIUS,
        input_text_size="*text_md", input_padding="*spacing_md",
    )


_BODY = re.compile(r"<body[^>]*>", re.IGNORECASE)


def with_nav(html: str, here: str) -> str:
    """The page with the bar and the pages' script right after its <body> tag; unchanged if it has none."""
    m = _BODY.search(html)
    if not m:
        return html
    return html[:m.end()] + nav_html(here) + f"<script>{PAGE_JS}</script>" + html[m.end():]
