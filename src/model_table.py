"""Which model answers which kind of call, on which server, with which settings - one file,
data/model_table.json, checked against schemas/model_table.schema.json.

Modelled on SkyrimNet's per-task "variants". It is the only place models, their servers and their
request settings are set; the server does not start without it, or with one that fails the check.

    {
      "dialogue": {"api": "OpenRouter", "model": "...", "fallback_context_size": 32768, "params": {"max_tokens": 250}},
      "follower": {...}, "group": {...}, "combat": {...}, "pilot": {...},
      "summary": {...}, "recall": {...}, "memory": {...}, "vision": {...}, "function": {...},
      "npc": {"<NPC A>": {"model": "..."}, "<NPC B>": {"temperature": 1.0}}
    }

An "npc" value is settings: model, temperature, top_p, max_tokens.
Temperature: one-on-one an NPC gets their
own; in a group, one call writes everyone's lines, so it is the average of everyone present -
an NPC with no temperature of their own counts at the reply's normal one (the entry's, else
DEFAULT_TEMPERATURE). An NPC at 1.0 alone gets 1.0; with one at 0.1 joining, 0.55.

A spoken reply takes the first entry that applies:
  an add-on pack's task (its activity running) > npc (anyone in the room named there) >
  combat (anyone in the conversation fighting) > pilot (the vertibird pilot
  in it) > group (more than one NPC) > follower (one-on-one with a
  companion) > dialogue (everything else).
A field a spoken entry leaves out comes from "dialogue"; so does the model of summary and recall.
memory runs only with a model of its own. The file is read again whenever it changes on disk, so a
model can be swapped mid-session without restarting the server; a save that fails the check keeps
the table as it was.
"""
from __future__ import annotations

import json
import os
import pathlib
import threading

import src.utils as utils

logger = utils.get_logger()

PATH = pathlib.Path("data/model_table.json")
SPOKEN = ("combat", "pilot", "group", "follower", "dialogue")


def _addon_tasks() -> dict[str, str]:
    """Spoken tasks an add-on pack brings (name -> what it is for)."""
    from src import addons
    return addons.model_tasks()
PARAMS = ("max_tokens", "temperature", "top_p")
PILOT_GAME_NAME = "My Pilot"          # FPV names every pilot this in game
DEFAULT_TEMPERATURE = 1.0             # OpenRouter's default when a request sets none (config.ini sets none)

SCHEMA_PATH = pathlib.Path(__file__).resolve().parents[1] / "schemas" / "model_table.schema.json"
SCHEMA_REF = "../schemas/model_table.schema.json"      # from data/, for an editor's checks while typing
TEMPLATE_PATH = SCHEMA_PATH.with_name("model_table.template.json")


_folder: str | None = None            # the Mantella folder whose settings.db holds the table; None = the file
DOCUMENT = "model_table"
RETIRED_SUFFIX = ".imported"          # data/model_table.json.imported: the file the table was read in from, kept

_lock = threading.Lock()
_cache: dict = {}
_stamp: tuple | None = None
_schema: dict | None = None


def use_folder(save_folder) -> None:
    """From here on the table is the one stored in this Mantella folder (settings.db), edited on the Models
    page. Without this call - a test, a tool given a file - it is the file at PATH."""
    global _folder, _cache, _stamp
    with _lock:
        _folder = str(save_folder) if save_folder else None
        _cache, _stamp = {}, None


def _in_folder(path) -> bool:
    return path is None and _folder is not None


def where(path=None) -> str:
    """What the table is called in a message: its file, or the page it is edited on."""
    return "the model table (Models page)" if _in_folder(path) else str(pathlib.Path(path) if path else PATH)


