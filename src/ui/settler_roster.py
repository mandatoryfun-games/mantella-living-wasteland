"""The settler roster page: who is at which settlement, and their job.

Served at /roster. Data is the generic NPC registry - every named settler
Mantella has given an identity to - filtered to those actually SIGHTED
(a conversation happened while a settlement context was attached). The
several hundred never-sighted entries are a count, not a listing.

A long playthrough has hundreds of settlers: a box at the top finds one by
name, job or settlement, and only the settlements visited last are open -
the others are a heading with their count until pressed.
"""
import html as _html

from src.settler_voices import is_ghoul_race
from src.ui.nav import SHARED_CSS
from src.ui.picker import choices_html, picker_html

# how many settlements are open when the page opens (the most recently visited)
OPEN_SETTLEMENTS = 3
PENDING = "Saved. They speak with it from their next conversation."


def _day(days: float) -> str:
    return f"day {int(days)}" if days else ""


def _voice_cell(r, voice_pool, pending, sources=None, number: int = 0) -> str:
    """The Voice cell: plain text, or - given a pool - a list of the voices for the settler's gender and a
    Save button. The form posts to /roster/voice, which queues the change for the game process; until it is
    applied the queued voice shows picked and marked as waiting.

    sources: where the lists of choices this cell needs are collected ({block id: [voices]}): a list is
    written into the page once, however many settlers pick from it. number: makes the box's id."""
    if not voice_pool:
        return f"<td class='dim'>{_html.escape(r.voice_model)}</td>"
    ref = getattr(r, "ref_id", "")
    queued = (pending or {}).get(ref, "")
    current = queued or r.voice_model
    key = "female" if r.gender == 1 else "male"
    voices = list(voice_pool.get(key, [])) + list(voice_pool.get(key + "_extra", []))
    source = f"voices-{key}"
    if is_ghoul_race(getattr(r, "race", "")):
        voices = list(voice_pool.get(key + "_ghoul", [])) + voices
        source += "-ghoul"
    if sources is not None:
        sources.setdefault(source, voices)
    note = (f"<span class='pending' role='status'>{PENDING}</span>" if queued
            else "<span class='pending' role='status'></span>")
    # a voice they have that is not in the list stays a choice: the box adds what is set to its list
    box = picker_html("voice", f"voice-{number}", value=current, shown=current, source=source,
                      placeholder="none", label=f"Voice of {r.assigned_name}")
    return ("<td class='voice'>"
            "<form action=\"/roster/voice\" method=\"post\" class=\"voice-form\">"
            f"<input type=\"hidden\" name=\"ref_id\" value=\"{_html.escape(ref)}\">"
            f"{box}<button type=\"submit\" aria-label=\"Save the voice of {_html.escape(r.assigned_name)}\">Save</button>"
            f"{note}</form></td>")


def world_of_key(key: str) -> str:
    """The playthrough a registry key belongs to: "<ref>@<world>", or the first one ("default")."""
    return key.split("@", 1)[1] if "@" in key else "default"


