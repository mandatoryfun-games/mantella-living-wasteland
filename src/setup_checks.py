"""What a new install needs before the game is answered, checked one item at a time.

The Setup page (src/ui/setup_page.py) shows these and sets the few values a new player must supply, so nothing
is typed into a file by hand. Every check is read fresh: the page is the place to see what is still missing.
"""
import os
from dataclasses import dataclass
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

OK, TODO, WARN = "ok", "todo", "warn"
KEY_FILE = "GPT_SECRET_KEY.txt"
GAME_FOLDER, MOD_FOLDER, VOICE_ADDRESS = "fallout4vr_folder", "fallout4vr_mod_folder", "omnivoice_url"
MANIFEST = Path("data/tts_reference_manifest.txt")


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    state: str          # OK, TODO (the game is not answered properly until done) or WARN (works, with a gap)
    detail: str
    fix: str = ""
    updating: bool = False  # something runs in the background: the page follows this line by itself
    fixed: bool = False     # set by the install itself (a list's own folder): no box to change it


def value_of(config, identifier: str) -> str:
    try:
        return str(config.definitions.get_config_value_definition(identifier).value or "")
    except Exception:
        return ""


LIST_NOTE = "This list's own. The saved setting is only for a Mantella started outside this list."


def folder_in_use(config, identifier: str) -> tuple[str, bool]:
    """The folder the server works with and whether it is the list's own: a server in a list's mods\\MantellaServer
    uses the list's Mantella mod and Stock Game (src/voice_folders.py), else the setting."""
    from src import voice_folders
    found = {MOD_FOLDER: voice_folders.list_mantella_mod,
             GAME_FOLDER: voice_folders.list_game_folder}.get(identifier, lambda: None)()
    if found:
        return found, True
    return value_of(config, identifier), False


def start_voices(config):
    """Builds the voices from the game the server works with (src/game_voices.py): a Build, or why not."""
    from src import game_voices
    return game_voices.start(folder_in_use(config, GAME_FOLDER)[0], folder_in_use(config, MOD_FOLDER)[0])


def folder_fault(identifier: str, folder: str) -> str:
    """Why this folder cannot be the one asked for; "" when it can."""
    folder = (folder or "").strip().strip('"')
    if not folder:
        return "No folder given."
    if not os.path.isdir(folder):
        return f"There is no folder {folder}."
    if "Program Files" in folder:
        return "This is under Program Files, where Windows stops the voice files being written. Move the game or the mod manager out of it."
    if identifier == GAME_FOLDER and not os.path.isfile(os.path.join(folder, "Fallout4VR.exe")):
        return f"Fallout4VR.exe is not in {folder}."
    if identifier == MOD_FOLDER and not os.path.exists(os.path.join(folder, "Sound", "Voice", "Mantella.esp")):
        return f"{folder} has no Sound\\Voice\\Mantella.esp folder: it is not the Mantella mod's folder."
    return ""


def set_folder(config, identifier: str, folder: str) -> str:
    """Stores the folder when it passes; the fault otherwise."""
    folder = (folder or "").strip().strip('"').rstrip("\\/")
    fault = folder_fault(identifier, folder)
    if fault:
        return fault
    definition = config.definitions.get_config_value_definition(identifier)
    if str(definition.value) != folder:
        definition.value = folder
    return ""


def fill_in_folders(config, server_folder=None) -> list[str]:
    """A modlist puts the server in <list>\\mods\\MantellaServer, beside the Mantella mod (mods\\MantellaMod) and
    under the list's own copy of the game (<list>\\Stock Game). A folder that is not set, or not there any more, is
    filled in from that; a folder the player chose that works is kept. Returns the settings filled in."""
    server = Path(server_folder or utils.resolve_path())
    guesses = {GAME_FOLDER: server.parent.parent / "Stock Game", MOD_FOLDER: server.parent / "MantellaMod"}
    filled = []
    for identifier, guess in guesses.items():
        if not folder_fault(identifier, value_of(config, identifier)) or folder_fault(identifier, str(guess)):
            continue
        if set_folder(config, identifier, str(guess)) == "":
            filled.append(identifier)
    return filled


def set_voice_address(config, address: str) -> str:
    address = (address or "").strip().rstrip("/")
    if not address.lower().startswith(("http://", "https://")) or len(address) < 10:
        return "The address starts with http:// - for example http://127.0.0.1:7860"
    address = utils.this_pc_by_number(address)
    definition = config.definitions.get_config_value_definition(VOICE_ADDRESS)
    if str(definition.value).rstrip("/") != address:
        definition.value = address
    # the pages read the running copy: without this it changed only with the game's next request (which
    # rebuilds the game's voice from the stored value: that flag is left alone)
    config.omnivoice_url = address
    return ""


KEY_PLACE = "Documents\\My Games\\Mantella"


