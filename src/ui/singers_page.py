"""The bar singers page: the packs, their songs, who sings what, and how to
make and change a pack.

Served at /singers. Everything is read fresh from disk per request - the
packs in Documents/My Games/Mantella/singers (the user's own files, only
ever read) and singers_state.json beside the registry (who holds which
pack) - plus what is on stage now (src.bar_singers.describe_stage). The
packs come first; how to make, build and change one is four parts under
them that open when pressed.

The stage name and the act line can be edited here; they are
saved into the pack's singer.json (save_act), which stays where they live.
The game side notices the change and rewrites the bio of whoever holds the
act. Song titles too (save_title, into _built/songs.json; the server reads
that file each time it picks a song). Everything else on the page says which
file to edit.
"""
import html as _html

from src.ui.nav import SHARED_CSS
import json
import pathlib

from src.singer_packs import AUDIO_EXT, sha1_of

_e = _html.escape


def read_packs(root: pathlib.Path) -> list[dict]:
    """Every pack folder under root, built or not: its singer.json, its built
    songs (songs.json), and the song files not built yet."""
    packs = []
    if not root.is_dir():
        return packs
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        meta_file, built_file = d / "singer.json", d / "_built" / "songs.json"
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        except ValueError as e:
            meta = {"error": f"singer.json is not valid JSON: {e}"}
        built, built_error = {}, ""
        if built_file.exists():
            try:
                built = json.loads(built_file.read_text(encoding="utf-8"))
            except ValueError as e:
                built_error = f"songs.json is not valid JSON: {e}"
        songs = built.get("songs", [])
        # a file in songs/ that the next build would add: not built, and not a
        # byte-identical copy of one that is (the build skips those; a second
        # recording of the same title is a version and is built)
        done = {s.get("source") for s in songs}
        seen = {s.get("sha1") for s in songs if s.get("sha1")}
        waiting = []
        folder = d / "songs"
        for src in sorted(folder.iterdir()) if folder.is_dir() else []:
            if src.suffix.lower() not in AUDIO_EXT or src.name in done:
                continue
            digest = sha1_of(src)
            if digest not in seen:
                seen.add(digest)
                waiting.append(src.name)
        packs.append({"dir": d, "id": meta.get("id") or built.get("id") or d.name, "meta": meta,
                      "voice": built.get("voice", ""), "songs": songs, "waiting": waiting,
                      "built": built_file.exists(), "songs_json": built_file,
                      "error": meta.get("error") or built_error})
    return packs


def read_holders(state_path: pathlib.Path, world: str | None = None) -> dict[str, list[tuple[str, str]]]:
    """pack id -> [(settler name, ref id)] from singers_state.json; of one playthrough, given one."""
    from src.ui.settler_roster import world_of_key
    out: dict[str, list[tuple[str, str]]] = {}
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for ref, held in state.items():
        if world and world_of_key(ref) != world:
            continue
        if isinstance(held, dict) and held.get("pack"):
            name = (held.get("before") or {}).get("assigned_name") or ref
            out.setdefault(held["pack"], []).append((name, ref))
    return out


def _minutes(seconds) -> str:
    try:
        s = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    return f"{s // 60}:{s % 60:02d}"


ACT_WORDS = ("name", "stage", "she", "her")
MAX_STAGE = 60
MAX_ACT = 600


def check_act(template: str) -> str:
    """"" when the act line is usable, else what is wrong with it."""
    import string
    try:
        fields = [f for _, f, _, _ in string.Formatter().parse(template) if f is not None]
    except ValueError as e:
        return f"the act line has a stray {{ or }} ({e})"
    unknown = sorted({f for f in fields if f not in ACT_WORDS})
    if unknown:
        return "unknown word(s) in braces: " + ", ".join("{" + u + "}" for u in unknown) + \
               " - only {name}, {stage}, {she} and {her} are filled in"
    return ""