def _read(path=None) -> tuple[str | None, tuple | None]:
    """(the table's text, a stamp that changes when it does); (None, None) when there is none."""
    if _in_folder(path):
        from src.config import settings_store
        found = settings_store.read_document(_folder, DOCUMENT)
        return (found[0], ("stored", _folder, found[1])) if found else (None, None)
    p = pathlib.Path(path) if path else PATH
    try:
        st = os.stat(p)
        return p.read_text(encoding="utf-8"), ("file", str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return None, None


def _write(text: str, path=None) -> None:
    if _in_folder(path):
        from src.config import settings_store
        settings_store.write_document(_folder, DOCUMENT, text)
        return
    p = pathlib.Path(path) if path else PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    fresh = p.with_name(p.name + ".saving")
    fresh.write_text(text, encoding="utf-8")
    os.replace(fresh, p)                # in one step: a reader never sees half of it


def ensure_exists(path=None) -> bool:
    """A new install has no table: it starts from the template. An install from before the Models page has its
    table in a file, which is read in once and set aside. True when a table was made or read in; an existing
    one is never touched."""
    if _read(path)[0] is not None:
        return False
    if _in_folder(path) and PATH.is_file():
        _write(PATH.read_text(encoding="utf-8"), path)
        retired = PATH.with_name(PATH.name + RETIRED_SUFFIX)
        try:
            os.replace(PATH, retired)
            logger.log(24, f"Model table read in from {PATH} and stored. The file is kept as {retired.name}; "
                           "models are changed on the Models page from now on.")
        except OSError as e:
            logger.warning(f"{PATH} was read in but could not be set aside ({e}). It is not read again.")
        return True
    _write(TEMPLATE_PATH.read_text(encoding="utf-8"), path)
    logger.log(23, f"Made {where(path)} from {TEMPLATE_PATH.name}")
    return True


def _schema_now() -> dict:
    """The table's schema with the installed add-on packs' tasks among its names."""
    global _schema
    if _schema is None:
        _schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    schema = json.loads(json.dumps(_schema))
    for task, about in _addon_tasks().items():       # an add-on pack's own tasks are known names too
        schema["properties"].setdefault(task, {"$ref": "#/$defs/entry", "description": about})
    return schema


def unused(data) -> list[str]:
    """Entries of the table nothing asks for now: an add-on pack's own task, left when the pack was taken out.
    Kept (the pack may come back) and not used. A name close to a known one is a typo, not one of these."""
    import difflib
    if not isinstance(data, dict):
        return []
    known = set(_schema_now()["properties"]) - {"$schema"}
    return sorted(k for k, v in data.items()
                  if k not in known and not str(k).startswith(("_", "$")) and isinstance(v, dict)
                  and not difflib.get_close_matches(str(k), known, n=1, cutoff=0.8))


def problems(data) -> list[str]:
    """What is wrong with a table against schemas/model_table.schema.json, one line each; [] = valid."""
    try:
        import jsonschema
    except ImportError:
        logger.warning("Model table: jsonschema is not installed - the table is not checked")
        return []
    schema = _schema_now()
    for task in unused(data):                         # still checked as an entry
        schema["properties"][task] = {"$ref": "#/$defs/entry"}
    validator = jsonschema.Draft202012Validator(schema)
    out = []
    for e in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        where_ = ".".join(str(p) for p in e.absolute_path) or "(top level)"
        if e.validator == "not" and list(e.absolute_path)[-1:] == ["model"]:
            msg = f"{e.instance!r} is a server address - put it in \"api\" and the model's name in \"model\""
        elif e.validator == "additionalProperties":
            known = set((e.schema.get("properties") or {}).keys()) - {"$schema"}
            extra = sorted(k for k in (e.instance or {}) if k not in known and not str(k).startswith("_")
                           and k != "$schema")
            msg = f"unknown name {', '.join(map(repr, extra))} - expected one of: {', '.join(sorted(known))}"
        else:
            msg = e.message
        out.append(f"{where_}: {msg}")
    return out


def check(path=None) -> list[str]:
    """The table's problems: missing, unreadable or against the rules. [] for a valid one."""
    text, _ = _read(path)
    if text is None:
        return [f"{where(path)} is missing - it is where the models are set ({SCHEMA_PATH.name} describes it)"]
    try:
        data = json.loads(text)
    except ValueError as e:
        return [f"not readable JSON: {e}"]
    return problems(data)


def raw(path=None) -> dict:
    """The whole table as it is stored, its notes and format version included; {} when absent or unreadable."""
    text, _ = _read(path)
    try:
        data = json.loads(text) if text is not None else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict, path=None) -> list[str]:
    """Stores a table that passes the check. The problems of one that does not pass, with nothing stored."""
    found = problems(data) if isinstance(data, dict) else ["(top level): not an object"]
    if found:
        return found
    try:
        _write(json.dumps(data, indent=2, ensure_ascii=False) + "\n", path)
    except Exception as e:
        return [f"the table could not be stored: {getattr(e, 'strerror', None) or e}"]
    return []


