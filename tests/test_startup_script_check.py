"""The server refuses to start on a script the game would load stale.

The installed-script check is part of start-up and fails fast. Bugs of the
'stale voice line' and 'wrong power armour' kind come from the mod manager
loading an older script build while the server speaks a newer protocol,
and none of them looks like a load-order problem from inside the game.
"""
import inspect
import os
import struct

import pytest

import check_installed_scripts as chk


def _pex(path, literals, source="MantellaX.psc"):
    """A minimal Fallout 4 .pex header with the given string table."""
    def w(s):
        b = s.encode("utf-8")
        return struct.pack("<H", len(b)) + b
    blob = struct.pack("<IBBH", chk.PEX_MAGIC, 3, 9, 2) + struct.pack("<Q", 1_700_000_000)
    blob += w(source) + w("user") + w("machine")
    blob += struct.pack("<H", len(literals)) + b"".join(w(s) for s in literals)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


def _instance(tmp_path, *, modlist, scripts, profile="FO4VR List"):
    """An MO2 instance: ModOrganizer.ini, one profile, the given mods."""
    root = tmp_path / "fo4"
    root.mkdir()
    (root / "ModOrganizer.ini").write_text(f"[General]\nselected_profile=@ByteArray({profile})\n", encoding="utf-8")
    (root / "profiles" / profile).mkdir(parents=True)
    (root / "profiles" / profile / "modlist.txt").write_text("\n".join(modlist) + "\n", encoding="utf-8")
    for mod, files in scripts.items():
        for name, literals in files.items():
            _pex(root / "mods" / mod / "Scripts" / name, literals)
    (root / "mods" / "MantellaMod").mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def papyrus(tmp_path):
    d = tmp_path / "papyrus"
    d.mkdir()
    (d / "MantellaX.psc").write_text('String s = "mantella_actor_inventory"\n', encoding="utf-8")
    return d


class TestFindingTheInstance:

    def test_the_selected_profile_keeps_its_last_letter(self, tmp_path):
        # str.strip('@ByteArray()"') strips characters: "FO4VR List" -> "FO4VR Lis".
        root = _instance(tmp_path, modlist=[], scripts={}, profile="FO4VR List")
        assert chk.selected_profile(str(root)) == "FO4VR List"

    @pytest.mark.parametrize("line", [
        "selected_profile = @ByteArray(FO4VR List)",
        "selected_profile = FO4VR List",
        'selected_profile="FO4VR List"',
    ])
    def test_the_profile_is_read_as_a_list_installer_writes_it(self, tmp_path, line):
        # An installer that rewrites the file puts spaces around the "=", until the mod manager first saves it.
        root = _instance(tmp_path, modlist=[], scripts={})
        (root / "profiles" / "Another").mkdir()
        (root / "ModOrganizer.ini").write_text(f"[General]\n{line}\n", encoding="utf-8")
        assert chk.selected_profile(str(root)) == "FO4VR List"

    def test_the_only_profile_is_the_one_when_none_is_named(self, tmp_path):
        root = _instance(tmp_path, modlist=[], scripts={})
        (root / "ModOrganizer.ini").write_text("[General]\ngameName=Fallout 4 VR\n", encoding="utf-8")
        assert chk.selected_profile(str(root)) == "FO4VR List"

    def test_no_profile_is_guessed_among_several(self, tmp_path):
        root = _instance(tmp_path, modlist=[], scripts={})
        (root / "profiles" / "Another").mkdir()
        (root / "profiles" / "Another" / "modlist.txt").write_text("", encoding="utf-8")
        (root / "ModOrganizer.ini").write_text("[General]\ngameName=Fallout 4 VR\n", encoding="utf-8")
        assert chk.selected_profile(str(root)) is None

    def test_mod_voices_are_found_before_the_mod_manager_first_runs(self, tmp_path):
        from src import game_voices
        root = _instance(tmp_path, modlist=["+Settlers"], scripts={})
        (root / "profiles" / "FO4VR List" / "plugins.txt").write_text("", encoding="utf-8")
        (root / "ModOrganizer.ini").write_text("[General]\nselected_profile = @ByteArray(FO4VR List)\n", encoding="utf-8")
        sources = game_voices._mo2_sources(str(root / "mods" / "MantellaMod"), tmp_path)
        assert sources is not None and sources.enabled == ["Settlers"]

    def test_the_mod_folder_leads_to_its_instance(self, tmp_path):
        root = _instance(tmp_path, modlist=[], scripts={})
        assert chk.mo2_root_for(str(root / "mods" / "MantellaMod")) == str(root)

    def test_a_plain_data_folder_has_no_instance(self, tmp_path):
        assert chk.mo2_root_for(str(tmp_path / "Fallout 4 VR" / "Data")) is None
        assert chk.mo2_root_for("") is None


