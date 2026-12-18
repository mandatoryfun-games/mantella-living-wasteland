"""Settings are stored in settings.db in the Mantella folder; a config.ini from before is read in once."""
import sqlite3
from pathlib import Path

from src.config import settings_store
from src.config.config_loader import ConfigLoader

SAID = "Talk about the weather 50% of the time,\n%USERNAME% or not."


def _set(config, key, value):
    config.definitions.get_config_value_definition(key).value = value


def _ini(folder: Path, **values) -> Path:
    ini = folder / "config.ini"
    ini.write_text("[Settings]\n" + "".join(f"{k} = {v}\n" for k, v in values.items()), encoding="utf-8")
    return ini


class TestStoring:
    def test_a_first_start_stores_the_defaults_and_writes_no_ini(self, tmp_path):
        ConfigLoader(str(tmp_path))
        assert (tmp_path / "settings.db").is_file() and not (tmp_path / "config.ini").exists()
        assert "omnivoice_url" in settings_store.read_all(tmp_path)

    def test_a_change_is_there_at_the_next_start(self, tmp_path):
        first = ConfigLoader(str(tmp_path))
        _set(first, "omnivoice_url", "http://192.168.1.20:7860")
        _set(first, "radiant_start_prompt", SAID)
        _set(first, "automatic_greeting", not first.automatic_greeting)
        again = ConfigLoader(str(tmp_path))
        assert again.omnivoice_url == "http://192.168.1.20:7860"
        assert again.radiant_start_prompt == SAID
        assert again.automatic_greeting is (not first.automatic_greeting)

    def test_every_setting_comes_back_as_it_was(self, tmp_path):
        first = ConfigLoader(str(tmp_path))
        again = ConfigLoader(str(tmp_path))
        for key, definition in first.definitions.all_values.items():
            assert again.definitions.get_config_value_definition(key).value == definition.value, key

    def test_a_setting_this_version_does_not_have_is_left_alone(self, tmp_path):
        ConfigLoader(str(tmp_path))
        settings_store.write_all(tmp_path, {"a_setting_of_another_version": "x"})
        ConfigLoader(str(tmp_path))                 # starts all the same
        assert settings_store.read_all(tmp_path)["a_setting_of_another_version"] == "x"

    def test_an_unchanged_setting_keeps_its_time(self, tmp_path):
        settings_store.write_all(tmp_path, {"a": "1", "b": "2"})
        con = sqlite3.connect(tmp_path / "settings.db")
        con.execute("UPDATE settings SET changed = 5")
        con.commit()
        settings_store.write_all(tmp_path, {"a": "1", "b": "3"})
        times = dict(con.execute("SELECT identifier, changed FROM settings"))
        con.close()
        assert times["a"] == 5 and times["b"] > 5


class TestAnInstallFromBefore:
    def test_its_config_ini_is_read_in_once_and_set_aside(self, tmp_path):
        _ini(tmp_path, omnivoice_url="http://10.0.0.7:7860", automatic_greeting="True")
        config = ConfigLoader(str(tmp_path))
        assert config.omnivoice_url == "http://10.0.0.7:7860" and config.automatic_greeting is True
        assert not (tmp_path / "config.ini").exists()
        assert "http://10.0.0.7:7860" in (tmp_path / "config.ini.imported").read_text(encoding="utf-8")
        assert ConfigLoader(str(tmp_path)).omnivoice_url == "http://10.0.0.7:7860"

    def test_a_config_ini_put_back_later_is_not_read(self, tmp_path):
        _ini(tmp_path, omnivoice_url="http://10.0.0.7:7860")
        ConfigLoader(str(tmp_path))
        _ini(tmp_path, omnivoice_url="http://10.0.0.99:7860")
        assert ConfigLoader(str(tmp_path)).omnivoice_url == "http://10.0.0.7:7860"

    def test_a_look_changes_nothing_in_the_folder(self, tmp_path):
        ini = _ini(tmp_path, omnivoice_url="http://10.0.0.7:7860")
        before = ini.read_bytes()
        looked = ConfigLoader(str(tmp_path), read_only=True)
        assert looked.omnivoice_url == "http://10.0.0.7:7860"
        _set(looked, "omnivoice_url", "http://10.0.0.8:7860")
        assert sorted(p.name for p in tmp_path.iterdir()) == ["config.ini"] and ini.read_bytes() == before

    def test_a_look_at_an_empty_folder_makes_nothing(self, tmp_path):
        ConfigLoader(str(tmp_path), read_only=True)
        assert list(tmp_path.iterdir()) == []


