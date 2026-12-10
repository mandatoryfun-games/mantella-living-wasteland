"""The Models page: which model answers which kind of call, on which server.

Served at /models. It edits the model table (src/model_table.py) - the one place models, their servers and
their request settings are set - so nobody writes that table by hand. One form, one Save: what is sent is
checked against the table's own rules, and a table that fails is shown again as typed, with what is wrong.
"""
import html as _html
import json

from src.ui.nav import SHARED_CSS

# (name in the table, title on the page, what it is for)
SPOKEN_TASKS = [
    ("follower", "Companion, one-on-one", "Talking with one companion alone."),
    ("group", "Group", "More than one character in the conversation."),
    ("combat", "Combat", "Anyone in the conversation is fighting."),
    ("pilot", "Vertibird pilot", "The pilot's own replies."),
]


def _spoken_tasks() -> list[tuple[str, str, str]]:
    """The core's spoken tasks, then any an add-on pack brings."""
    from src import addons
    return SPOKEN_TASKS + [(task, task.capitalize(), about) for task, about in addons.model_tasks().items()]


OTHER_TASKS = [
    ("summary", "Summaries", "Summaries, diaries and rumours. Blank model = the main model."),
    ("recall", "Recap", "The player asks what was said before. Blank model = the main model."),
    ("memory", "Memory links", "Works out who knows what. Blank model = switched off."),
]
CLIENT_TASKS = [
    ("vision", "Vision", "Describes what the player sees. Blank model = the main model looks."),
    ("function", "Tool calling", "Blank model = the main model calls tools."),
]
NUMBERS = {"max_tokens": int, "fallback_context_size": int, "temperature": float, "top_p": float}
ENTRY_FIELDS = ("model", "api", "key_file", "max_tokens", "temperature", "top_p")
CLIENT_FIELDS = ENTRY_FIELDS + ("fallback_context_size",)
NPC_FIELDS = ("model", "max_tokens", "temperature", "top_p")
LABELS = {"model": "Model", "api": "Server", "key_file": "Key file", "max_tokens": "Longest reply (tokens)",
          "temperature": "Temperature", "top_p": "Top p", "fallback_context_size": "Prompt limit (tokens)"}
HINTS = {"model": "as its server names it", "api": "OpenRouter, or an address like http://host:5001/v1",
         "key_file": "blank = the main key", "max_tokens": "", "temperature": "0 to 2", "top_p": "above 0, up to 1",
         "fallback_context_size": "used when the model's own is not known"}
EMPTY_NPC_ROWS = 2

# the shared look (src/ui/nav.py), then what places this page's own parts
_CSS = SHARED_CSS + """
main { padding-bottom: 6em; }
details.card > summary .set { font-family: var(--mt-mono); font-size: 0.85em; color: var(--mt-bright);
  background: var(--mt-chip); border: 1px solid var(--mt-rule); border-radius: var(--mt-ctl-radius);
  padding: 0.05em 0.5em; overflow-wrap: anywhere; }
details.card > summary .set.blank { color: var(--mt-dim); }
details.card > summary .hint { flex: 0 0 100%; max-width: none; padding-left: 1.1em; }
details.card > summary .bad { font-weight: 700; }
/* every box of a row on one line, whatever the height of the label and hint above it */
.fields { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 15em), 1fr)); gap: 0.6em 0.8em;
  align-items: end; }
.fields label, .wide label { display: block; margin: 0 0 0.15em; }
.fields small, .wide small { display: block; font-weight: 400; }
.fields input, table input { width: 100%; }
input[type=text], textarea { font-family: var(--mt-mono); }
input[aria-invalid=true] { border-color: var(--mt-bad); border-width: 3px; }
textarea { min-height: 6em; }
.wide { margin-top: 0.7em; }
table { min-width: 44em; table-layout: fixed; }
th:nth-child(1) { width: 24%; }
th:nth-child(2) { width: 32%; }
td { padding: 0 0.4em 0.4em 0; border-top: none; }
.save { position: fixed; left: 0; right: 0; bottom: 0; z-index: 30; background: var(--mt-bar);
  border-top: 1px solid var(--mt-line); padding: 10px 16px; display: flex; flex-wrap: wrap; gap: 0.3em 1em;
  align-items: center; justify-content: center; }
.save button { padding-left: 2em; padding-right: 2em; }
.save .hint { margin: 0; }
"""


def _shown(value) -> str:
    return "" if value is None else str(value)


