"""The list ships the settings files that live in Documents\\My Games (FRIK, ROCK, the flashlight) as an unticked
MO2 mod beside the server's own; the server puts them in place for a player who does not have them yet."""
from pathlib import Path

from src import my_games_files


def make(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def mo2_mods(tmp_path: Path) -> tuple[Path, Path]:
    mods = tmp_path / "mods"
    server = mods / "MantellaServer"
    server.mkdir(parents=True)
    my_games = tmp_path / "Documents" / "My Games"
    return server, my_games


def test_a_new_player_gets_the_shipped_files(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    make(server.parent / my_games_files.FOLDER, {"Fallout4VR/FRIK_Config/FRIK.ini": "fVrScale = 71.697685",
                                                 "Fallout4VR/Mods_Config/ROCK/ROCK.ini": "[ROCK]"})
    placed = my_games_files.place(server, my_games)
    assert sorted(placed) == ["Fallout4VR/FRIK_Config/FRIK.ini", "Fallout4VR/Mods_Config/ROCK/ROCK.ini"]
    assert (my_games / "Fallout4VR/FRIK_Config/FRIK.ini").read_text(encoding="utf-8") == "fVrScale = 71.697685"


def test_a_players_own_file_is_never_replaced(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    make(server.parent / my_games_files.FOLDER, {"Fallout4VR/FRIK_Config/FRIK.ini": "shipped"})
    make(my_games, {"Fallout4VR/FRIK_Config/FRIK.ini": "calibrated by the player"})
    assert my_games_files.place(server, my_games) == []
    assert (my_games / "Fallout4VR/FRIK_Config/FRIK.ini").read_text(encoding="utf-8") == "calibrated by the player"


def test_an_edition_adds_its_own_folder(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    make(server.parent / my_games_files.FOLDER, {"Fallout4VR/Mods_Config/PAPER/PAPER.ini": "a"})
    make(server.parent / (my_games_files.FOLDER + " Extra"), {"Fallout4VR/Mods_Config/Extra/Extra.ini": "b"})
    assert sorted(my_games_files.place(server, my_games)) == ["Fallout4VR/Mods_Config/Extra/Extra.ini",
                                                              "Fallout4VR/Mods_Config/PAPER/PAPER.ini"]


def test_a_server_outside_the_list_places_nothing(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    assert my_games_files.place(server, my_games) == []
    assert not my_games.exists()


def test_the_mod_managers_own_file_is_not_copied(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    make(server.parent / my_games_files.FOLDER, {"meta.ini": "[General]", "Fallout4VR/FRIK_Config/FRIK.ini": "x"})
    assert my_games_files.place(server, my_games) == ["Fallout4VR/FRIK_Config/FRIK.ini"]


# --- the game was started before the server: the mod has already written its own default file -----------------

DEFAULT = ("# the mod's own file\r\n[Grab]\r\nsShowSphere = wheninside\r\niLocation = 1\r\n"
           "[Head]\r\nsShowSphere = wheninside\r\nfFade = 1.400000\r\n")
SHIPPED = DEFAULT.replace("[Grab]\r\nsShowSphere = wheninside", "[Grab]\r\nsShowSphere = never")
LIGHT = "Fallout4VR/Mods_Config/Light/Light.ini"


def mod_with_default(mods: Path, name: str, text: str) -> None:
    """A real DLL that carries its default settings file as resource 101, as these mods' DLLs do."""
    import _ctypes
    import ctypes
    import shutil
    from ctypes import wintypes as w
    dll = mods / f"The {name} mod" / "F4SE" / "Plugins" / f"{name}.dll"
    dll.parent.mkdir(parents=True)
    shutil.copy(_ctypes.__file__, dll)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.BeginUpdateResourceW.restype = w.HANDLE
    k.BeginUpdateResourceW.argtypes = [w.LPCWSTR, w.BOOL]
    k.UpdateResourceW.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.WORD, ctypes.c_char_p, w.DWORD]
    k.EndUpdateResourceW.argtypes = [w.HANDLE, w.BOOL]
    raw = text.encode("utf-8")
    handle = k.BeginUpdateResourceW(str(dll), False)
    assert handle and k.UpdateResourceW(handle, 10, 101, 0, raw, len(raw)) and k.EndUpdateResourceW(handle, False)


def light(tmp_path: Path, theirs: str, shipped: str = SHIPPED):
    """(run, ini): a list that ships Light.ini, its mod, and the file the player has."""
    server, my_games = mo2_mods(tmp_path)
    mod_with_default(server.parent, "Light", DEFAULT)
    source, ini = server.parent / my_games_files.FOLDER / LIGHT, my_games / LIGHT
    for path, text in ((source, shipped), (ini, theirs)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return (lambda: my_games_files.fill_in(server, my_games, my_games / "Mantella")), ini, source


def test_a_default_file_the_mod_wrote_first_gets_the_lists_settings(tmp_path):
    run, ini, _ = light(tmp_path, DEFAULT)
    assert run() == [LIGHT]
    assert ini.read_bytes().decode("utf-8") == SHIPPED        # the other section's setting of that name untouched
    assert (tmp_path / "Documents/My Games/Mantella/settings_backups/Light.ini").read_bytes() == DEFAULT.encode()


def test_what_the_player_changed_is_kept(tmp_path):
    run, ini, _ = light(tmp_path, DEFAULT.replace("iLocation = 1", "iLocation = 2").replace("1.400000", "1.4"),
                        shipped=SHIPPED.replace("iLocation = 1", "iLocation = 3").replace("1.400000", "2.0"))
    run()
    text = ini.read_bytes().decode("utf-8")
    assert "iLocation = 2" in text and "[Grab]\r\nsShowSphere = never" in text
    assert "fFade = 2.0" in text                              # 1.4 is the default 1.400000, not a change


def test_a_setting_the_player_puts_back_to_the_default_stays(tmp_path):
    run, ini, _ = light(tmp_path, DEFAULT)
    run()
    ini.write_bytes(DEFAULT.encode("utf-8"))
    assert run() == []
    assert ini.read_bytes() == DEFAULT.encode("utf-8")


def test_a_setting_a_later_version_of_the_list_brings_is_filled_in(tmp_path):
    run, ini, source = light(tmp_path, DEFAULT)
    run()
    source.write_bytes(SHIPPED.replace("fFade = 1.400000", "fFade = 3.0").encode("utf-8"))
    assert run() == [LIGHT]
    assert "fFade = 3.0" in ini.read_bytes().decode("utf-8")


def test_a_file_whose_mod_has_no_default_inside_is_left_alone(tmp_path):
    server, my_games = mo2_mods(tmp_path)
    make(server.parent / my_games_files.FOLDER, {LIGHT: "[Grab]\nsShowSphere = never\n"})
    make(my_games, {LIGHT: "[Grab]\nsShowSphere = wheninside\n"})
    assert my_games_files.fill_in(server, my_games, my_games / "Mantella") == []
    assert "wheninside" in (my_games / LIGHT).read_text(encoding="utf-8")
