"""Editing a settler's voice from the /roster page.

Two processes share the registry file: the UI process serves /roster and
the game process holds the registry in memory and rewrites the whole file
on every change. So the page must not edit the file itself - the next
sighting would put the old voice back. Instead it writes a small OVERRIDE
file next to the registry; the game process applies pending overrides on
its next lookup (before the conversation starts), saves, and clears them.
Works whether or not the game is running at the time of the edit.
"""
import pytest
import json

from src.generic_npc_registry import (GenericNPCIdentity, GenericNPCRegistry,
                                      read_voice_overrides, voice_overrides_path,
                                      write_voice_override)


def _registry(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "registry.json"))


def _add(reg, ref_id, name, voice="rand_f01", gender=1):
    reg._entries[ref_id] = GenericNPCIdentity(
        ref_id=ref_id, assigned_name=name, bio="", voice_model=voice,
        gender=gender, race="Human", original_game_name="Settler",
        created_at="2026-01-01T00:00:00")


POOL = {"male": ["rand_m01", "rand_m02"], "female": ["rand_f01", "rand_f02", "rand_f03"]}


class TestTheOverrideFile:

    def test_lives_next_to_the_registry(self, tmp_path):
        p = voice_overrides_path(str(tmp_path / "registry.json"))
        assert p == str(tmp_path / "generic_npc_voice_overrides.json")

    def test_write_creates_and_merges(self, tmp_path):
        reg_path = str(tmp_path / "registry.json")
        write_voice_override(reg_path, "0858C0", "rand_f07")
        write_voice_override(reg_path, "000001", "rand_m03")
        write_voice_override(reg_path, "0858C0", "rand_f09")      # latest wins
        assert read_voice_overrides(reg_path) == {"0858C0": "rand_f09", "000001": "rand_m03"}

    def test_no_file_means_no_overrides(self, tmp_path):
        assert read_voice_overrides(str(tmp_path / "registry.json")) == {}