class TestAToolWithoutTheServer:
    def test_it_reads_the_stored_setting(self, tmp_path):
        config = ConfigLoader(str(tmp_path))
        _set(config, "omnivoice_url", "http://192.168.1.20:7860")
        assert settings_store.read_value(tmp_path, "omnivoice_url") == "http://192.168.1.20:7860"

    def test_it_reads_a_config_ini_not_read_in_yet(self, tmp_path):
        _ini(tmp_path, omnivoice_url="http://10.0.0.7:7860")
        assert settings_store.read_value(tmp_path, "omnivoice_url") == "http://10.0.0.7:7860"
        assert settings_store.read_value(tmp_path, "no_such_setting", "fallback") == "fallback"


class TestTheModelTable:
    """The model table is stored with the settings; its file from before is read in once."""

    @staticmethod
    def _use(tmp_path, monkeypatch, file_text=None):
        from src import model_table
        old = tmp_path / "repo" / "data" / "model_table.json"
        old.parent.mkdir(parents=True)
        if file_text is not None:
            old.write_text(file_text, encoding="utf-8")
        monkeypatch.setattr(model_table, "PATH", old)
        model_table.reset_for_tests()
        model_table.use_folder(tmp_path / "Mantella")
        return model_table, old

    @staticmethod
    def _table(pilot="maker/pilot-model") -> str:
        import json
        return json.dumps({"_about": "mine", "dialogue": {"model": "maker/main-model"}, "pilot": {"model": pilot}})

    def test_a_new_install_starts_from_the_template_and_writes_no_file(self, tmp_path, monkeypatch):
        model_table, old = self._use(tmp_path, monkeypatch)
        try:
            assert model_table.ensure_exists() is True
            assert model_table.check() == [] and model_table.model_for("dialogue")
            assert not old.exists() and model_table.ensure_exists() is False
        finally:
            model_table.reset_for_tests()

    def test_the_file_from_before_is_read_in_once_and_set_aside(self, tmp_path, monkeypatch):
        model_table, old = self._use(tmp_path, monkeypatch, self._table())
        try:
            assert model_table.ensure_exists() is True
            assert model_table.model_for("pilot") == "maker/pilot-model" and model_table.raw()["_about"] == "mine"
            assert not old.exists() and old.with_name(old.name + ".imported").is_file()
            old.write_text(self._table("maker/put-back-later"), encoding="utf-8")
            assert model_table.ensure_exists() is False
            assert model_table.model_for("pilot") == "maker/pilot-model"
        finally:
            model_table.reset_for_tests()

    def test_a_save_is_used_at_once_and_kept_for_the_next_start(self, tmp_path, monkeypatch):
        import json
        model_table, _ = self._use(tmp_path, monkeypatch, self._table())
        try:
            model_table.ensure_exists()
            assert model_table.model_for("pilot") == "maker/pilot-model"
            assert model_table.save(json.loads(self._table("maker/new-pilot"))) == []
            assert model_table.model_for("pilot") == "maker/new-pilot"
            model_table.reset_for_tests()                       # the next start
            model_table.use_folder(tmp_path / "Mantella")
            assert model_table.model_for("pilot") == "maker/new-pilot"
        finally:
            model_table.reset_for_tests()

    def test_a_table_that_fails_the_check_is_not_stored(self, tmp_path, monkeypatch):
        model_table, _ = self._use(tmp_path, monkeypatch, self._table())
        try:
            model_table.ensure_exists()
            assert model_table.save({"dialogue": {"api": "OpenRouter"}}) != []
            assert model_table.model_for("dialogue") == "maker/main-model"
        finally:
            model_table.reset_for_tests()

    def test_a_folder_with_settings_from_before_the_table_was_stored(self, tmp_path, monkeypatch):
        """settings.db made by an earlier version has no place for the table yet."""
        ConfigLoader(str(tmp_path / "Mantella"))
        import sqlite3
        con = sqlite3.connect(tmp_path / "Mantella" / "settings.db")
        con.execute("DROP TABLE IF EXISTS documents")
        con.commit()
        con.close()
        model_table, old = self._use(tmp_path, monkeypatch, self._table())
        try:
            assert model_table.ensure_exists() is True
            assert model_table.model_for("pilot") == "maker/pilot-model"
            assert "omnivoice_url" in settings_store.read_all(tmp_path / "Mantella")
        finally:
            model_table.reset_for_tests()


def test_a_stored_localhost_voice_address_is_used_by_number(tmp_path):
    """Saved before the Setup page turned it into the number: every request to the name waits two seconds first."""
    first = ConfigLoader(str(tmp_path))
    _set(first, "omnivoice_url", "http://localhost:7860")
    assert ConfigLoader(str(tmp_path)).omnivoice_url == "http://127.0.0.1:7860"
