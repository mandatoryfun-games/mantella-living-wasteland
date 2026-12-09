"""What a clone of this repo needs to start on someone else's PC with nothing set up by hand."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from src import model_table
from src.config.config_loader import default_lip_folders
from src.config.definitions.game_definitions import GameDefinitions
from src.config.definitions.stt_definitions import STTDefinitions
from src.setup import config_problem_lines

REPO = Path(__file__).resolve().parents[1]


class TestStartingUp:
    def test_a_failed_start_reports_it_and_waits(self):
        """Every failure in setup hit an unassigned logger: a raw traceback, and the window closed."""
        script = ("from unittest.mock import patch\n"          # its own process: main.py imports onnxruntime before
                  "import main\n"                              # pandas, which the test run has already loaded
                  "with patch.object(main, 'MantellaSetup', side_effect=OSError('no folder')), "
                  "patch('builtins.input', return_value='') as waited:\n"
                  "    main.main()\n"
                  "print('WAITED', waited.call_count)\n")
        run = subprocess.run([sys.executable, "-c", script], cwd=REPO, capture_output=True, text=True, timeout=120,
                             stdin=subprocess.DEVNULL)
        assert "WAITED 1" in run.stdout, run.stderr[-600:]

    def test_the_version_names_the_release(self):
        """The start line named only the upstream preview the server was forked from."""
        script = ("from unittest.mock import patch, MagicMock\n"
                  "import main\n"
                  "setup = MagicMock()\n"
                  "setup.return_value.initialise.side_effect = OSError('stop here')\n"
                  "with patch.object(main, 'MantellaSetup', setup), patch('builtins.input', return_value=''):\n"
                  "    main.main()\n"
                  "print('VERSION', setup.return_value.initialise.call_args.kwargs['mantella_version'])\n")
        run = subprocess.run([sys.executable, "-c", script], cwd=REPO, capture_output=True, text=True, timeout=120,
                             stdin=subprocess.DEVNULL)
        assert "VERSION 0.14 Preview 1 - The Living Wasteland 1.0.0" in run.stdout, run.stdout[-300:] + run.stderr[-600:]

    def test_the_setting_that_stopped_it_is_named(self):
        lines = config_problem_lines({"fallout4vr_folder": ["Fallout4VR.exe is not in this folder"]})
        assert lines == ["  fallout4vr_folder: Fallout4VR.exe is not in this folder"]

    def test_the_user_folder_is_not_in_the_repo(self):
        tracked = subprocess.run(["git", "ls-files", "profiles.ini", "custom_user_folder.ini"], cwd=REPO,
                                 capture_output=True, text=True).stdout
        assert tracked.strip() == ""


class TestModelTable:
    TEMPLATE = REPO / "schemas" / "model_table.template.json"

    def test_a_missing_table_is_made_from_the_template(self, tmp_path):
        table = tmp_path / "data" / "model_table.json"
        assert model_table.ensure_exists(table) is True
        assert model_table.check(table) == []

    def test_an_existing_table_is_left_alone(self, tmp_path):
        table = tmp_path / "model_table.json"
        table.write_text('{"mine": true}', encoding="utf-8")
        assert model_table.ensure_exists(table) is False
        assert json.loads(table.read_text(encoding="utf-8")) == {"mine": True}

    def test_linked_memory_has_a_model(self):
        assert json.loads(self.TEMPLATE.read_text(encoding="utf-8"))["memory"]["model"]

    def test_nothing_of_this_pc_is_in_the_template(self):
        text = self.TEMPLATE.read_text(encoding="utf-8")
        assert not re.search(r"\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b", text)
        assert '"key_file"' not in text


class TestSpeechToText:
    def test_the_default_is_the_one_that_is_installed(self):
        """moonshine is commented out of requirements.txt: as the default, every mic line failed."""
        assert STTDefinitions.get_stt_service_config_value().default_value == "Whisper"
        requirements = (REPO / "requirements.txt").read_text(encoding="utf-8")
        assert re.search(r"^faster-whisper==", requirements, re.M)


class TestGame:
    def test_the_default_game_is_fallout_4_vr(self):
        assert GameDefinitions.get_game_config_value().default_value == "Fallout4VR"


class TestLipTools:
    def _folders(self, tmp_path, *made):
        for folder in made:
            (tmp_path / folder).mkdir(parents=True)
        return tmp_path / "Fallout 4 VR", tmp_path / "mods" / "Mantella"

    def test_the_mods_own_tools_are_found_with_nothing_set(self, tmp_path):
        game, mod = self._folders(tmp_path, "Fallout 4 VR", "mods/Mantella/Sound/Voice/Processing")
        assert default_lip_folders("", "", str(game), str(mod))[1] == str(mod / "Sound" / "Voice" / "Processing")

    def test_the_creation_kit_is_found_beside_the_vr_game(self, tmp_path):
        game, mod = self._folders(tmp_path, "Fallout 4 VR", "Fallout 4/Tools/LipGen")
        assert default_lip_folders("", "", str(game), str(mod))[0] == str(tmp_path / "Fallout 4" / "Tools" / "LipGen")

    def test_the_vr_games_own_folder_comes_first(self, tmp_path):
        game, mod = self._folders(tmp_path, "Fallout 4 VR/Tools/LipGen", "Fallout 4/Tools/LipGen")
        assert default_lip_folders("", "", str(game), str(mod))[0] == str(game / "Tools" / "LipGen")

    def test_a_folder_set_by_hand_wins(self, tmp_path):
        game, mod = self._folders(tmp_path, "Fallout 4 VR/Tools/LipGen", "mods/Mantella/Sound/Voice/Processing")
        assert default_lip_folders("X:/lip", "X:/fx", str(game), str(mod)) == ("X:/lip", "X:/fx")

    def test_nothing_found_stays_empty(self, tmp_path):
        game, mod = self._folders(tmp_path, "Fallout 4 VR")
        assert default_lip_folders("", "", str(game), str(mod)) == ("", "")

    def test_a_skyrim_config_with_no_game_folder_does_not_fail(self):
        assert default_lip_folders("", "", None, "") == ("", "")



class TestPlainErrors:
    def test_a_refused_key_and_an_empty_account_are_named(self):
        from src.llm.client_base import service_problem

        class Refused(Exception):
            def __init__(self, status_code):
                self.status_code = status_code

        assert "API key" in service_problem(Refused(401))
        assert "credit" in service_problem(Refused(402))
        assert service_problem(Refused(500)) == "" and service_problem(ValueError()) == ""

    def test_a_failed_voice_line_says_why(self, default_config):
        """The game showed "Text-to-Speech Error: " with nothing after it."""
        from tests.test_conversation_flows import StubTTS
        from src.tts.synthesization_options import SynthesizationOptions

        class NoVoice(StubTTS):
            def tts_synthesize(self, voiceline, final_voiceline_file, synth_options):
                return None

        with pytest.raises(FileNotFoundError, match="TTS server"):
            NoVoice(default_config).synthesize("voice", "Hello there.", "", "", "", SynthesizationOptions(False, False))

    def test_a_missing_voice_list_is_reported(self, tmp_path, monkeypatch, caplog):
        from src.tts.omnivoice import Omnivoice
        monkeypatch.chdir(tmp_path)
        assert Omnivoice._load_manifest() == set()
        # a player has no such list: they are sent to where the voices are made
        assert "Build the voices from your game on the Setup page" in caplog.text