class TestTheGameProcessAppliesThem:

    def test_an_override_changes_the_voice_and_is_persisted(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper", voice="")
        write_voice_override(reg._path, "0858C0", "rand_f07")
        applied = reg.apply_voice_overrides()
        assert applied == 1
        assert reg.lookup("0858C0").voice_model == "rand_f07"
        assert _registry(tmp_path).lookup("0858C0").voice_model == "rand_f07"

    def test_an_applied_override_is_cleared(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper")
        write_voice_override(reg._path, "0858C0", "rand_f07")
        reg.apply_voice_overrides()
        assert read_voice_overrides(reg._path) == {}

    def test_it_replaces_an_existing_voice_unlike_repair(self, tmp_path):
        # repair_voice never touches a set voice; an explicit edit must.
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper", voice="rand_f01")
        write_voice_override(reg._path, "0858C0", "rand_f02")
        reg.apply_voice_overrides()
        assert reg.lookup("0858C0").voice_model == "rand_f02"

    def test_an_override_for_an_unknown_ref_stays_pending(self, tmp_path):
        # Not registered yet (or a typo): keep it, never crash, touch nothing.
        reg = _registry(tmp_path)
        _add(reg, "000001", "Someone Else")
        write_voice_override(reg._path, "NOPE00", "rand_f02")
        assert reg.apply_voice_overrides() == 0
        assert read_voice_overrides(reg._path) == {"NOPE00": "rand_f02"}
        assert reg.lookup("000001").voice_model == "rand_f01"

    def test_no_file_is_a_cheap_no_op(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "000001", "Someone")
        assert reg.apply_voice_overrides() == 0

    def test_a_corrupt_override_file_is_ignored_not_fatal(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "000001", "Someone")
        open(voice_overrides_path(reg._path), "w").write("{not json")
        assert reg.apply_voice_overrides() == 0

    def test_the_lookup_path_applies_overrides_first(self, default_config, tmp_path):
        # The game process hook: load_external_character_info applies pending
        # overrides before it looks the settler up, so the edit takes effect
        # at the very next conversation.
        import inspect
        from src.games import fallout4
        src = inspect.getsource(fallout4.Fallout4.load_external_character_info)
        assert ".apply_voice_overrides(" in src
        assert src.index(".apply_voice_overrides(") < src.index(".lookup(ref_id)")


class TestTheRosterPage:

    def _html(self, reg, **kw):
        from src.ui.settler_roster import build_roster_html
        return build_roster_html(reg.all_entries(), **kw)

    @staticmethod
    def _voice_box(html: str, row: str) -> dict:
        """The voice drop-down of one settler's row (row: the page from their name to the next settler's)."""
        import re
        from tests.picker_markup import read_picker
        return read_picker(html, re.search(r"id='(voice-\d+)' role='combobox'", row).group(1))

    def test_each_sighted_row_has_a_voice_dropdown_for_its_gender(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper", voice="rand_f01", gender=1)
        _add(reg, "000002", "Bob Guy", voice="rand_m02", gender=0)
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        reg.record_sighting("000002", "Nakano Residence", "guard", 512.0)
        html = self._html(reg, voice_pool=POOL)
        betty = html[html.index("Betty Hooper"):html.index("Bob Guy")]
        bob = html[html.index("Bob Guy"):]
        from tests.picker_markup import choices
        assert 'name="ref_id" value="0858C0"' in betty
        hers, his = self._voice_box(html, betty), self._voice_box(html, bob)
        # sent as "voice", as the <select> of that name was; the voice they have is the one picked
        assert hers["name"] == "voice" and hers["value"] == "rand_f01" and hers["shown"] == "rand_f01"
        assert [v for v, _ in choices(hers)] == ["rand_f01", "rand_f02", "rand_f03"]
        assert his["value"] == "rand_m02" and [v for v, _ in choices(his)] == ["rand_m01", "rand_m02"]
        # the choices of a gender are in the page once, however many settlers pick from them
        assert html.count("<script type='application/json' id='voices-female'>") == 1
        assert "aria-label='Voice of Betty Hooper'" in betty and "<select" not in html

    def test_the_form_posts_to_the_voice_route(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        html = self._html(reg, voice_pool=POOL)
        assert 'action="/roster/voice"' in html and 'method="post"' in html

    def test_a_blank_voice_offers_the_dropdown_too(self, tmp_path):
        # the original problem: blank Voice cell, nothing to replace.
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper", voice="")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        html = self._html(reg, voice_pool=POOL)
        box = self._voice_box(html, html[html.index("Betty Hooper"):])
        assert box["value"] == "" and "rand_f02" in [v for group in box["groups"] for v, _ in group[1]]
        assert "placeholder='none'" in html

    def test_a_pending_override_is_shown_as_such(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper", voice="rand_f01")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        html = self._html(reg, voice_pool=POOL, pending={"0858C0": "rand_f03"})
        assert "<span class='pending' role='status'>Saved. They speak with it from their next conversation.</span>" in html
        assert self._voice_box(html, html[html.index("Betty Hooper"):])["value"] == "rand_f03"

    def test_without_a_pool_the_page_is_read_only_as_before(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        html = self._html(reg)
        assert "role='combobox'" not in html and 'class="voice-form"' not in html and "rand_f01" in html


class TestSavingDoesNotReloadThePage:

    def test_the_page_submits_in_the_background(self, tmp_path):
        # The form posts via fetch and updates its own row; the plain form
        # submit (redirect) remains the fallback without JavaScript.
        reg = _registry(tmp_path)
        _add(reg, "0858C0", "Betty Hooper")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        from src.ui.settler_roster import build_roster_html
        html = build_roster_html(reg.all_entries(), voice_pool=POOL)
        assert "fetch(" in html and "preventDefault" in html
        assert "/roster/voice" in html

    def test_a_background_post_gets_json_not_a_redirect(self, default_config, tmp_path):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui.start_ui import StartUI
        default_config.save_folder = str(tmp_path)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        r = TestClient(app).post("/roster/voice", data={"ref_id": "0858C0", "voice": "rand_f07"},
                                 headers={"Accept": "application/json"}, follow_redirects=False)
        assert r.status_code == 200
        assert r.json() == {"ok": True, "ref_id": "0858C0", "voice": "rand_f07"}
        assert read_voice_overrides(str(tmp_path / "generic_npc_registry.json")) == {"0858C0": "rand_f07"}


class TestTheRoute:

    def test_post_writes_the_override_and_redirects_back(self, default_config, tmp_path):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui.start_ui import StartUI
        default_config.save_folder = str(tmp_path)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        client = TestClient(app)
        r = client.post("/roster/voice", data={"ref_id": "0858C0", "voice": "rand_f07"},
                        follow_redirects=False)
        assert r.status_code in (302, 303) and r.headers["location"].startswith("/roster")
        assert json.loads(open(tmp_path / "generic_npc_voice_overrides.json", encoding="utf-8").read()) \
            == {"0858C0": "rand_f07"}

    @pytest.mark.private_files
    def test_the_page_serves_the_dropdowns_from_the_manifest(self, default_config, tmp_path):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui.start_ui import StartUI
        default_config.save_folder = str(tmp_path)
        reg = GenericNPCRegistry(str(tmp_path / "generic_npc_registry.json"))
        _add(reg, "0858C0", "Betty Hooper", voice="")
        reg.record_sighting("0858C0", "Nakano Residence", "shopkeeper", 512.0)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        html = TestClient(app).get("/roster").text
        from tests.picker_markup import choices, read_picker
        assert "rand_f01" in [v for v, _ in choices(read_picker(html, "voice-1"))]