def build_roster_html(entries, voice_pool=None, pending=None) -> str:
    sighted = [e for e in entries if getattr(e, "last_seen_settlement", "")]
    unsighted = len(list(entries)) - len(sighted)

    by_settlement: dict[str, list] = {}
    for e in sighted:
        by_settlement.setdefault(e.last_seen_settlement, []).append(e)

    sections, sources, number = [], {}, 0
    # Most recently visited settlements first; residents newest-sighting first.
    for place, (settlement, residents) in enumerate(sorted(
            by_settlement.items(),
            key=lambda kv: -max(r.last_seen_game_days for r in kv[1]))):
        residents.sort(key=lambda r: -r.last_seen_game_days)
        rows = ""
        for r in residents:
            number += 1
            words = " ".join((r.assigned_name, r.last_seen_job or "", settlement)).lower()
            rows += (f"<tr data-find=\"{_html.escape(words, quote=True)}\">"
                     f"<td class='name'><a href='/roster/settler/{_html.escape(r.ref_id)}'>{_html.escape(r.assigned_name)}</a></td>"
                     f"<td class='job'>{_html.escape(r.last_seen_job or '—')}</td>"
                     f"{_voice_cell(r, voice_pool, pending, sources, number)}"
                     f"<td class='dim day'>{_day(r.last_seen_game_days)}</td>"
                     "</tr>")
        sections.append(
            f"<details class='card place'{' open' if place < OPEN_SETTLEMENTS else ''}>"
            f"<summary><h2>{_html.escape(settlement)}</h2>"
            f"<span class='count'>{len(residents)}</span></summary>"
            "<table><thead><tr><th scope='col'>Name</th><th scope='col'>Job</th><th scope='col'>Voice</th>"
            "<th scope='col'>Last seen</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></details>")

    find = ""
    if sections:
        find = ("<div class='find'><label for='find'>Find a settler</label>"
                "<input type='search' id='find' placeholder='A name, a job or a settlement' autocomplete='off' "
                "aria-describedby='found'><span class='hint' id='found' role='status' aria-live='polite'>"
                f"{len(sighted)} settler{'s' if len(sighted) != 1 else ''} in {len(sections)} "
                f"settlement{'s' if len(sections) != 1 else ''}.</span></div>")
    else:
        sections.append("<section><h2>Nobody sighted yet</h2>"
                        "<p>Talk to settlers at a settlement and they will "
                        "start appearing here.</p></section>")

    footer = (f"<p class='sub'>{unsighted} more named settler"
              f"{'s' if unsighted != 1 else ''} not yet sighted at any "
              "settlement.</p>" if unsighted else "")
    lists = "".join(choices_html(source, [("", [(v, v) for v in voices])]) for source, voices in sources.items())
    how = ("Press a name to read or rewrite who they are." +
           (" To change a voice, pick another in their row and press Save." if voice_pool else ""))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Settler Roster - Mantella</title>