def save_act(root: pathlib.Path, folder: str, stage_name: str, act: str) -> tuple[bool, str]:
    """The pack's stage name and act line, written into its singer.json (other keys kept,
    the previous file kept as singer.json.bak). folder: the pack's folder name under root.
    An empty act line means the default one. (ok, message)."""
    import os
    root = pathlib.Path(root)
    d = (root / folder).resolve()
    if not folder or d.parent != root.resolve() or not d.is_dir():
        return False, f"no pack folder called {folder!r}"
    stage_name = " ".join(str(stage_name or "").split())
    act = " ".join(str(act or "").split())
    if not stage_name:
        return False, "the stage name is empty"
    if len(stage_name) > MAX_STAGE or len(act) > MAX_ACT:
        return False, f"too long (stage name up to {MAX_STAGE} characters, act line up to {MAX_ACT})"
    problem = check_act(act) if act else ""
    if problem:
        return False, problem
    meta_file = d / "singer.json"
    meta = {}
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except ValueError as e:
            return False, f"singer.json is not valid JSON - fix it by hand first ({e})"
        if not isinstance(meta, dict):
            return False, "singer.json is not a JSON object - fix it by hand first"
        (d / "singer.json.bak").write_bytes(meta_file.read_bytes())
    meta["stage_name"] = stage_name
    if act:
        meta["act"] = act
    else:
        meta.pop("act", None)
    tmp = d / "singer.json.tmp"
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, meta_file)
    return True, "saved"


MAX_TITLE = 120
TITLE_MARKS = set(" '’‘-–—,.!?&()/:;#+")


def check_title(title: str) -> str:
    """"" when the title is usable, else what is wrong with it. Letters (any language),
    digits and ordinary punctuation only: the title is read into settlers' prompts as
    singing "<title>", so a double quote, a control character or an emoji has no place in it.
    (songs.json itself cannot be broken - json.dumps escapes everything.)"""
    import unicodedata
    if '"' in title or '“' in title or '”' in title:
        return "no double quotes in a title (settlers hear it inside quotes) - use ' instead"
    bad = sorted({c for c in title if c not in TITLE_MARKS and unicodedata.category(c)[0] not in "LN"})
    if bad:
        shown = " ".join(c if c.isprintable() else f"U+{ord(c):04X}" for c in bad)
        return f"letters, numbers and ordinary punctuation only - not: {shown}"
    return ""


