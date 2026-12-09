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
