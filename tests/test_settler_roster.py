"""The settler roster: who is at which settlement, doing what.

Sightings are recorded whenever a conversation batch carries a settlement
context - the registry entry remembers where each named settler was last
seen and their job there. The /roster page renders the registry grouped by
settlement, in VR-sized type.
"""
import json

from src.generic_npc_registry import GenericNPCRegistry


def _registry(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "registry.json"))


def _add(reg, ref_id, name):
    from src.generic_npc_registry import GenericNPCIdentity
    reg._entries[ref_id] = GenericNPCIdentity(
        ref_id=ref_id, assigned_name=name, bio="", voice_model="rand_f01",
        gender=1, race="Human", original_game_name="Settler",
        created_at="2026-01-01T00:00:00")


class TestSightings:

    def test_sighting_recorded_and_persisted(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "002DE2", "Felicia Bright")
        reg.record_sighting("002DE2", "Dalton Farm", "farmer", 481.4)
        reloaded = _registry(tmp_path)
        entry = reloaded.lookup("002DE2")
        assert entry.last_seen_settlement == "Dalton Farm"
        assert entry.last_seen_job == "farmer"
        assert entry.last_seen_game_days == 481.4

    def test_unknown_ref_is_ignored(self, tmp_path):
        reg = _registry(tmp_path)
        reg.record_sighting("BADREF", "Sanctuary", "", 1.0)  # must not raise

    def test_old_registry_files_still_load(self, tmp_path):
        # Entries written before the sighting fields existed have no such
        # keys - loading must not break (same pattern as favourite_song).
        p = tmp_path / "registry.json"
        p.write_text(json.dumps({"000001": {
            "ref_id": "000001", "assigned_name": "Old Entry", "bio": "",
            "voice_model": "rand_m01", "gender": 0, "race": "Human",
            "original_game_name": "Settler",
            "created_at": "2026-01-01T00:00:00"}}), encoding="utf-8")
        reg = GenericNPCRegistry(str(p))
        assert reg.lookup("000001").last_seen_settlement == ""

    def test_moving_settlement_updates(self, tmp_path):
        reg = _registry(tmp_path)
        _add(reg, "002DE2", "Felicia Bright")
        reg.record_sighting("002DE2", "Dalton Farm", "farmer", 481.0)
        reg.record_sighting("002DE2", "Sanctuary", "guard", 490.0)
        assert reg.lookup("002DE2").last_seen_settlement == "Sanctuary"

    def test_registry_from_a_newer_branch_is_not_nuked(self, tmp_path):
        # THE landmine: a file with a field this code does not know (exactly
        # how last_seen_* themselves were added) used to raise TypeError in
        # the strict constructor, be treated as corruption, and silently
        # re-roll every settler identity. Unknown fields must be dropped.
        p = tmp_path / "registry.json"
        p.write_text(json.dumps({"000001": {
            "ref_id": "000001", "assigned_name": "Keep Me", "bio": "",
            "voice_model": "rand_m01", "gender": 0, "race": "Human",
            "original_game_name": "Settler",
            "created_at": "2026-01-01T00:00:00",
            "some_future_field": 42}}), encoding="utf-8")
        reg = GenericNPCRegistry(str(p))
        assert reg.lookup("000001").assigned_name == "Keep Me"
        assert not (tmp_path / "registry.json.corrupt").exists()

    def test_unchanged_sighting_neither_mutates_nor_saves(self, tmp_path):
        # Sub-day repeat sightings used to advance the in-memory day without
        # saving, so the >=1.0-day write threshold compared against a value
        # that was never on disk and drift was lost on a crash.
        reg = _registry(tmp_path)
        _add(reg, "002DE2", "Felicia Bright")
        reg.record_sighting("002DE2", "Dalton Farm", "farmer", 481.0)
        reg.record_sighting("002DE2", "Dalton Farm", "farmer", 481.5)
        assert reg.lookup("002DE2").last_seen_game_days == 481.0
        reg.record_sighting("002DE2", "Dalton Farm", "farmer", 482.1)
        assert _registry(tmp_path).lookup("002DE2").last_seen_game_days == 482.1


class TestRosterPage:

    def test_grouped_by_settlement(self, tmp_path):
        from src.ui.settler_roster import build_roster_html
        reg = _registry(tmp_path)
        _add(reg, "1", "Felicia Bright")
        _add(reg, "2", "Bess Harlow")
        reg.record_sighting("1", "Dalton Farm", "farmer", 481.0)
        reg.record_sighting("2", "Sanctuary", "shopkeeper (general store)", 400.0)
        html = build_roster_html(reg.all_entries())
        assert "Dalton Farm" in html and "Sanctuary" in html
        assert "Felicia Bright" in html and "Bess Harlow" in html
        assert "farmer" in html

    def test_unsighted_settlers_summarised_not_listed(self, tmp_path):
        # 500+ registry entries have never been sighted; listing them all
        # would bury the useful part of the page.
        from src.ui.settler_roster import build_roster_html
        reg = _registry(tmp_path)
        _add(reg, "1", "Felicia Bright")
        _add(reg, "2", "Never Seen")
        reg.record_sighting("1", "Dalton Farm", "", 481.0)
        html = build_roster_html(reg.all_entries())
        assert "Never Seen" not in html
        assert "more named settler" in html  # the not-yet-sighted count line

    def test_vr_sized_type(self, tmp_path):
        from src.ui.settler_roster import build_roster_html
        assert "font-size" in build_roster_html([])