def save_title(root: pathlib.Path, folder: str, source: str, title: str) -> tuple[bool, str]:
    """One song's title (what settlers hear it called), written into the pack's
    _built/songs.json (the previous file kept as songs.json.bak). source: the song's
    "source" file name, which says which song it is and is never changed. (ok, message)."""
    import os
    root = pathlib.Path(root)
    d = (root / folder).resolve()
    if not folder or d.parent != root.resolve() or not d.is_dir():
        return False, f"no pack folder called {folder!r}"
    title = " ".join(str(title or "").split())
    if not title:
        return False, "the title is empty"
    if len(title) > MAX_TITLE:
        return False, f"too long (a title is up to {MAX_TITLE} characters)"
    problem = check_title(title)
    if problem:
        return False, problem
    built_file = d / "_built" / "songs.json"
    if not built_file.exists():
        return False, "this pack is not built yet"
    try:
        built = json.loads(built_file.read_text(encoding="utf-8"))
    except ValueError as e:
        return False, f"songs.json is not valid JSON - fix it by hand first ({e})"
    songs = built.get("songs") if isinstance(built, dict) else None
    hits = [s for s in songs or [] if isinstance(s, dict) and s.get("source") == source]
    if not source or not hits:
        return False, f"no song from {source!r} in this pack (rebuilt meanwhile? reload the page)"
    (d / "_built" / "songs.json.bak").write_bytes(built_file.read_bytes())
    for s in hits:
        s["title"] = title
    tmp = d / "_built" / "songs.json.tmp"
    tmp.write_text(json.dumps(built, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, built_file)
    return True, "saved"


# --- making and building a pack from the page (src/singer_maker.py, src/singer_builds.py, src/singer_tools.py) ---

_BUILD_WORDS = {"queued": "Waiting its turn to be built", "waiting": "Paused while you are in a conversation",
                "building": "Being built", "done": "Built", "failed": "The build stopped",
                "stopped": "The build was stopped"}
SOUND_KINDS = "audio/*,.mp3,.wav,.ogg,.flac,.m4a,.aac,.wma,.opus"


def _new_singer_card(typed: dict | None = None) -> str:
    typed = typed or {}
    sex = typed.get("gender", "")
    return ("<section id='new'><h2>New singer</h2>"
            "<p class='sub'>A singer is someone's talking voice and their songs. Give both here and press the button: "
            "the rest is done for you.</p>"
            "<form class='edit make' method='post' action='/singers/new' enctype='multipart/form-data'>"
            "<label for='new-name'>1. Who is it?<span class='hint'>The name settlers will know the act by, for example "
            "the artist's name.</span></label>"
            f"<input id='new-name' name='stage_name' value='{_e(typed.get('stage_name', ''))}' maxlength='{MAX_STAGE}' required>"
            "<fieldset><legend>2. A woman or a man?<span class='hint'>A settler of the same gender takes the part."
            "</span></legend>"
            f"<label class='pick'><input type='radio' name='gender' value='F'{' checked' if sex == 'F' else ''} required> Woman</label>"
            f"<label class='pick'><input type='radio' name='gender' value='M'{' checked' if sex == 'M' else ''}> Man</label></fieldset>"
            "<label for='new-voice'>3. A recording of them talking<span class='hint'>10 to 40 seconds from an interview "
            "or stage talk, with no music behind it. It is how they sound when they speak to you.</span></label>"
            f"<input id='new-voice' type='file' name='voice' accept='{SOUND_KINDS}' required>"
            "<label for='new-songs'>4. Their songs<span class='hint'>Pick as many files as you like. One clear singer over "
            "a quiet band works best; groups and duets do not.</span></label>"
            f"<input id='new-songs' type='file' name='songs' accept='{SOUND_KINDS}' multiple required>"
            "<button type='submit'>Make this singer</button>"
            "<span class='hint'> The songs are then built in the background: a few minutes each.</span></form></section>")


def _tools_card(tools: dict) -> str:
    if tools.get("installed"):
        return ""
    state, log = tools.get("state", ""), tools.get("log") or []
    if state == "installing":
        body = (f"<p class='warn' role='status' data-live='tools'>Installing: {_e(tools.get('step') or 'starting')}...</p>"
                "<p class='hint'>This page updates by itself. You can leave it and come back.</p>")
    else:
        fault = (f"<p class='bad' role='alert'>The last install did not finish: {_e(tools.get('fault'))}</p>"
                 if state == "failed" and tools.get("fault") else "")
        body = (f"{fault}<form method='post' action='/singers/tools/install'>"
                "<button type='submit'>Install the singer tools</button>"
                "<span class='hint'> A one-time download of up to 3 GB. Needs the internet.</span></form>")
    seen = ("<details><summary>What it has done so far</summary><ul>" + "".join(f"<li>{_e(l)}</li>" for l in log)
            + "</ul></details>") if log else ""
    return ("<section id='tools' class='stage'><h2>Singer tools are not installed yet</h2>"
            "<p>A song has to be split into the voice, which the singer sings, and the band, which the speakers play. "
            "The tool that does the split is installed once, here. Songs cannot be built until it is.</p>"
            f"{body}{seen}</section>")


def _build_part(p: dict, build: dict, tools_ready: bool) -> str:
    """What stands between this singer's recordings and the stage: the build's state and its button."""
    folder, state = p["dir"].name, build.get("state", "")
    busy = state in ("queued", "waiting", "building")
    line = ""
    if state:
        detail = ""
        if busy and build.get("song"):
            detail = f": {_e(build['song'])}"
        elif state == "failed":
            detail = f": {_e(build.get('fault', ''))}"
        elif state == "done" and build.get("skipped"):
            detail = f". Could not be built: {_e(', '.join(build['skipped']))}"
        line = (f"<p class='{'bad' if state == 'failed' else 'warn' if busy else 'ok'}' role='status' "
                f"data-live='build' data-singer='{_e(folder)}'>{_BUILD_WORDS.get(state, state)}{detail}</p>")
    hidden = f"<input type='hidden' name='folder' value='{_e(folder)}'>"
    if busy:
        button = (f"<form class='inline' method='post' action='/singers/stop'>{hidden}"
                  "<button type='submit'>Stop after this song</button></form>")
    elif not tools_ready:
        button = "<p class='hint'>Install the singer tools (top of the page) to build songs.</p>"
    elif p["waiting"] or not p["built"]:
        count = len(p["waiting"])
        button = (f"<form class='inline' method='post' action='/singers/build'>{hidden}"
                  f"<button type='submit'>Build {count} new song{'s' if count != 1 else ''}</button></form>"
                  if count else "")
    else:
        button = ""
    back = ""
    if (p["dir"] / "_built" / "songs.json.previous").is_file() and not busy:
        back = (f"<form class='inline' method='post' action='/singers/back'>{hidden}"
                "<button type='submit' class='quiet'>Go back to the songs as they were before the last build</button></form>")
    return f"<div class='build'>{line}{button}{back}</div>"


def _files_part(p: dict) -> str:
    """Adding songs, replacing the talking voice, taking a song or the singer away."""
    folder = p["dir"].name
    hidden = f"<input type='hidden' name='folder' value='{_e(folder)}'>"
    waiting = ""
    if p["waiting"]:
        items = "".join(
            f"<li>{_e(n)} <form class='inline' method='post' action='/singers/song/remove'>{hidden}"
            f"<input type='hidden' name='file' value='{_e(n)}'><button type='submit' class='quiet' "
            f"aria-label='Take {_e(n)} out'>Take out</button></form></li>" for n in p["waiting"])
        waiting = f"<div class='row'>Added, not built yet:<ul>{items}</ul></div>"
    return (f"{waiting}<details class='more'><summary>Add songs, change the talking voice, or remove this singer</summary>"
            f"<form class='edit' method='post' action='/singers/songs' enctype='multipart/form-data'>{hidden}"
            f"<label for='songs-{_e(folder)}'>More songs<span class='hint'>The same recording twice is kept once; a second "
            "recording of a song becomes another version of it.</span></label>"
            f"<input id='songs-{_e(folder)}' type='file' name='songs' accept='{SOUND_KINDS}' multiple required>"
            "<button type='submit'>Add these songs</button></form>"
            f"<form class='edit' method='post' action='/singers/voice' enctype='multipart/form-data'>{hidden}"
            f"<label for='voice-{_e(folder)}'>Another recording of them talking<span class='hint'>Replaces the one in use. "
            "The old one is kept and can be put back.</span></label>"
            f"<input id='voice-{_e(folder)}' type='file' name='voice' accept='{SOUND_KINDS}' required>"
            "<button type='submit'>Use this recording</button></form>"
            f"<form method='post' action='/singers/remove'>{hidden}"
            "<button type='submit' class='remove' data-again='Press again to remove' aria-live='polite'>"
            "Remove this singer</button>"
            "<span class='hint'> Their recordings and built songs are kept and can be put back.</span></form></details>")


def _removed_card(removed: list) -> str:
    if not removed:
        return ""
    words = {"song removed": "song", "singer removed": "singer", "voice": "talking voice"}
    items = "".join(
        f"<li>{_e(r.get('file') or r.get('singer'))} <span class='dim'>({words.get(r['what'], r['what'])} of "
        f"{_e(r.get('singer'))})</span> <form class='inline' method='post' action='/singers/putback'>"
        f"<input type='hidden' name='kept_as' value='{_e(r['kept_as'])}'><button type='submit' class='quiet'>Put back"
        "</button></form></li>" for r in removed)
    return (f"<details class='card' id='removed'><summary><h2>Removed</h2><span class='count'>{len(removed)}</span>"
            f"</summary><p class='hint'>Nothing you remove is deleted.</p><ul>{items}</ul></details>")


_LIVE_SCRIPT = """
  // while something is being built or installed, the page asks how it is going and shows it; when it ends
  // the page is loaded again, so the new songs are listed
  (function () {
    var lines = document.querySelectorAll('[data-live]');
    if (!lines.length) { return; }
    var words = WORDS;
    function ask() {
      fetch('/singers/status', { headers: { 'Accept': 'application/json' } })
        .then(function (r) { return r.json(); })
        .then(function (now) {
          var going = false;
          lines.forEach(function (line) {
            if (line.getAttribute('data-live') === 'tools') {
              if (now.tools.state === 'installing') { going = true; line.textContent = 'Installing: ' + (now.tools.step || 'starting') + '...'; }
              return;
            }
            var b = now.builds[line.getAttribute('data-singer')] || {};
            if (['queued', 'waiting', 'building'].indexOf(b.state) !== -1) {
              going = true;
              line.textContent = (words[b.state] || b.state) + (b.song ? ': ' + b.song : '');
            }
          });
          if (going) { setTimeout(ask, 3000); } else { location.reload(); }
        })
        .catch(function () { setTimeout(ask, 6000); });
    }
    if (document.querySelector('[data-live].warn')) { setTimeout(ask, 3000); }
  })();
"""

_HOW_TO = """
  <details class="card" id="make"><summary><h2>Making a good singer</h2></summary>
    <ul>
      <li><b>The talking recording</b> is how they sound when they speak to you: 10 to 40 seconds of the artist
        talking, from an interview or stage talk, with no music behind it.</li>
      <li><b>The songs</b> work best with one clear singer over a quiet band; studio recordings of the 1940s and
        1950s split cleanly. Groups and duets do not work: there is no one voice to copy.</li>
      <li><b>A song's title</b> is taken from its file name. Change it under the singer's songs at any time.</li>
      <li><b>Two recordings of one song</b> are both kept, and the singer picks one each time it comes round. The
        same file added twice is kept once.</li>
    </ul>
  </details>

  <details class="card" id="build"><summary><h2>What building does</h2></summary>
    <ul>
      <li>Each song is split into the voice, which the singer sings with moving lips, and the band, which the
        speakers play. That takes a few minutes a song, in the background.</li>
      <li>A song is listed as soon as it is built. Closing Mantella in the middle loses at most the song being
        worked on, and the build goes on at the next start.</li>
      <li>A build pauses while you are in a conversation and carries on after it.</li>
      <li>Songs already built are never built again. A song with no words is marked instrumental and never sung.</li>
      <li>The list of songs as it was before a build is kept: one button under the singer goes back to it.</li>
    </ul>
  </details>
"""



def _edit_form(p: dict) -> str:
    from src.bar_singers import act_line
    meta = p["meta"]
    if p["error"] and "singer.json" in p["error"]:
        return ""                                  # nothing to edit until the singer is made again
    stage = meta.get("stage_name") or p["id"]
    gender = str(meta.get("gender", ""))
    act = meta.get("act", "") if isinstance(meta.get("act", ""), str) else ""
    default = act_line("{name}", "{stage}", gender)
    preview = act_line("Colleen Pryce", stage, gender, act)
    folder = p["dir"].name
    return (f"<form class='edit' method='post' action='/singers/act' data-folder='{_e(folder)}'>"
            f"<input type='hidden' name='folder' value='{_e(folder)}'>"
            f"<label>Stage name<input name='stage_name' value='{_e(stage)}' maxlength='{MAX_STAGE}' required></label>"
            f"<label>Act line <span class='hint'>What settlers are told about the act. Leave it empty for the usual "
            f"line; {{name}} {{stage}} {{she}} {{her}} are filled in.</span><textarea name='act' rows='3' "
            f"maxlength='{MAX_ACT}' placeholder='{_e(default)}'>{_e(act)}</textarea></label>"
            f"<div class='preview hint'>As a settler hears it: <span>{_e(preview)}</span></div>"
            f"<button type='submit'>Save name and act line</button>"
            f"<span class='saved' role='status' aria-live='polite'></span></form>")


def _pack_section(p: dict, holders: dict, build: dict | None = None, tools_ready: bool = True) -> str:
    meta = p["meta"]
    stage = meta.get("stage_name") or p["id"]
    gender = {"M": "male", "F": "female"}.get(str(meta.get("gender", "")).upper(), "gender not set")
    who = holders.get(p["id"], [])
    held = (", ".join(f"<b>{_e(n)}</b> <span class='dim'>({_e(r)})</span>" for n, r in who)
            if who else "<span class='dim'>nobody yet - free for the next settler of that gender</span>")
    parts = [f"<section id='singer-{_e(p['dir'].name)}'><h2>{_e(stage)}<span class='count'>{_e(gender)}</span></h2>",
             f"<div class='row'>Sung by: {held}</div>",
             _build_part(p, build or {}, tools_ready),
             _edit_form(p)]
    if p["error"]:
        parts.append(f"<div class='warn'>{_e(p['error'])}</div>")
    if not p["built"]:
        parts.append("<div class='warn'>No songs are built yet, so no settler is given this act.</div>")
    elif not p["voice"]:
        parts.append("<div class='warn'>There is no recording of them talking, so no settler is given this act. "
                     "Add one below, then build.</div>")
    sung = [s for s in p["songs"] if not s.get("instrumental")]
    if p["built"] and not sung:
        parts.append("<div class='warn'>No songs with words - this pack is never given out.</div>")
    if p["songs"]:
        folder = p["dir"].name
        rows = "".join(
            "<tr" + (" class='instr'" if s.get("instrumental") else "") + ">"
            f"<td class='name'><form class='title' method='post' action='/singers/title'>"
            f"<input type='hidden' name='folder' value='{_e(folder)}'>"
            f"<input type='hidden' name='source' value='{_e(s.get('source', ''))}'>"
            f"<input name='title' value='{_e(s.get('title', ''))}' maxlength='{MAX_TITLE}' required "
            f"aria-label='Title of {_e(s.get('source', ''))}'>"
            f"<button type='submit' aria-label='Save the title of {_e(s.get('source', ''))}'>Save</button>"
            f"<span class='saved' role='status' aria-live='polite'></span></form>"
            f"<div class='src'>{_e(s.get('source', ''))}</div></td>"
            f"<td class='dim'>{_minutes(s.get('duration'))}</td>"
            f"<td class='dim'>{'instrumental - not sung' if s.get('instrumental') else ''}</td>"
            "</tr>" for s in p["songs"])
        # a pack's songs are a heading with their count until it is pressed: a dozen packs of a dozen songs
        # were a page nobody reached the end of
        count = len(p["songs"])
        parts.append(f"<details class='songs'><summary><h3>Songs</h3><span class='count'>{count}</span>"
                     "<span class='hint'>Press to see them and change a title.</span></summary>"
                     "<table><thead><tr><th scope='col'>Song title, as settlers hear it</th><th scope='col'>Length</th>"
                     f"<th scope='col'><span class='unseen'>Note</span></th></tr></thead><tbody>{rows}</tbody></table>")
        parts.append("<div class='path'>Change a title and press Save: it is used from the next song on.</div></details>")
    parts.append(_files_part(p))
    parts.append("</section>")
    return "".join(parts)


def build_singers_html(root: pathlib.Path, state_path: pathlib.Path, on_stage: str = "",
                       world: str | None = None, builds: dict | None = None, tools: dict | None = None,
                       removed: list | None = None, message: str = "", fault: str = "",
                       typed: dict | None = None) -> str:
    """builds: each singer's build as it stands (src/singer_builds.py). tools: the vocal separator's install
    (src/singer_tools.py; left out = installed). removed: what can be put back. typed: the New singer form as
    it was sent, when it was refused."""
    builds, tools = builds or {}, ({"installed": True} if tools is None else tools)
    packs = [p for p in read_packs(root) if p["meta"] or p["built"]]
    banner = ""
    if fault:
        banner = f"<div class='banner wrong' id='fault' role='alert'>{_e(fault)}</div>"
    elif message:
        banner = f"<div class='banner saved' id='message' role='status'>{_e(message)}</div>"
    making = _tools_card(tools) + _new_singer_card(typed)
    gone = _removed_card(removed or [])
    live = _LIVE_SCRIPT.replace("WORDS", json.dumps(_BUILD_WORDS))
    holders = read_holders(state_path, world)
    stage = (f"<section class='stage'><h2>On stage</h2><p>{_e(on_stage)}</p></section>"
             if on_stage else "")
    if packs:
        body = "".join(_pack_section(p, holders, builds.get(p["dir"].name), bool(tools.get("installed")))
                       for p in packs)
    else:
        body = "<section><h2>No singers yet</h2><p>Make the first one with the form above.</p></section>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Bar Singers - Mantella</title>
<style>
{SHARED_CSS}
  main section {{ overflow-wrap: break-word; }}
  section.stage {{ border-color: var(--mt-ok-line); border-width: 2px; }}
  .row {{ margin: 0.2em 0 0.5em; }}
  td {{ vertical-align: top; }}
  /* a heading or a length is never broken in the middle of a word */
  th, td:nth-child(2) {{ white-space: nowrap; }}
  td.name {{ width: 70%; }}
  tr.instr td {{ color: var(--mt-dim); }}
  .src {{ color: var(--mt-dim); font-size: 0.85em; font-weight: 400; overflow-wrap: anywhere; }}
  .warn {{ margin: 0.3em 0; }}
  .path {{ color: var(--mt-dim); font-size: 0.85em; margin-top: 0.5em; overflow-wrap: anywhere; }}
  li {{ margin: 0.2em 0; }}
  pre {{ overflow-wrap: anywhere; }}
  form.edit {{ margin: 0.4em 0 0.7em; padding: 0.6em 0.8em; background: var(--mt-chip);
              border: 1px solid var(--mt-rule); border-radius: var(--mt-ctl-radius); max-width: 44em; }}
  form.edit label {{ display: block; margin: 0 0 0.5em; }}
  form.edit label .hint {{ display: block; font-weight: 400; }}
  form.edit input, form.edit textarea {{ display: block; width: 100%; margin-top: 0.15em; }}
  form.edit .preview {{ margin: 0 0 0.5em; }}
  form.edit .saved {{ margin-left: 0.7em; }}
  form.title {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.4em; margin: 0; }}
  form.title input {{ flex: 1 1 10em; min-width: 0; font-weight: 600; }}
  form.title .saved {{ font-size: 0.85em; }}
  form.make, details.more form.edit {{ max-width: 52em; }}
  form.edit input[type=file] {{ margin-bottom: 0.6em; }}
  form.edit fieldset {{ border: 0; padding: 0; margin: 0 0 0.6em; }}
  form.edit legend {{ padding: 0; font-weight: 600; }}
  form.edit label.pick {{ display: inline-flex; align-items: center; gap: 0.4em; margin-right: 1.2em; min-height: 44px; }}
  /* the round buttons keep their own size: the rule that stretches a form's boxes to its width made them slivers */
  form.edit label.pick input {{ display: inline-block; width: 28px; height: 28px; flex: 0 0 28px; margin: 0; }}
  form.edit legend .hint {{ display: block; font-weight: 400; }}
  form.inline {{ display: inline-block; margin: 0 0.5em 0.4em 0; }}
  .build {{ margin: 0.3em 0 0.6em; }}
  details.more {{ margin-top: 0.6em; }}
  details.more > summary {{ cursor: pointer; min-height: 44px; }}
  details.card ul, details.card p, details.card pre {{ max-width: 80ch; }}
