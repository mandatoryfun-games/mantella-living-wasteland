"""A "%" in config.ini is text.

configparser's interpolation took "50%" for a reference and the server would not start; the writer
never escapes it, so a value saved from the settings page could stop the next start.
"""
import re

from src.config.config_loader import ConfigLoader


def _set(path, key, value):
    text = path.read_text(encoding="utf-8")
    # the value's own line and its indented continuation lines
    text, n = re.subn(rf"(?m)^{key} =.*(?:\n[ \t]+\S.*)*", f"{key} = {value}", text, count=1)
    assert n == 1, key
    path.write_text(text, encoding="utf-8")


def test_a_percent_sign_loads_and_survives_a_save(tmp_path):
    said = "Talk about the weather 50% of the time, %USERNAME% or not."
    # a config.ini from before the settings were stored: read in at the first start
    (tmp_path / "config.ini").write_text(f"[Prompts]\nradiant_start_prompt = {said}\n", encoding="utf-8")
    loaded = ConfigLoader(mygame_folder_path=str(tmp_path))
    assert loaded.radiant_start_prompt == said
    loaded._ConfigLoader__write_config_state(loaded._ConfigLoader__definitions)   # as the settings page saves
    again = ConfigLoader(mygame_folder_path=str(tmp_path))
    assert again.radiant_start_prompt == said
