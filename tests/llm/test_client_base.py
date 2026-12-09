from src.llm.client_base import ClientBase, VisionMode
from src.llm.llm_model_list import LLMModelList
import pytest

# This module tests get_model_list itself, so it needs the unfaked one.
pytestmark = pytest.mark.real_llm_client
from src.config.config_loader import ConfigLoader
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest

def test_key_found_in_mod_parent(tmp_path, monkeypatch):
    """Test finding API key in mod parent folder"""
    # Setup mock mod_parent_folder structure
    mock_mod_path = tmp_path / "a" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    key_file = "test_key.txt"
    (tmp_path / key_file).write_text("sk-123")
    
    assert ClientBase._get_api_key([key_file], False) == "sk-123"


def test_key_found_locally(tmp_path, monkeypatch):
    """Test finding API key in local directory"""
    # Setup empty mod_parent_folder
    mock_mod_path = tmp_path / "empty" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    # Create key in current working directory
    key_file = "local_key.txt"
    (tmp_path / key_file).write_text("sk-456")
    
    assert ClientBase._get_api_key([key_file], False) == "sk-456"


def test_key_not_found(tmp_path, monkeypatch, caplog):
    """Test missing key file handling"""
    mock_mod_path = tmp_path / "a" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    result = ClientBase._get_api_key(["missing.txt"], False)
    
    assert result is None


def test_string_argument(tmp_path, monkeypatch):
    """Test string instead of list argument (strings should be converted to lists in the function itself)"""
    mock_mod_path = tmp_path / "a" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    key_file = "single_key.txt"
    (tmp_path / key_file).write_text("sk-789")
    
    assert ClientBase._get_api_key(key_file, False) == "sk-789"


def test_empty_key_file(tmp_path, monkeypatch):
    """Test empty key file skips to next candidate"""
    mock_mod_path = tmp_path / "a" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    # Create empty key file
    empty_key = "empty.txt"
    (tmp_path / empty_key).write_text("  \n")
    
    # Create valid local key
    valid_key = "valid.txt"
    (tmp_path / valid_key).write_text("sk-abc")
    
    assert ClientBase._get_api_key([empty_key, valid_key], False) == "sk-abc"


def test_key_priority(tmp_path, monkeypatch):
    """Test that the first key in the list is prioritized"""
    mock_mod_path = tmp_path / "a" / "b" / "c"
    mock_mod_path.mkdir(parents=True)
    monkeypatch.setattr('src.utils.resolve_path', lambda: mock_mod_path)
    
    first_key = "first.txt"
    (tmp_path / first_key).write_text("sk-abc")
    
    second_key = "second.txt"
    (tmp_path / second_key).write_text("sk-def")
    
    assert ClientBase._get_api_key([first_key, second_key], False) == "sk-abc"


def test_unknown_service_returns_custom():
    result = ClientBase.get_model_list("Unknown", "key.txt")
    assert result.available_models == [("Custom model", "Custom model")]
    assert result.allows_manual_model_input is True


@patch('src.llm.client_base.ClientBase._get_api_key')
def test_openrouter_missing_key(mock_get_key):
    """Test OpenRouter with missing API key"""
    mock_get_key.return_value = None
    result = ClientBase.get_model_list("OpenRouter", "missing.txt")
    assert "No secret key found" in result.available_models[0][0]


def _fake_openrouter_models():
    """Two models as OpenRouter describes them, one vision-capable.

    Faked deliberately. This test used to call the live OpenRouter model
    endpoint - it passed only while the machine had internet and a valid
    key, and it tested their catalogue rather than our filtering. What is
    worth pinning is the filter: given a list, does is_vision narrow it.
    """
    def model(model_id, modality):
        return SimpleNamespace(
            id=model_id,
            model_extra={
                "context_length": 128000,
                "pricing": {"prompt": "0.000001", "completion": "0.000002"},
                "architecture": {"modality": modality},
                "supported_parameters": ["tools"],
            },
        )

    return SimpleNamespace(data=[
        model("vendor/sees-pictures", "text+image->text"),
        model("vendor/text-only", "text->text"),
    ])


@patch('src.llm.client_base.ClientBase._get_api_key')
@patch('src.llm.client_base.OpenAI')
def test_is_vision_filtering(mock_openai, mock_get_key):
    """Only vision-capable models survive the vision filter."""
    mock_get_key.return_value = "sk-test"
    mock_openai.return_value.models.list.return_value = _fake_openrouter_models()

    result = ClientBase.get_model_list("OpenRouter", "key.txt", is_vision=True)

    assert result.available_models, "the filter removed everything"
    assert all("✅ Vision" in name for name, _ in result.available_models)
    assert [model_id for _, model_id in result.available_models] ==         ["vendor/sees-pictures"]


