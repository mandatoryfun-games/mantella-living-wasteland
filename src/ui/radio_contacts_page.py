"""The radio contact book page: who the handset can reach.

Served at /contacts. Data is the contact book the game process writes -
radio_contacts.json beside the save - which lists the pilot and every
companion captured from a conversation. The page reads it fresh per
request, like the roster, so it never holds stale state of its own. It is
read through a headset overlay while the player works out who is on file:
how to call comes first, then a row per contact with the one button there
is. A narrow window shows a contact as a block instead of a table row.
"""
import html as _html

from src.ui.nav import SHARED_CSS


def _role(entry: dict) -> str:
    if entry.get("is_pilot"):
        return "pilot"
    if entry.get("is_companion"):
        return "companion"
    return ""


def _voice(entry: dict) -> str:
    """The voice as the TTS resolves it: the in-game voice type first,
    since that is what the reference library is keyed by, else the plain
    model name."""
    return (entry.get("csv_voice") or entry.get("in_game_voice")
            or entry.get("voice_model") or "")


def _rows(entries: list[dict], blocked: frozenset) -> str:
    """A contact: who (with the voice and the game's reference, for whoever looks one up), where they were
    last seen, whether a call reaches them, and whether they may call."""
    rows = ""
    for e in entries:
        name = e.get("name", "")
        facts = [f"voice {_html.escape(_voice(e))}" if _voice(e) else "",
                 f"ref {_html.escape(e.get('ref_id') or '')}" if e.get("ref_id") else ""]
        facts = " &middot; ".join(f for f in facts if f)
        rows += ("<tr>"
                 f"<td><span class='name'>{_html.escape(name)}</span>"
                 + (f"<div class='hint facts'>{facts}</div>" if facts else "") + "</td>"
                 f"<td>{_html.escape(e.get('last_seen') or '—')}</td>"
                 f"<td>{_state(e, name in blocked)}</td>"
                 f"<td>{_block_button(name, name in blocked)}</td>"
                 "</tr>")
    return rows


def _block_button(name: str, is_blocked: bool) -> str:
    """A plain form post: works in the headset overlay without scripts."""
    label = "Unblock" if is_blocked else "Block"
    said = f"Let {name} call you again" if is_blocked else f"Stop {name} calling you"
    return ("<form method='post' action='/contacts/block'>"
            f"<input type='hidden' name='name' value='{_html.escape(name, quote=True)}'>"
            f"<input type='hidden' name='blocked' value='{0 if is_blocked else 1}'>"
            f"<button class='{label.lower()}' type='submit' aria-label='{_html.escape(said, quote=True)}'>{label}</button></form>")


def _state(entry: dict, is_blocked: bool = False) -> str:
    """Reachable, or why not. Marked contacts stay on the page rather than
    vanishing: the player may want to know why a name has gone quiet."""
    why = entry.get("unreachable")
    if not why:
        state = "reachable"
    else:
        state = f"<span class='unreachable'>&#10008; unreachable ({_html.escape(str(why))})</span>"
    if is_blocked:
        state += "<div class='blocked'>blocked: never calls you</div>"
    return state


def _section(title: str, entries: list[dict], blocked: frozenset) -> str:
    return (f"<section><h2>{_html.escape(title)}"
            f"<span class='count'>{len(entries)}</span></h2>"
            "<table><thead><tr><th scope='col'>Name</th>"
            "<th scope='col'>Last seen</th><th scope='col'>When you call</th>"
            "<th scope='col'><span class='unseen'>Their calls to you</span></th></tr></thead>"
            f"<tbody>{_rows(entries, blocked)}</tbody></table></section>")


def build_contacts_html(book: dict, greeting: str = "",
                        max_attempts: int = 0, blocked=()) -> str:
    """Render the contact book as it is on disk: a dict of name -> entry.
    blocked = the names the player blocked (src/incoming_calls.py BLOCKED_FILE)."""
    blocked = frozenset(blocked)
    entries = [e for e in (book or {}).values() if isinstance(e, dict)]
    pilots = [e for e in entries if e.get("is_pilot")]
    others = [e for e in entries if not e.get("is_pilot")]
    # Book order is capture order; the page reads better alphabetically.
    pilots.sort(key=lambda e: (e.get("name") or "").casefold())
    others.sort(key=lambda e: (e.get("name") or "").casefold())

    sections = []
    if pilots:
        sections.append(_section("Pilot", pilots, blocked))
    if others:
        sections.append(_section("Companions", others, blocked))
    if not sections:
        sections.append("<section><h2>Nobody on file yet</h2>"
                        "<p>Talk to the pilot or a companion face to face and "
                        "they will be written down here. The handset can only "
                        "reach people it has met.</p></section>")

    how = []
    if greeting:
        how.append(f"The switchboard answers with <em>{_html.escape(greeting)}</em>")
    how.append("Say a name from this list - the name alone, or "
               "<em>call</em> / <em>get me</em> / <em>put me through to</em> "
               "and the name.")
    how.append("Block stops someone calling you; you can still call them.")
    if max_attempts:
        how.append(f"A mishear gets {max_attempts} tries before the channel "
                   "clears; silence re-asks.")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Radio Contacts - Mantella</title>
<style>
{SHARED_CSS}
  /* a name and a place stay on one line */
  td .name, td:nth-child(2) {{ white-space: nowrap; }}
  .facts {{ margin: 0; }}
  .blocked {{ white-space: nowrap; }}
  /* a narrow window: a contact is a block, not a row squeezed into four columns */
  @media (max-width: 1000px) {{
    thead {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
    table, tbody, tr, td {{ display: block; width: auto; }}
    tr {{ padding: 0.5em 0; border-top: 1px solid var(--mt-rule); }}
    tbody tr:first-child {{ border-top: 0; }}
    td {{ border: 0; padding: 0.1em 0; }}
    td:nth-child(2)::before {{ content: "Last seen: "; color: var(--mt-dim); }}
    td:nth-child(3)::before {{ content: "When you call: "; color: var(--mt-dim); }}
    td:last-child {{ text-align: left; width: auto; padding-top: 0.3em; }}
  }}
  ul.how {{ margin: 0 0 1em; padding-left: 1.1em; }}
  ul.how em {{ color: var(--mt-bright); font-style: normal; font-weight: 600; }}
  .blocked {{ color: var(--mt-warn); }}
  .unreachable {{ color: var(--mt-bad); }}
  td form {{ margin: 0; }}
  td:last-child {{ text-align: right; width: 1%; }}
</style>
</head>
<body>
<main>
  <h1>Radio Contacts</h1>
  <p class="sub">Everyone the Radio Handset can reach in this playthrough.</p>
  <ul class="how">{"".join(f"<li>{line}</li>" for line in how)}</ul>
  {"".join(sections)}
</main>
</body>
</html>"""