def _load(path: pathlib.Path | None = None) -> dict:
    """The table, read again when it changed and checked against the schema. {} when absent; one that is
    broken or fails the check keeps the table as it was, with the problems logged."""
    global _cache, _stamp
    text, stamp = _read(path)
    if text is None:
        with _lock:
            _cache, _stamp = {}, None
        return {}
    with _lock:
        if stamp == _stamp:
            return _cache
        previous = _cache if _stamp and _stamp[:2] == stamp[:2] else {}
    try:
        data = json.loads(text)
        found = problems(data) if isinstance(data, dict) else ["(top level): not an object"]
    except ValueError as e:
        data, found = None, [f"not readable JSON: {e}"]
    if found:
        kept = "keeping the table as it was" if previous else "no models are set"
        logger.error(f"Model table {where(path)} is not valid - {kept} until it is fixed:")
        for line in found:
            logger.error(f"  {line}")
        table = previous
    else:
        left = unused(data)
        table = {k: v for k, v in data.items() if not str(k).startswith(("_", "$")) and k not in left}
        named = [f"{k}={v.get('model')}" for k, v in table.items() if isinstance(v, dict) and v.get('model')]
        logger.log(23, f"Model table: {', '.join(named)}")
        if left:
            logger.log(23, f"Model table: {', '.join(left)} not used - no add-on pack installed now asks for it "
                           "(kept in the table)")
    with _lock:
        _cache, _stamp = table, stamp
    return table


def entry(task: str, path=None) -> dict:
    """The settings for a task, the "dialogue" entry filling what it leaves out."""
    table = _load(path)
    base = table.get("dialogue") if isinstance(table.get("dialogue"), dict) else {}
    own = table.get(task) if isinstance(table.get(task), dict) else {}
    return {**base, **own} if task in SPOKEN or task in _addon_tasks() else dict(own)


def _npcs(characters) -> list:
    try:
        return [c for c in characters.get_all_characters() if not getattr(c, "is_player_character", False)]
    except Exception:
        return []


def npc_settings(who, table: dict | None = None) -> dict:
    """This NPC's own entry under "npc" as settings ({"model": ...} for a plain model name),
    {} when they have none. Looked up by game name, then by the name the prompt uses."""
    table = _load() if table is None else table
    npc = table.get("npc") if isinstance(table.get("npc"), dict) else {}
    for name in (getattr(who, "name", None), getattr(who, "prompt_name", None)):
        value = npc.get(name) if name else None
        if isinstance(value, str) and value.strip():
            return {"model": value.strip()}
        if isinstance(value, dict):
            out = {k: value[k] for k in ("model",) + PARAMS if k in value}
            if not (isinstance(out.get("model"), str) and out["model"].strip()):
                out.pop("model", None)
            return out
    return {}


