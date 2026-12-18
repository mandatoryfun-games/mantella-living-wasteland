"""Settings files that live in Documents\\My Games rather than the game folder (FRIK, ROCK, the flashlight and the
like). A mod manager cannot put files there, so the modlist ships them as an unticked mod beside the server's own,
laid out as they go under My Games, and the server copies any the player does not have yet. A file already there
is the player's and is never replaced; only its settings still at the mod's own default get the list's value
(fill_in), for a mod whose game was started before the server has already written its defaults. An edition can add its own folder: any folder whose name starts with
FOLDER is read."""
import json
import shutil
from pathlib import Path

FOLDER = "Living Wasteland - My Games Files"
MOD_MANAGER_FILES = {"meta.ini"}
RECORD = "my_games_settings.json"       # the list's values already given, per file
BACKUPS = "settings_backups"
DEFAULT_INI = 101                        # the resource these mods write their first file from
RCDATA = 10


def place(server_folder: Path, my_games: Path) -> list[str]:
    """Copies the shipped files the player lacks; returns them as paths under My Games."""
    mods = Path(server_folder).parent
    placed = []
    for source in sorted(p for p in mods.glob(FOLDER + "*") if p.is_dir()):
        for f in sorted(p for p in source.rglob("*") if p.is_file()):
            rel = f.relative_to(source)
            if len(rel.parts) == 1 and rel.name.lower() in MOD_MANAGER_FILES:
                continue
            target = Path(my_games) / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            placed.append(rel.as_posix())
    return placed


def fill_in(server_folder: Path, my_games: Path, save_folder: Path) -> list[str]:
    """Gives the player's files the list's value for every setting still at the mod's own default, each value once:
    what the player changed stays, and so does a setting they put back. Returns the files changed."""
    mods, save_folder = Path(server_folder).parent, Path(save_folder)
    record_path = save_folder / RECORD
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    changed, before = [], json.dumps(record, sort_keys=True)
    for source in sorted(p for p in mods.glob(FOLDER + "*") if p.is_dir()):
        for f in sorted(source.rglob("*.ini")):
            rel = f.relative_to(source)
            target = Path(my_games) / rel
            if len(rel.parts) == 1 or not target.is_file():
                continue
            default = _default_ini(mods, f.stem)
            if default is None:
                continue
            defaults, given = _settings(default), record.setdefault(rel.as_posix(), {})
            new = {}
            for key, value in _settings(f.read_bytes().decode("utf-8", "replace")).items():
                name = " ".join(key)
                if key in defaults and not _same(value, defaults[key]) and given.get(name) != value:
                    new[key] = given[name] = value
            raw = target.read_bytes()
            text = _with_values(raw.decode("utf-8", "surrogateescape"), defaults, new)
            data = text.encode("utf-8", "surrogateescape")
            if data != raw:
                (save_folder / BACKUPS).mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, save_folder / BACKUPS / target.name)
                target.write_bytes(data)
                changed.append(rel.as_posix())
    if json.dumps(record, sort_keys=True) != before:
        save_folder.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps(record, indent=1), encoding="utf-8")
    return changed


def _lines(text: str):
    """Each line with its (section, name) and value; None for a line that sets nothing."""
    section = ""
    for line in text.splitlines(keepends=True):
        bare = line.strip().lstrip("\ufeff")
        if bare.startswith("["):
            section = bare
        name, equals, value = bare.partition("=")
        if equals and bare[0] not in "#;[":
            yield line, (section, name.strip()), value.strip()
        else:
            yield line, None, ""


def _settings(text: str) -> dict:
    return {key: value for _line, key, value in _lines(text) if key}


def _same(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)         # the mods write 1.4 back as 1.400000
    except ValueError:
        return a == b


def _with_values(text: str, defaults: dict, new: dict) -> str:
    out = []
    for line, key, value in _lines(text):
        if key in new and _same(value, defaults[key]):
            end = line[len(line.rstrip("\r\n")):]
            line = line[:line.index("=") + 1] + " " + new[key] + end
        out.append(line)
    return "".join(out)


def _default_ini(mods: Path, name: str) -> str | None:
    """The default settings file inside the mod's DLL, which is opened as data: none of its code runs."""
    dll = next(iter(sorted(mods.glob(f"*/F4SE/Plugins/{name}.dll"))), None)
    if dll is None:
        return None
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryExW.restype, k.LoadLibraryExW.argtypes = w.HMODULE, [w.LPCWSTR, w.HANDLE, w.DWORD]
    k.FindResourceW.restype, k.FindResourceW.argtypes = w.HANDLE, [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p]
    k.LoadResource.restype, k.LoadResource.argtypes = w.HANDLE, [w.HMODULE, w.HANDLE]
    k.LockResource.restype, k.LockResource.argtypes = ctypes.c_void_p, [w.HANDLE]
    k.SizeofResource.restype, k.SizeofResource.argtypes = w.DWORD, [w.HMODULE, w.HANDLE]
    k.FreeLibrary.argtypes = [w.HMODULE]
    as_data = 0x2 | 0x20                    # LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE
    module = k.LoadLibraryExW(str(dll), None, as_data)
    if not module:
        return None
    try:
        found = k.FindResourceW(module, DEFAULT_INI, RCDATA)
        if not found:
            return None
        return ctypes.string_at(k.LockResource(k.LoadResource(module, found)),
                                k.SizeofResource(module, found)).decode("utf-8", "replace")
    finally:
        k.FreeLibrary(module)