def key_folders(folder=None, settings_folder=None) -> list[Path]:
    """Where a key file is looked for, first place first. The settings folder (Documents\\My Games\\Mantella)
    is where the Setup page saves it: the server itself runs from the modlist's own mod folder, where an update
    of the list can remove a file and a compile can take it along. After it, where older installs kept it:
    three folders above the server, and the folder the server runs in."""
    if folder is not None:
        return [Path(folder)]
    settings = Path(settings_folder) if settings_folder else Path(utils.get_my_games_directory())
    return [settings, Path(utils.resolve_path()).parent.parent.parent, Path(".")]


def read_key(name: str = KEY_FILE, settings_folder=None) -> str | None:
    """The first line of the first such key file that has one; None when there is none."""
    for place in key_folders(settings_folder=settings_folder):
        try:
            with open(place / name, "r", encoding="utf-8-sig") as f:
                key = f.readline().strip()
        except (OSError, UnicodeDecodeError):
            continue
        if key:
            return key
    return None


def key_present(folder=None, settings_folder=None) -> bool:
    """A key file that is not empty. Its size alone: the key is never read here."""
    for place in key_folders(folder, settings_folder):
        try:
            if (place / KEY_FILE).stat().st_size > 0:
                return True
        except OSError:
            continue
    return False


def save_key(key: str, folder=None) -> str:
    """Writes the key file into the settings folder (or `folder`). The fault, or "" when written."""
    key = "".join((key or "").split())
    if len(key) < 8:
        return "That is too short to be a key."
    target = (Path(folder) if folder is not None else Path(utils.get_my_games_directory())) / KEY_FILE
    try:
        target.write_text(key + "\n", encoding="utf-8")
    except OSError as e:
        return f"The key file could not be written: {e.strerror or e}"
    return ""


def _unbuilt(game: str, mod: str, built: set, last: dict) -> list[str]:
    """The voices the button would build that no build has made or found missing: a mod installed since the last
    build brings them (src/game_voices.py, plan)."""
    from src import game_voices
    if folder_fault(GAME_FOLDER, game):
        return []
    try:
        planned = [job.voice for job in game_voices.plan(Path(game) / "Data", mod or None)]
    except Exception as e:
        utils.get_logger().debug(f"Setup: the voices to build could not be listed: {e}")
        return []
    tried = built | set(last.get("skipped") or [])
    return [voice for voice in dict.fromkeys(planned) if voice not in tried]


def _voices(manifest: Path, game: str = "", mod: str = "") -> Check:
    """The voices the server knows: a list kept beside it, and those built from the player's own game. With none,
    every character speaks in a random voice, so it is to do: the button builds them (src/game_voices.py). Voices
    a mod brought after the last build are a gap: those characters speak in stand-in voices until it is pressed."""
    from src import game_voices
    try:
        listed = {line.strip() for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()}
    except OSError:
        listed = set()
    built = game_voices.built()
    known = listed | set(built)
    title = "Voices"
    status = game_voices.status() or {}
    if status.get("state") in ("queued", "building"):
        return Check("voices", title, WARN, f"Building the voices from your game: {status.get('done', 0)} of "
                     f"{status.get('total', 0)} done{', now ' + status['current'] if status.get('current') else ''}. "
                     "This line follows it by itself.", updating=True)
    if not known:
        return Check("voices", title, TODO, "No voices yet: every character would speak in a random voice.",
                     "Build them from your game below, once the Fallout 4 VR folder is set. It takes about twenty minutes.")
    detail = f"{len(known)} voices known."
    missing = _unbuilt(game, mod, set(built), status) if built else []
    if missing:
        shown = ", ".join(missing[:5]) + (", ..." if len(missing) > 5 else "")
        return Check("voices", title, WARN,
                     f"{detail} {len(missing)} voice{'s' if len(missing) != 1 else ''} not built yet, from your game "
                     f"or the mods added since the last build ({shown}): those characters speak in stand-in voices.",
                     "Press the button below to build them.")
    if built:
        detail += f" {len(built)} voice{'s' if len(built) != 1 else ''} built from your game"
        if status.get("finished"):
            import datetime
            detail += f" on {datetime.date.fromtimestamp(status['finished']).isoformat()}"
        if status.get("skipped"):
            detail += f"; {len(status['skipped'])} not in your game"
        detail += "."
    return Check("voices", title, OK, detail)


def _voice_server(address: str, get) -> Check:
    title = "Voice server"
    if not address:
        return Check("voice", title, TODO, "No address is set.", "Enter the voice server's address below.")
    try:
        get(f"{address}/gradio_api/info", timeout=3)
    except Exception:
        return Check("voice", title, TODO, f"Nothing answers at {address}.",
                     "Start the voice server, or correct its address below.")
    return Check("voice", title, OK, f"Answering at {address}.")