<style>
{SHARED_CSS}
  .find {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.3em 0.7em; margin: 0 0 0.8em; }}
  .find input {{ flex: 0 1 20em; min-width: 0; }}
  .find .hint {{ margin: 0; }}
  /* the same columns in every settlement's table, whatever the names in it */
  table {{ table-layout: fixed; font-size: 1em; }}
  th:nth-child(1) {{ width: 24%; }}
  th:nth-child(2) {{ width: 24%; }}
  th:nth-child(4) {{ width: 6.5em; }}
  .name a {{ color: inherit; display: inline-block; padding: 0.3em 0; }}
  .day {{ white-space: nowrap; }}
  .voice form {{ display: flex; align-items: center; gap: 0.4em; flex-wrap: wrap; margin: 0; }}
  .voice .mt-picker {{ flex: 1 1 9em; }}
  .pending {{ color: var(--mt-warn); font-size: 0.85em; flex-basis: 100%; }}
  .pending:empty {{ display: none; }}
  tr[hidden], details[hidden] {{ display: none; }}
  /* a narrow window: a settler is a block, not a row squeezed into four columns */
  @media (max-width: 1000px) {{
    thead {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
    table, tbody, tr, td {{ display: block; width: auto; }}
    tr {{ padding: 0.4em 0; border-top: 1px solid var(--mt-rule); }}
    td {{ border: 0; padding: 0; }}
    td.job, td.day {{ display: inline-block; margin-right: 1em; color: var(--mt-dim); }}
    td.voice {{ padding: 0.2em 0; }}
  }}
</style>
</head>
<body>
<main>
  <h1>Settler Roster</h1>
  <p class="sub">Every settler you have talked to, by the settlement they were last seen at. {how}</p>
  {find}
  {"".join(sections)}
  {footer}
</main>
{lists}
<script>
  // Save in the background and say so in the row; a plain submit
  // (redirect back here) is the fallback if this script fails to run.
  document.querySelectorAll('form.voice-form').forEach(function (form) {{
    form.addEventListener('submit', function (ev) {{
      ev.preventDefault();
      var note = form.querySelector('.pending');
      var button = form.querySelector('button[type=submit]');
      if (button.getAttribute('aria-disabled')) {{ return; }}
      button.setAttribute('aria-disabled', 'true');
      fetch(form.action, {{
        method: 'POST',
        body: new FormData(form),
        headers: {{'Accept': 'application/json'}}
      }}).then(function (r) {{ return r.ok ? r.json() : Promise.reject(r.status); }})
        .then(function () {{ note.textContent = '{PENDING}'; }})
        .catch(function (e) {{ note.textContent = 'Not saved (' + e + '). Is Mantella still running?'; }})
        .finally(function () {{ button.removeAttribute('aria-disabled'); }});
    }});
  }});
  // The box at the top: only the settlers that have every word typed, and their settlements opened.
  (function () {{
    var find = document.getElementById('find'), found = document.getElementById('found');
    if (!find) {{ return; }}
    var places = Array.prototype.slice.call(document.querySelectorAll('details.place'));
    var opened = places.map(function (place) {{ return place.open; }});
    var all = found.textContent;
    find.addEventListener('input', function () {{
      var words = find.value.toLowerCase().split(/\\s+/).filter(Boolean), total = 0;
      places.forEach(function (place, i) {{
        var count = 0;
        place.querySelectorAll('tr[data-find]').forEach(function (row) {{
          var text = row.getAttribute('data-find');
          var match = words.every(function (word) {{ return text.indexOf(word) !== -1; }});
          row.hidden = !match;
          if (match) {{ count += 1; }}
        }});
        place.hidden = !count;
        place.open = words.length ? count > 0 : opened[i];
        total += count;
      }});
      found.textContent = !words.length ? all : total ? total + (total === 1 ? ' settler found.' : ' settlers found.')
        : 'Nobody matches.';
    }});
  }})();
</script>
</body>
</html>"""


def build_settler_html(entry, texts: dict, saved: bool = False) -> str:
    """One settler: identity from the registry; the bio and the generated profile from
    the database (src/settler_texts.py), both editable. Saved text is used from their next
    conversation. The bio box holds the bio as it is now; "Put the original back" puts the template back."""
    e = entry
    esc = _html.escape
    template_bio = e.bio or ""
    edited = bool((texts.get("bio") or "").strip())
    bio = texts.get("bio") or template_bio
    profile = texts.get("profile") or ""
    note = ("<div class='banner saved' role='status'>Saved - used from their next conversation.</div>"
            if saved else "")
    gender = "woman" if getattr(e, "gender", 0) == 1 else "man"
    ref = getattr(e, "console_ref_id", "")
    console = (f"<p class='hint'>For the game's console: ref ID <code class='ref'>{esc(ref)}</code> "
               f"&middot; <code>prid {esc(ref)}</code></p>" if ref else
               "<p class='hint'>For the game's console: their ref ID is shown after their next conversation.</p>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(e.assigned_name)} - Settler Roster - Mantella</title>
<style>
{SHARED_CSS}
  .back {{ display: inline-flex; align-items: center; min-height: 44px; }}
  .facts {{ margin: 0 0 0.3em; }}
  textarea {{ min-height: 7em; }}
  code {{ color: var(--mt-bright); user-select: all; }}
  .badge {{ font-family: var(--mt-mono); font-size: 0.7em; font-weight: 400; color: var(--mt-dim);
           background: var(--mt-chip); border: 1px solid var(--mt-rule);
           border-radius: var(--mt-ctl-radius); padding: 0.1em 0.6em; margin-left: 0.6em; vertical-align: middle; }}
  section button {{ margin-top: 0.5em; }}
</style>
</head>
<body>
<main>
  <a class="back" href="/roster">&larr; Settler Roster</a>
  <h1>{esc(e.assigned_name)}</h1>
  <p class="facts">{esc(gender)}, {esc((e.race or '').lower() or 'human')} &middot;
    {esc(e.last_seen_job or 'no job seen')} at {esc(e.last_seen_settlement or 'nowhere yet')} &middot;
    voice {esc(e.voice_model or '-')} &middot; {_day(e.last_seen_game_days)}</p>
  {console}
  {note}
  <form method="post">
    <section>
      <h2><label for="bio">Background</label>{" <span class='badge'>edited</span>" if edited else ""}</h2>
      <p class="hint" id="bio-hint">Who they are, as they are told. Change what you like.</p>
      <textarea id="bio" name="bio" aria-describedby="bio-hint">{esc(bio)}</textarea>
      {"<button type='submit' name='reset_bio' value='1' class='secondary' data-again='Press again to put it back' aria-live='polite'>Put the original back</button>" if edited else ""}
    </section>
    <section>
      <h2><label for="profile">Profile</label></h2>
      <p class="hint" id="profile-hint">Who they are beyond the job - wants, worries, quirks, what they think of the
        neighbours. Written once by the model the first time they talk; yours to change.</p>
      <textarea id="profile" name="profile" style="min-height:10em" aria-describedby="profile-hint"
        placeholder="(not written yet - it is made the first time they are in a conversation)">{esc(profile)}</textarea>
    </section>
    <button type="submit" class="primary">Save background and profile</button>
  </form>
</main>
</body>
</html>"""