@patch('src.llm.client_base.ClientBase._get_api_key')
@patch('src.llm.client_base.OpenAI')
def test_without_the_vision_flag_everything_is_offered(mock_openai, mock_get_key):
    mock_get_key.return_value = "sk-test"
    mock_openai.return_value.models.list.return_value = _fake_openrouter_models()

    result = ClientBase.get_model_list("OpenRouter", "key.txt")

    assert len(result.available_models) == 2

class TestVisionFollowUp:
    """The vision action's prompt line sits in the system message on every call.
    On the turn where the image is finally attached, the player's "look at that"
    is still in history and the instruction still says to reply with the keyword,
    so the model emits 'Vision:' a second time and never describes anything.
    Observed in game: screenshot captured, transcription correct, reply 'Vision:'.
    """

    def test_note_is_added_to_the_system_message(self):
        messages = [
            {"role": "system", "content": "You are Piper. Reply with exactly 'Vision:'..."},
            {"role": "user", "content": "look at that"},
        ]
        out = ClientBase._append_vision_followup(list(messages))
        assert "already looked" in out[0]["content"].lower()
        assert out[0]["role"] == "system"
        assert len(out) == len(messages), "must not add a message, only amend the system one"

    def test_user_message_is_untouched(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "look at that"},
        ]
        out = ClientBase._append_vision_followup(list(messages))
        assert out[1]["content"] == "look at that"

    def test_no_system_message_is_survivable(self):
        messages = [{"role": "user", "content": "look at that"}]
        out = ClientBase._append_vision_followup(list(messages))
        assert len(out) == 1 and out[0]["content"] == "look at that"

    def test_note_covers_being_looked_at(self):
        """In VR the screenshot is the player's viewpoint, so asking an NPC to
        look while facing them hands them a picture of themselves. Without
        guidance they describe themselves in the third person, as a stranger."""
        messages = [{"role": "system", "content": "sys"}]
        note = ClientBase._append_vision_followup(messages)[0]["content"].lower()
        assert "yourself" in note or "you appear" in note
        assert "centre" in note or "center" in note, "should say what the player is pointing at"


class TestVisionDeferral:
    """A pending 'look at this' is consumed by whichever LLM call happens next.
    When that call is a silence-timeout continuation - whose prompt says "Do NOT
    describe what you see like a narrator" - the image arrives with an
    instruction not to mention it, and the player never gets an answer (the
    NPC replies with unrelated filler).
    """

    @staticmethod
    def _client():
        c = ClientBase.__new__(ClientBase)
        c._suppress_vision = False
        c._enable_vision_next_call = False
        c._skip_vision_once = False
        c._vision_mode = VisionMode.ON_DEMAND
        return c

    def test_pending_look_survives_a_deferred_call(self):
        c = self._client()
        c.enable_vision_for_next_call()
        c.skip_vision_for_next_call()
        assert c._should_enable_vision() is False, "must not spend the look here"
        assert c._enable_vision_next_call is True, "the look must still be pending"
        assert c._should_enable_vision() is True, "and fire on the next real turn"

    def test_deferral_is_one_shot(self):
        c = self._client()
        c.skip_vision_for_next_call()
        c._should_enable_vision()
        assert c._skip_vision_once is False

    def test_always_on_is_deferred_too(self):
        """In always-on mode a menu or pause screenshot is just as useless."""
        c = self._client()
        c._vision_mode = VisionMode.ALWAYS_ON
        c.skip_vision_for_next_call()
        assert c._should_enable_vision() is False
        assert c._should_enable_vision() is True


class TestTheKeyIsKeptWithTheSettings:
    """A player's key lives in Documents\\My Games\\Mantella with their settings. Beside the server it sat inside
    the modlist's own mod folder, where an update of the list can remove it and a compile can take it along."""

    @staticmethod
    def _install(tmp_path, monkeypatch):
        docs = tmp_path / "Documents" / "My Games" / "Mantella"
        docs.mkdir(parents=True)
        monkeypatch.setattr("src.utils.get_my_games_directory", lambda *a, **k: str(docs) + "\\")
        server = tmp_path / "mods" / "MantellaServer"
        (server / "src").mkdir(parents=True)
        monkeypatch.setattr("src.utils.resolve_path", lambda: server / "src")
        monkeypatch.chdir(server)
        return docs, server

    def test_a_key_saved_on_the_setup_page_is_found(self, tmp_path, monkeypatch):
        docs, _ = self._install(tmp_path, monkeypatch)
        (docs / "GPT_SECRET_KEY.txt").write_text("sk-documents\n")
        assert ClientBase._get_api_key("GPT_SECRET_KEY.txt", False) == "sk-documents"

    def test_it_is_used_before_an_older_one_beside_the_server(self, tmp_path, monkeypatch):
        docs, server = self._install(tmp_path, monkeypatch)
        (server / "GPT_SECRET_KEY.txt").write_text("sk-old\n")
        (docs / "GPT_SECRET_KEY.txt").write_text("sk-documents\n")
        assert ClientBase._get_api_key("GPT_SECRET_KEY.txt", False) == "sk-documents"