def count_microphones(devices, default_api) -> int:
    """Windows lists every microphone once per sound interface (four of them): the ones under the default
    interface are the real count."""
    names = {d.get("name") for d in devices
             if d.get("max_input_channels", 0) > 0 and d.get("hostapi") == default_api}
    return len(names)


def _microphones() -> int:
    import sounddevice
    try:
        default_api = sounddevice.query_devices(kind="input").get("hostapi")
    except Exception:
        return 0            # no default recording device
    return count_microphones(sounddevice.query_devices(), default_api)


def run(config, start_problems=(), network: bool = True, get=None, scripts=None, microphones=None,
        key_folder=None, manifest: Path | None = None, table_check=None, memory_model=None) -> list[Check]:
    """Every check, in the order a new install is set up. network=False leaves out the ones that wait on
    another program (for the start of the server, which must not wait)."""
    checks: list[Check] = []

    game, listed = folder_in_use(config, GAME_FOLDER)
    fault = folder_fault(GAME_FOLDER, game)
    checks.append(Check("game", "Fallout 4 VR folder", TODO if fault else OK,
                        fault or (f"{game}. {LIST_NOTE}" if listed else game),
                        "Enter the folder that holds Fallout4VR.exe below." if fault else "", fixed=listed))

    mod, listed = folder_in_use(config, MOD_FOLDER)
    fault = folder_fault(MOD_FOLDER, mod)
    checks.append(Check("mod", "Mantella mod folder", TODO if fault else OK,
                        fault or (f"{mod}. {LIST_NOTE}" if listed else mod),
                        "Enter the Mantella mod's folder inside the mod manager below." if fault else "", fixed=listed))

    if key_present(key_folder, getattr(config, "save_folder", None)):
        checks.append(Check("key", "Language model key", OK, "A key is saved."))
    else:
        checks.append(Check("key", "Language model key", TODO, "No key is saved.",
                            f"Paste your key below. It is kept in your {KEY_PLACE} folder and never shown again."))

    if table_check is None:
        from src import model_table
        table_check = model_table.check
    try:
        table_faults = list(table_check())
    except Exception as e:
        table_faults = [str(e)]
    checks.append(Check("models", "Model table", TODO if table_faults else OK,
                        "; ".join(table_faults[:3]) if table_faults else "Checked.",
                        "Open the Models page, correct the entry and save." if table_faults else ""))

    # Linked Memory is on for a new install and costs money: said here, with the price and the way out
    mode = str(getattr(config, "memory_graph", "") or "Off")
    if mode == "Off":
        checks.append(Check("memory", "Linked Memory", OK, "Off: nothing is written, nothing is spent on it."))
    else:
        if memory_model is None:
            try:
                from src import model_table
                memory_model = model_table.model_for("memory") or "the memory model"
            except Exception:
                memory_model = "the memory model"
        checks.append(Check("memory", "Linked Memory", OK,
                            f"On ({mode}): after each conversation its facts are written down by {memory_model}, "
                            "which costs about $5-10 a month at heavy play on your language model account. "
                            "Switch it off on the Settings page, under Prompts."))

    if scripts is None:
        def scripts(mod_folder, out):
            from check_installed_scripts import startup_check
            return startup_check(mod_folder, out=out)
    lines: list[str] = []
    try:
        matching = bool(scripts(mod, lines.append)) if mod else True
    except Exception as e:
        matching, lines = True, [f"not checked: {e}"]
    skipped = [line for line in lines if "skipped" in line or "not checked" in line]
    if not matching:
        checks.append(Check("scripts", "Game scripts", TODO,
                            "The game would load a Mantella script that does not match this server.",
                            "In the mod manager, the newest MantellaScripts mod goes lowest in the left pane."))
    elif skipped or not mod:
        checks.append(Check("scripts", "Game scripts", WARN, skipped[0] if skipped else "Not checked: no mod folder yet."))
    else:
        checks.append(Check("scripts", "Game scripts", OK, "The installed scripts match this server."))

    if network:
        if get is None:
            import requests
            get = requests.get
        checks.append(_voice_server(value_of(config, VOICE_ADDRESS).rstrip("/"), get))

    checks.append(_voices(manifest or MANIFEST, folder_in_use(config, GAME_FOLDER)[0],
                          folder_in_use(config, MOD_FOLDER)[0]))

    try:
        count = (microphones or _microphones)()
    except Exception as e:
        count = -1
        logger.debug(f"setup: microphones not counted: {e}")
    if count > 0:
        checks.append(Check("mic", "Microphone", OK, f"{count} microphone{'s' if count != 1 else ''} found."))
    elif count == 0:
        checks.append(Check("mic", "Microphone", TODO, "Windows reports no microphone.",
                            "Plug in the headset or set its microphone as the default recording device."))

    for line in start_problems:
        checks.append(Check("start", "Server start", TODO, line, "Fix this, then start Mantella again."))
    return checks


def ready(checks: list[Check]) -> bool:
    return not any(c.state == TODO for c in checks)
