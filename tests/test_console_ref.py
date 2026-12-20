"""The full in-game reference of a settler: kept in the registry, shown on the roster details page."""
import json

from src.generic_npc_registry import GenericNPCRegistry
from src.ui.settler_roster import build_settler_html

POOL = {"male": ["rand_m01"], "female": ["rand_f01"]}


def test_console_ref_saved_and_shown(tmp_path):
    path = tmp_path / "generic_npc_registry.json"
    reg = GenericNPCRegistry(str(path))
    reg.register("00D157", 1, "Human", "Settler", POOL)
    reg.record_console_ref("00D157", "5600D157")
    assert json.loads(path.read_text("utf-8"))["00D157"]["console_ref_id"] == "5600D157"

    again = GenericNPCRegistry(str(path)).lookup("00D157")
    assert again.console_ref_id == "5600D157"
    page = build_settler_html(again, {})
    assert "5600D157" in page and "prid 5600D157" in page


def test_unknown_settler_and_blank_ref_ignored(tmp_path):
    path = tmp_path / "generic_npc_registry.json"
    reg = GenericNPCRegistry(str(path))
    reg.record_console_ref("ABCDEF", "01ABCDEF")      # not registered: nothing to note
    reg.register("00D157", 0, "Human", "Settler", POOL)
    reg.record_console_ref("00D157", "")
    entry = reg.lookup("00D157")
    assert entry.console_ref_id == ""
    assert "shown after their next conversation" in build_settler_html(entry, {})