class TestStartUp:

    def test_matching_scripts_pass(self, tmp_path, papyrus):
        root = _instance(tmp_path, modlist=["+MantellaScripts_v53", "+MantellaMod"],
                         scripts={"MantellaScripts_v53": {"MantellaX.pex": ["mantella_actor_inventory"]}})
        lines = []
        assert chk.startup_check(str(root / "mods" / "MantellaMod"), out=lines.append, papyrus_dir=str(papyrus))
        assert any("up to date" in l for l in lines)

    def test_an_older_bundle_winning_fails(self, tmp_path, papyrus):
        # v50 lower in the pane (first in modlist.txt) wins over v53.
        root = _instance(tmp_path, modlist=["+MantellaScripts_v50", "+MantellaScripts_v53", "+MantellaMod"],
                         scripts={"MantellaScripts_v53": {"MantellaX.pex": ["mantella_actor_inventory"]},
                                  "MantellaScripts_v50": {"MantellaX.pex": ["something_older"]}})
        lines = []
        assert chk.startup_check(str(root / "mods" / "MantellaMod"), out=lines.append, papyrus_dir=str(papyrus)) is False
        assert any("STALE" in l for l in lines)

    def test_a_missing_script_fails(self, tmp_path, papyrus):
        root = _instance(tmp_path, modlist=["+MantellaMod"], scripts={})
        assert chk.startup_check(str(root / "mods" / "MantellaMod"), out=lambda l: None, papyrus_dir=str(papyrus)) is False

    def test_no_instance_means_nothing_to_check(self, tmp_path, papyrus):
        lines = []
        assert chk.startup_check(str(tmp_path / "Data"), out=lines.append, papyrus_dir=str(papyrus)) is True
        assert any("skipped" in l for l in lines)

    def test_the_escape_hatch(self, tmp_path, papyrus, monkeypatch):
        root = _instance(tmp_path, modlist=["+MantellaScripts_v50", "+MantellaMod"],
                         scripts={"MantellaScripts_v50": {"MantellaX.pex": ["something_older"]}})
        monkeypatch.setenv(chk.SKIP_ENV, "1")
        assert chk.startup_check(str(root / "mods" / "MantellaMod"), out=lambda l: None, papyrus_dir=str(papyrus)) is True


class TestWiring:

    def test_main_checks_before_serving_and_does_not_answer_the_game_on_failure(self):
        # Read as text: importing main pulls in onnxruntime, which does not
        # initialise under the test runner.
        import pathlib
        src = (pathlib.Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        i_check = src.index("startup_check(config.mod_path_base")
        i_serve = src.index("mantella_http_server.start(int(config.port), routes")
        assert i_check < i_serve
        # a failed check serves the pages alone (the Setup page says why) and never reaches the game's route
        i_pages = src.index("[StartUI(config, start_problems)]")
        assert i_check < i_pages < src.index("conversation = mantella_route(")
        assert "return 1" in src[i_pages:i_serve]
        assert "GameEnum.FALLOUT4_VR" in src