def _box(name: str, field: str, value, label: bool = True, wrong: bool = False, called: str = "") -> str:
    """One box. label: with its name and hint above it; without, called is read out as its name (a box of
    the characters' table, named by its column and row). wrong: what is in it was refused."""
    name_ = _html.escape(name, quote=True)
    marks = " aria-invalid='true' aria-describedby='problems'" if wrong else ""
    if not label:
        marks += f" aria-label='{_html.escape(called, quote=True)}'"
    box = (f"<input type='text' id='{name_}' name='{name_}' value='{_html.escape(_shown(value), quote=True)}' "
           f"autocomplete='off' spellcheck='false'{marks}>")
    if not label:
        return box
    return (f"<div><label for='{name_}'>{LABELS[field]}"
            f"<small>{HINTS[field]}</small></label>{box}</div>")


def _wrong_boxes(problems) -> set:
    """The boxes a problem names: one that begins "<task>.<field>:" is about that box."""
    return {str(p).split(":", 1)[0].strip() for p in problems if ":" in str(p)}


def _entry_card(task: str, title: str, about: str, entry: dict, fields, with_params: bool = False,
                wrong=frozenset(), always_open: bool = False) -> str:
    """One kind of call, shut until it is wanted: its heading says which model it has. Open when it has
    anything set or anything wrong in it."""
    boxes = "".join(_box(f"{task}.{f}", f, entry.get(f), wrong=f"{task}.{f}" in wrong) for f in fields)
    params = ""
    if with_params:
        text = entry.get("params")
        if not isinstance(text, str):
            text = json.dumps(text, indent=2) if text else ""
        marks = " aria-invalid='true' aria-describedby='problems'" if f"{task}.params" in wrong else ""
        params = (f"<div class='wide'><label for='{task}.params'>Sent with every request"
                  "<small>as the provider documents them; blank = the usual ones</small></label>"
                  f"<textarea id='{task}.params' name='{task}.params' spellcheck='false'{marks}>{_html.escape(text)}"
                  "</textarea></div>")
    faulty = any(w.startswith(task + ".") for w in wrong)
    is_set = any(_shown(entry.get(f)) for f in fields) or bool(entry.get("params"))
    model = _shown(entry.get("model"))
    state = (f"<span class='set'>{_html.escape(model)}</span>" if model else
             f"<span class='set blank'>{'own settings, no model' if is_set else 'blank'}</span>")
    if faulty:
        state += "<span class='bad'>&#10008; has a problem</span>"
    return (f"<details class='card' data-task='{task}'{' open' if always_open or is_set or faulty else ''}>"
            f"<summary><h2>{_html.escape(title)}</h2>{state}<span class='hint'>{_html.escape(about)}</span></summary>"
            f"<div class='fields'>{boxes}</div>{params}</details>")


def _npc_card(npcs: list, wrong=frozenset()) -> str:
    """npcs: (name, settings) pairs, in the order shown. Blank rows at the end are for new characters."""
    rows = list(npcs) + [("", {})] * EMPTY_NPC_ROWS
    head = "<th scope='col'>Character</th>" + "".join(f"<th scope='col'>{LABELS[f]}</th>" for f in NPC_FIELDS)
    body = ""
    for i, (name, settings) in enumerate(rows):
        body += (f"<tr><td>{_box(f'npc.{i}.name', 'model', name, label=False, called=f'Character, row {i + 1}')}</td>"
                 + "".join("<td>" + _box(f"npc.{i}.{f}", f, (settings or {}).get(f), label=False,
                                         wrong=f"npc.{i}.{f}" in wrong, called=f"{LABELS[f]}, row {i + 1}") + "</td>"
                           for f in NPC_FIELDS)
                 + "</tr>")
    count = len(npcs)
    state = (f"<span class='set'>{count} character{'s' if count != 1 else ''}</span>" if count
             else "<span class='set blank'>nobody</span>")
    return (f"<details class='card' data-task='npc'{' open' if count else ''}>"
            f"<summary><h2>Characters of their own</h2>{state}"
            "<span class='hint'>A character, by name, with their own model or settings. Clear a name to remove its "
            "row; save to get more empty rows.</span></summary>"
            f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></details>")


def _npc_rows(table: dict) -> list:
    npc = table.get("npc")
    if isinstance(npc, list):                   # a form sent back as typed
        return npc
    return list(npc.items()) if isinstance(npc, dict) else []


def build_models_html(table: dict, problems=(), saved: bool = False) -> str:
    """table: the model table, or what was typed when it did not pass (its "npc" then a list of rows)."""
    def entry(task):
        return table.get(task) if isinstance(table.get(task), dict) else {}
    wrong = _wrong_boxes(problems)
    banner = ""
    if problems:
        banner = ("<div class='banner wrong' id='problems' role='alert'>Not saved. What is wrong:<ul>"
                  + "".join(f"<li>{_html.escape(str(p))}</li>" for p in problems) + "</ul></div>")
    elif saved:
        banner = ("<div class='banner saved' id='saved' role='status'>Saved. Spoken replies, recap and memory use it "
                  "at once; the main model's server and settings, vision and tool calling from the next server "
                  "start.</div>")
    cards = _entry_card("dialogue", "Main model",
                        "Everyone else, and whatever the entries below leave blank.", entry("dialogue"),
                        CLIENT_FIELDS, with_params=True, wrong=wrong, always_open=True)
    cards += "".join(_entry_card(t, title, about, entry(t), ENTRY_FIELDS, wrong=wrong) for t, title, about in _spoken_tasks())
    cards += _npc_card(_npc_rows(table), wrong)
    cards += "".join(_entry_card(t, title, about, entry(t), ENTRY_FIELDS, wrong=wrong) for t, title, about in OTHER_TASKS)
    cards += "".join(_entry_card(t, title, about, entry(t), CLIENT_FIELDS, with_params=True, wrong=wrong)
                     for t, title, about in CLIENT_TASKS)
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>Models - Mantella</title>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'><style>{_CSS}</style></head><body><main>"
            "<h1>Models</h1><p class='lead'>Which model answers which kind of call, and on which server. A spoken reply "
            "takes the first that applies: an add-on's own, a character of their own, combat, pilot, group, companion, then the "
            "main model. A blank box means: as the main model.</p>"
            "<p class='hint'>Press a heading to open it. Nothing is stored until you press Save at the bottom.</p>"
            f"{banner}<form method='post' action='/models'>{cards}"
            "<div class='save'><button type='submit' class='primary'>Save</button>"
            "<span class='hint'>Saves every box on this page.</span></div></form></main></body></html>")