def spoken_task(active_character, characters, task_now: str | None = None) -> tuple[str, str | None]:
    """(task name, a per-NPC model or None) for a spoken reply. task_now: an add-on pack's task while its
    activity runs - it comes first: with an NPC named under "npc", the pack's whole activity ran on their model."""
    table = _load()
    people = _npcs(characters)
    if task_now and isinstance(table.get(task_now), dict):
        return task_now, None
    for who in [active_character] + people:
        model = npc_settings(who, table).get("model")
        if model:                                   # an entry with only a temperature picks no model
            return "npc", model
    if any(getattr(c, "is_in_combat", False) for c in people):
        return "combat", None
    # only when the PILOT is answering: with the pilot merely present, every
    # companion's line ran on the pilot's model too, and companions narrated flights they were not on
    if getattr(active_character, "game_name", "") == PILOT_GAME_NAME:
        return "pilot", None
    if len(people) > 1:
        return "group", None
    if people and _is_companion(people[0]):
        return "follower", None
    return "dialogue", None


def _is_companion(c) -> bool:
    if getattr(c, "is_teammate", False):
        return True
    try:
        from src.http.communication_constants import communication_constants as cc
        return str(c.get_custom_character_value(cc.KEY_ACTOR_FACTION) or "") == "companion"
    except Exception:
        return False


def for_reply(active_character, characters, task_now: str | None = None) -> tuple[str, str | None, dict]:
    """(task, model or None = the client's own, request params) for a spoken reply."""
    task, npc_model = spoken_task(active_character, characters, task_now)
    e = entry("dialogue" if task == "npc" else task)
    params = {k: e[k] for k in PARAMS if k in e}
    table = _load()
    people = _npcs(characters)
    own = [npc_settings(p, table) for p in people]
    # top_p / max_tokens of the NPC whose entry picked the model (or of the speaker)
    lead = next((s for s in [npc_settings(active_character, table)] + own if s.get("model") == npc_model and npc_model),
                npc_settings(active_character, table))
    params.update({k: lead[k] for k in ("top_p", "max_tokens") if k in lead})
    temps = [s["temperature"] for s in own if isinstance(s.get("temperature"), (int, float))]
    if temps:
        normal = e["temperature"] if isinstance(e.get("temperature"), (int, float)) else DEFAULT_TEMPERATURE
        each = [s["temperature"] if isinstance(s.get("temperature"), (int, float)) else normal for s in own]
        params["temperature"] = round(sum(each) / len(each), 2)
    return task, npc_model or e.get("model") or None, params


def loaded() -> bool:
    """A table file is there and could be read (non-empty)."""
    return bool(_load())


def model_for(task: str, default: str | None = None, path=None) -> str | None:
    """The table's model for a task, else its "dialogue" model; `default` only when the table names
    neither (no file, or a broken one)."""
    own = entry(task, path).get("model")
    if isinstance(own, str) and own.strip():
        return own.strip()
    main = entry("dialogue", path).get("model")
    if isinstance(main, str) and main.strip():
        return main.strip()
    return default or None


def for_task(task: str, fallback_model: str | None = None, client=None) -> tuple[str | None, dict]:
    """(model, params) for a non-spoken call: "summary", "recall". A task the table leaves out runs
    on the table's "dialogue" model. client: the client the call goes through - a dedicated summary
    endpoint (summary_llm_api) was built with the table's summary model and keeps it."""
    if getattr(client, "dedicated_summary_endpoint", False):
        return None, {}
    e = entry(task)
    params = {k: e[k] for k in PARAMS if k in e}
    if task in OPT_IN:
        own = e.get("model")
        return (own.strip() if isinstance(own, str) and own.strip() else None), params
    return model_for(task, fallback_model), params


# tasks that run only when the table names a model for them: no entry = switched off
OPT_IN = ("memory",)


def api_for(task: str, path=None) -> tuple[str | None, str | None]:
    """(server, key file) a task's calls go to: the entry's "api" (a service name such as
    OpenRouter, or a URL) and "key_file". A spoken task takes "dialogue"'s when it names none;
    (None, None) = the main client's own."""
    e = entry(task, path)
    api, key = e.get("api"), e.get("key_file")
    api = api.strip() if isinstance(api, str) and api.strip() else None
    key = key.strip() if isinstance(key, str) and key.strip() else None
    return api, key