</style>
</head>
<body>
<main>
  <h1>Bar Singers</h1>
  <p class="sub">A settler you put on a Singing Settler microphone sings one of these packs, in the artist's voice.
    Make a singer here from recordings of your own, and change a stage name, what settlers are told about the act,
    or a song's title.</p>
  {banner}
  {stage}
  {making}
  {body}
  {gone}

  <script>
  // Saved in the background; the page stays where it is. Without script the form posts
  // and the page comes back. A settler holding the act has the new line from their next
  // conversation (the server checks the file at each conversation start and singer event).
  document.querySelectorAll("form.edit[action='/singers/act']").forEach(function (f) {{
    f.addEventListener('submit', function (ev) {{
      ev.preventDefault();
      var out = f.querySelector('.saved');
      out.className = 'saved dim'; out.textContent = 'saving...';
      fetch(f.action, {{ method: 'POST', body: new FormData(f), headers: {{ 'Accept': 'application/json' }} }})
        .then(function (r) {{ return r.json(); }})
        .then(function (j) {{
          out.className = 'saved ' + (j.ok ? 'ok' : 'bad');
          out.textContent = j.ok ? 'Saved - a settler with this act has it from their next conversation.' : j.message;
          if (j.ok && j.preview) {{ f.querySelector('.preview span').textContent = j.preview; }}
          if (j.ok && j.stage_name) {{ f.closest('section').querySelector('h2').firstChild.textContent = j.stage_name; }}
        }})
        .catch(function () {{ out.className = 'saved bad'; out.textContent = 'Could not reach Mantella.'; }});
    }});
  }});
  // a link to one of the how-to parts opens that part
  function openPart() {{
    var part = location.hash ? document.getElementById(location.hash.slice(1)) : null;
    if (part && part.tagName === 'DETAILS') {{ part.open = true; part.scrollIntoView(); }}
  }}
  window.addEventListener('hashchange', openPart);
  window.addEventListener('DOMContentLoaded', openPart);
  // a song title: saved the same way
  document.querySelectorAll('form.title').forEach(function (f) {{
    f.addEventListener('submit', function (ev) {{
      ev.preventDefault();
      var out = f.querySelector('.saved');
      out.className = 'saved dim'; out.textContent = 'saving...';
      fetch(f.action, {{ method: 'POST', body: new FormData(f), headers: {{ 'Accept': 'application/json' }} }})
        .then(function (r) {{ return r.json(); }})
        .then(function (j) {{
          out.className = 'saved ' + (j.ok ? 'ok' : 'bad');
          out.textContent = j.ok ? 'Saved' : j.message;
          if (j.ok && j.title) {{ f.querySelector('input[name=title]').value = j.title; }}
        }})
        .catch(function () {{ out.className = 'saved bad'; out.textContent = 'Could not reach Mantella.'; }});
    }});
  }});
  {live}
  </script>

  <details class="card" id="how"><summary><h2>How it works</h2></summary>
    <ul>
      <li>Assign a <b>generic settler</b> (never a named NPC or a child) to a Singing Settler <b>Singer's
        Microphone</b> (a Karaoke Microphone is not assignable; settlers use it on their own and it is not
        tracked). They get a random free pack of their gender - there is no way to choose which. They keep
        their own name and become that artist's impersonator: the pack's voice, their own bio plus a line
        about the act.</li>
      <li>Assign them to any other job and their own voice and bio come back.</li>
      <li>Singing Settler runs the show (hours, walk to the mic, breaks). Mantella picks the song: a shuffled
        round of the pack's songs, no repeats until all are sung.</li>
      <li>While a song plays the singer is kept out of Mantella conversations. Everyone else keeps talking,
        and knows who is singing what.</li>
      <li>Needs: Singing Settler, MantellaBarSingers.esp, VRACollision v6 or later, the Mantella server running.
        Without the server the songs are silent.</li>
    </ul>
  </details>

{_HOW_TO}
</main>
</body>
</html>"""
