"""The Models page: the model table is edited in the browser and checked before it is stored."""
import json

import pytest

pytestmark = pytest.mark.usefixtures("an_addon_task")

from src import model_table
from src.ui.models_page import build_models_html, table_from_form

TABLE = {
    "$schema": "../schemas/model_table.schema.json",
    "_about": "notes",
    "dialogue": {"model": "maker/main-model", "api": "OpenRouter", "fallback_context_size": 8192,
                 "params": {"max_tokens": 250, "stop": ["#"]}},
    "follower": {}, "group": {}, "combat": {},
    "pilot": {"model": "maker/pilot-model"},
    "activity": {"api": "http://localhost:5001/v1", "model": "local/rp-model"},
    "summary": {"model": "maker/summary-model", "max_tokens": 1000},
    "recall": {}, "memory": {},
    "npc": {"A Companion": {"temperature": 1.2}, "Another One": {"model": "maker/their-model"}},
    "vision": {}, "function": {},
    "_version": 4,
}


def _form(table: dict) -> dict:
    """What the page's form sends for this table: every box, as text."""
    form = {}
    for task, entry in table.items():
        if task.startswith(("_", "$")) or task == "npc":
            continue
        for field, value in entry.items():
            form[f"{task}.{field}"] = json.dumps(value, indent=2) if field == "params" else str(value)
    for i, (name, settings) in enumerate(table.get("npc", {}).items()):
        form[f"npc.{i}.name"] = name
        for field, value in settings.items():
            form[f"npc.{i}.{field}"] = str(value)
    return form


@pytest.fixture
def stored(tmp_path, monkeypatch):
    path = tmp_path / "model_table.json"
    path.write_text(json.dumps(TABLE), encoding="utf-8")
    monkeypatch.setattr(model_table, "PATH", path)
    model_table.reset_for_tests()
    yield path
    model_table.reset_for_tests()


class TestTheForm:
    def test_a_table_sent_back_unchanged_is_the_same_table(self):
        table, _, faults = table_from_form(_form(TABLE), existing=TABLE)
        assert faults == [] and table == TABLE
        assert model_table.problems(table) == []

    def test_an_entry_of_a_pack_taken_out_survives_a_save(self):
        # the page shows only what is asked for now: saved without the pack, its entry was dropped, and the
        # pack's model was gone when the pack came back
        existing = {**TABLE, "story": {"model": "alt/one", "temperature": 1.1}}
        table, _, faults = table_from_form(_form(TABLE), existing=existing)
        assert faults == [] and table["story"] == {"model": "alt/one", "temperature": 1.1}
        assert model_table.problems(table) == []

    def test_a_blank_box_leaves_the_setting_out(self):
        form = _form(TABLE)
        form["pilot.model"] = "  "
        form["summary.max_tokens"] = ""
        table, _, faults = table_from_form(form, existing=TABLE)
        assert faults == [] and table["pilot"] == {} and table["summary"] == {"model": "maker/summary-model"}

    def test_numbers_are_stored_as_numbers(self):
        form = _form(TABLE)
        form.update({"group.temperature": "0.7", "group.max_tokens": "300"})
        table, _, _ = table_from_form(form, existing=TABLE)
        assert table["group"] == {"temperature": 0.7, "max_tokens": 300}

    def test_a_word_where_a_number_goes_is_named(self):
        form = _form(TABLE)
        form["group.max_tokens"] = "lots"
        _, shown, faults = table_from_form(form, existing=TABLE)
        assert faults == ["group.max_tokens: 'lots' is not a whole number"]
        assert shown["group"]["max_tokens"] == "lots"            # shown again as typed

    def test_request_settings_that_are_not_readable_are_named(self):
        form = _form(TABLE)
        form["dialogue.params"] = "{max_tokens: 250"
        _, shown, faults = table_from_form(form, existing=TABLE)
        assert len(faults) == 1 and faults[0].startswith("dialogue.params: not readable")
        assert shown["dialogue"]["params"] == "{max_tokens: 250"

    def test_a_character_is_added_changed_and_removed(self):
        form = _form(TABLE)
        form["npc.0.name"] = ""                                   # cleared name and settings: the row goes
        form["npc.0.temperature"] = ""
        form["npc.1.temperature"] = "0.4"
        form.update({"npc.2.name": "  A  New   One ", "npc.2.model": "maker/new-model"})
        table, _, faults = table_from_form(form, existing=TABLE)
        assert faults == []
        assert table["npc"] == {"Another One": {"model": "maker/their-model", "temperature": 0.4},
                                "A New One": {"model": "maker/new-model"}}

    def test_one_character_twice_and_settings_with_no_name_are_refused(self):
        form = _form(TABLE)
        form.update({"npc.2.name": "A Companion", "npc.2.model": "x/y", "npc.3.model": "x/z"})
        _, shown, faults = table_from_form(form, existing=TABLE)
        assert any("A Companion is there twice" in f for f in faults)
        assert any("row 4: settings with no character name" in f for f in faults)
        assert len(shown["npc"]) == 4                              # every typed row is shown again