def _number(field: str, text: str, where: str, faults: list):
    try:
        number = NUMBERS[field](text)
    except ValueError:
        faults.append(f"{where}: {text!r} is not a {'whole ' if NUMBERS[field] is int else ''}number")
        return text
    return number


def _entry_from_form(form: dict, task: str, fields, faults: list, with_params: bool) -> dict:
    entry = {}
    for field in fields:
        text = str(form.get(f"{task}.{field}", "")).strip()
        if text:
            entry[field] = _number(field, text, f"{task}.{field}", faults) if field in NUMBERS else text
    if with_params:
        text = str(form.get(f"{task}.params", "")).strip()
        if text:
            try:
                params = json.loads(text)
                if not isinstance(params, dict):
                    raise ValueError("it must be a { ... } object")
                entry["params"] = params
            except ValueError as e:
                faults.append(f"{task}.params: not readable ({e})")
                entry["params"] = text
    return entry


def table_from_form(form: dict, existing: dict | None = None) -> tuple[dict, dict, list]:
    """(the table to save, the same as typed for showing again, faults in what was typed).

    Notes and the format version of the existing table are kept. The shown copy holds the character rows as a
    list, so two rows of one name or a row with settings and no name come back as they were typed."""
    faults: list[str] = []
    table = {k: v for k, v in (existing or {}).items() if str(k).startswith(("_", "$"))}
    # an add-on pack's entry, kept while the pack is out: the page shows only what is asked for now
    from src import model_table
    table.update({k: (existing or {})[k] for k in model_table.unused(existing or {})})
    table["dialogue"] = _entry_from_form(form, "dialogue", CLIENT_FIELDS, faults, True)
    for task, _, _ in _spoken_tasks() + OTHER_TASKS:
        table[task] = _entry_from_form(form, task, ENTRY_FIELDS, faults, False)
    for task, _, _ in CLIENT_TASKS:
        table[task] = _entry_from_form(form, task, CLIENT_FIELDS, faults, True)
    rows, npc = [], {}
    indexes = sorted({int(k.split(".")[1]) for k in form if k.startswith("npc.") and k.split(".")[1].isdigit()})
    for i in indexes:
        name = " ".join(str(form.get(f"npc.{i}.name", "")).split())
        settings = _entry_from_form(form, f"npc.{i}", NPC_FIELDS, faults, False)
        if not name and not settings:
            continue
        rows.append((name, settings))
        if not name:
            faults.append(f"Characters, row {i + 1}: settings with no character name")
        elif name in npc:
            faults.append(f"Characters: {name} is there twice")
        else:
            npc[name] = settings
    table["npc"] = npc
    shown = dict(table)
    shown["npc"] = rows
    return table, shown, faults
