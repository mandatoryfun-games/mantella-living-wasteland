"""Crash-class lint: code that would fail the moment it runs.

The server is restarted during play, so a name that does not exist, a syntax error or a broken comparison ends
the player's conversation when that line is reached. These are the ruff rules for exactly that and nothing
stylistic: E9 (syntax / io errors), F63 (invalid comparisons), F7 (misplaced break, return, yield...),
F82 (undefined names). Style rules stay off - they would rewrite upstream Mantella code for no gain.
"""
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = "E9,F63,F7,F82"


def _ruff() -> list[str] | None:
    try:
        import ruff  # noqa: F401
        return [sys.executable, "-m", "ruff"]
    except ImportError:
        exe = shutil.which("ruff")
        return [exe] if exe else None


def test_no_crash_class_problems_in_the_server():
    cmd = _ruff()
    if cmd is None:
        pytest.skip("ruff is not installed")
    result = subprocess.run(cmd + ["check", "src", "--select", RULES, "--no-cache", "--output-format", "concise"],
                            cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


# Unused imports left in code inherited from upstream Mantella (and the fork it came from): kept as they are so
# merges from upstream stay clean. Any unused import NOT in this list fails - nothing new of this kind is added.
UPSTREAM_UNUSED_IMPORTS = {
    ('src/config/config_file_writer.py', 'pathlib.Path'),
    ('src/config/config_loader.py', 'src.config.config_json_writer.ConfigJsonWriter'),
    ('src/config/config_loader.py', 'src.conversation.action.Action'),
    ('src/config/definitions/llm_definitions.py', 'src.config.types.config_value_bool.ConfigValueBool'),
    ('src/config/definitions/other_definitions.py', 'src.config.types.config_value_multi_selection.ConfigValueMultiSelection'),
    ('src/config/definitions/other_definitions.py', 'src.conversation.action.Action'),
    ('src/config/definitions/stt_definitions.py', 'src.config.config_value_constraint.ConfigValueConstraintResult'),
    ('src/config/definitions/tts_definitions.py', 'os'),
    ('src/config/definitions/tts_definitions.py', 'src.config.config_value_constraint.ConfigValueConstraint'),
    ('src/config/definitions/tts_definitions.py', 'src.config.config_value_constraint.ConfigValueConstraintResult'),
    ('src/config/definitions/tts_definitions.py', 'src.config.types.config_value_float.ConfigValueFloat'),
    ('src/config/definitions/vision_definitions.py', 'os'),
    ('src/config/mantella_config_value_definitions_new.py', 'src.config.types.config_value.ConfigValue'),
    ('src/config/mantella_config_value_definitions_new.py', 'src.config.types.config_value_bool.ConfigValueBool'),
    ('src/config/mantella_config_value_definitions_new.py', 'src.conversation.action.Action'),
    ('src/config/types/config_value_int.py', 'src.config.types.config_value.ConfigValue'),
    ('src/conversation/conversation.py', 'src.conversation.action.Action'),
    ('src/conversation/conversation_log.py', 'pathlib.Path'),
    ('src/conversation/conversation_log.py', 'sys'),
    ('src/conversation/conversation_type.py', 'logging'),
    ('src/games/fallout4.py', 'src.character_manager.Character'),
    ('src/games/gameable.py', 'pathlib.Path'),
    ('src/http/file_communication_compatibility.py', 'ast'),
    ('src/http/file_communication_compatibility.py', 'pathlib.Path'),
    ('src/http/models.py', 'typing.Union'),
    ('src/http/routes/mantella_route.py', 'src.actions.function_manager.FunctionManager'),
    ('src/llm/function_client.py', 'src.llm.messages.SystemMessage'),
    ('src/llm/output/change_character_parser.py', 'typing.Callable'),
    ('src/llm/output/narration_parser.py', 'src.utils'),
    ('src/llm/output/narration_parser.py', 'typing.Callable'),
    ('src/tts/ttsable.py', 'datetime'),
    ('src/tts/ttsable.py', 'winsound'),
    ('src/tts/xtts.py', 'src.config.definitions.game_definitions.GameEnum'),
    ('src/ui/settings_ui_constructor.py', 'typing.Optional'),
    ('src/wiki/dump_parser.py', 'sys'),
    ('src/wiki/test_db.py', 'src.wiki.quest_lookup.get_quest_lookup'),
}


def test_no_new_unused_imports():
    import json
    cmd = _ruff()
    if cmd is None:
        pytest.skip("ruff is not installed")
    result = subprocess.run(cmd + ["check", "src", "--select", "F401", "--no-cache", "--output-format", "json"],
                            cwd=ROOT, capture_output=True, text=True, timeout=120)
    found = {(str(pathlib.Path(f["filename"]).relative_to(ROOT)).replace("\\", "/"), f["message"].split("`")[1])
             for f in json.loads(result.stdout or "[]")}
    assert found - UPSTREAM_UNUSED_IMPORTS == set(), sorted(found - UPSTREAM_UNUSED_IMPORTS)