class TestThePage:
    def test_it_shows_the_table(self):
        page = build_models_html(TABLE)
        assert "name='dialogue.model' value='maker/main-model'" in page
        assert "name='activity.api' value='http://localhost:5001/v1'" in page
        assert "name='npc.0.name' value='A Companion'" in page and "name='npc.0.temperature' value='1.2'" in page
        assert "&quot;stop&quot;" in page or '"stop"' in page
        assert "name='npc.3.name' value=''" in page                # empty rows for new characters

    def test_what_is_wrong_is_listed_as_text(self):
        page = build_models_html(TABLE, problems=["dialogue.model: <b>bad</b>"])
        assert "id='problems'" in page and "&lt;b&gt;bad&lt;/b&gt;" in page and "<b>bad</b>" not in page

    def test_a_value_with_a_quote_does_not_break_the_page(self):
        table = dict(TABLE, pilot={"model": "maker/it's'><script>"})
        page = build_models_html(table)
        assert "<script>" not in page


class TestStoring:
    def test_a_good_table_is_stored_and_read_back(self, stored):
        table = dict(TABLE, pilot={"model": "maker/another-pilot"})
        assert model_table.save(table) == []
        assert model_table.raw()["pilot"] == {"model": "maker/another-pilot"}
        assert model_table.model_for("pilot") == "maker/another-pilot"
        assert not stored.with_name(stored.name + ".saving").exists()

    def test_a_table_that_fails_the_check_is_not_stored(self, stored):
        before = stored.read_text(encoding="utf-8")
        faults = model_table.save(dict(TABLE, dialogue={"api": "OpenRouter"}))
        assert faults and stored.read_text(encoding="utf-8") == before


class TestTheRoutes:
    @pytest.fixture
    def client(self, default_config, stored):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui.start_ui import StartUI
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        return TestClient(app)

    def test_the_page_opens_with_the_stored_table(self, client):
        page = client.get("/models")
        assert page.status_code == 200 and "maker/main-model" in page.text and 'href="/models"' in page.text

    def test_a_change_is_stored(self, client, stored):
        form = _form(TABLE)
        form["combat.model"] = "maker/fast-model"
        reply = client.post("/models", data=form)
        assert reply.status_code == 200 and "id='saved'" in reply.text
        assert json.loads(stored.read_text(encoding="utf-8"))["combat"] == {"model": "maker/fast-model"}
        assert json.loads(stored.read_text(encoding="utf-8"))["_about"] == "notes"

    def test_a_server_address_as_the_model_is_refused_and_shown_again(self, client, stored):
        before = stored.read_text(encoding="utf-8")
        form = _form(TABLE)
        form["combat.model"] = "http://localhost:5001/v1"
        reply = client.post("/models", data=form)
        assert reply.status_code == 400 and "server address" in reply.text
        assert "name='combat.model' value='http://localhost:5001/v1'" in reply.text
        assert stored.read_text(encoding="utf-8") == before

    def test_no_main_model_is_refused(self, client, stored):
        before = stored.read_text(encoding="utf-8")
        form = _form(TABLE)
        form["dialogue.model"] = ""
        reply = client.post("/models", data=form)
        assert reply.status_code == 400 and stored.read_text(encoding="utf-8") == before