# What a client gets for the optional fields the table leaves out.
DEFAULT_API = "OpenRouter"
DEFAULT_CONTEXT = 4096                # fallback_context_size when an entry has none
DEFAULT_PARAMS = {"dialogue": {"max_tokens": 250, "stop": ["#"]},
                  "vision": {"max_tokens": 100, "stop": ["#"]},
                  "function": {"max_tokens": 500, "stop": ["#"]}}


def uses_service(name: str, path=None) -> bool:
    """Whether any entry's calls go to this service (by name, e.g. "openrouter", or within its URL).
    An entry without an api of its own uses dialogue's, and dialogue's default is OpenRouter."""
    table = _load(path)
    main_api = entry("dialogue", path).get("api") or DEFAULT_API
    apis = [main_api] + [v.get("api") for v in table.values() if isinstance(v, dict) and v.get("api")]
    return any(name.lower() in str(a).lower().replace(" ", "") for a in apis)


def _same_server(a: str | None, b: str | None) -> bool:
    norm = lambda s: (s or "").strip().lower().replace(" ", "").rstrip("/")
    return norm(a) == norm(b)


def apply_to_config(config, path=None) -> None:
    """Set the settings the clients are built from - main service, model, token limit and request
    settings; summary server; vision; tool calls - from the table, the defaults filling the optional
    fields it leaves out. Every one of them is set, so nothing reads them from anywhere else."""
    import copy
    table = _load(path)
    main = entry("dialogue", path)
    config.llm_api = main.get("api") or DEFAULT_API
    # no stand-in model: a table without one does not pass the start-up check
    config.llm = main.get("model")
    config.custom_token_count = main.get("fallback_context_size") or DEFAULT_CONTEXT
    config.llm_params = copy.deepcopy(main["params"]) if isinstance(main.get("params"), dict) \
        else copy.deepcopy(DEFAULT_PARAMS["dialogue"])
    summary = table.get("summary") if isinstance(table.get("summary"), dict) else {}
    s_api = summary.get("api") if isinstance(summary.get("api"), str) else ""
    # a summary server that is the main service is no separate server
    config.summary_llm_api = "" if not s_api.strip() or _same_server(s_api, config.llm_api) else s_api.strip()
    config.summary_llm_key_file = summary.get("key_file") or ""
    config.summary_model = model_for("summary", path=path)
    config.summary_recall_model = model_for("recall", path=path) or ""
    # (entry, its own-model flag, api, model, token limit, request settings) attributes
    for task, flag, api_attr, model_attr, context_attr, params_attr in (
            ("vision", "custom_vision_model", "vision_llm_api", "vision_llm",
             "vision_custom_token_count", "vision_llm_params"),
            ("function", "custom_function_model", "function_llm_api", "function_llm",
             "function_llm_custom_token_count", "function_llm_params")):
        own = table.get(task) if isinstance(table.get(task), dict) else {}
        setattr(config, flag, bool(own.get("model")))
        setattr(config, api_attr, own.get("api") or config.llm_api)
        setattr(config, model_attr, own.get("model") or config.llm)
        setattr(config, context_attr, own.get("fallback_context_size") or DEFAULT_CONTEXT)
        setattr(config, params_attr, copy.deepcopy(own["params"]) if isinstance(own.get("params"), dict)
                else copy.deepcopy(DEFAULT_PARAMS[task]))


def reset_for_tests():
    global _cache, _stamp, _folder
    with _lock:
        _cache, _stamp, _folder = {}, None, None


def with_params(client, params: dict, without: tuple = ()):
    """client.override_params(**params) when the client has it and there is
    anything to set; otherwise a context that does nothing. without: keys the
    caller sets itself - the diary/arc/rumor writers keep their own max_tokens,
    which the table's "summary" entry (1000) had been cutting down."""
    import contextlib
    params = {k: v for k, v in (params or {}).items() if k not in without}
    if params and callable(getattr(client, "override_params", None)):
        return client.override_params(**params)
    return contextlib.nullcontext()
