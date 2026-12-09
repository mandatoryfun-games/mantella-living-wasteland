"""Server half of Rebuild Bundle A: add-on quest ids, the
stay-put action, Atomic Radio, the one-eye crop, and the join flag."""
import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from src.wiki.addon_plugins import (BASE_PLUGIN, format_id_for_game, hex_for,
                                    parse_formid_field, plugin_from_edid,
                                    plugin_from_games, plugin_from_header,
                                    split_id_field)

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- add-on ids
def test_the_wiki_template_becomes_a_six_digit_id():
    assert parse_formid_field("{{DLC ID|027704}}") == [("027704", True)]
    assert parse_formid_field("{{DLC ID|000806") == [("000806", True)]   # as stored, truncated
    assert parse_formid_field("{{ID|000edcef}}") == [("000EDCEF", False)]
    assert parse_formid_field("000EDCEF") == [("000EDCEF", False)]


def test_creation_club_and_junk_yield_nothing():
    assert parse_formid_field("{{CC ID|872") == []
    assert parse_formid_field("N/A") == []
    assert parse_formid_field("") == []
    # Fallout 3 ids listed on a character shared across games: not ours.
    assert parse_formid_field("0300ec <small>([[Growing Up Fast]])</small><br />01ce2a") == []


def test_rogue_robot_style_fields_split_into_every_id():
    raw = ("{{DLC ID|003e8a (Assault01)<br />{{DLC ID|00af4d (Assault02)<br />"
           "{{DLC ID|00af50 (Assault03_Min)")
    assert parse_formid_field(raw) == [("003E8A", True), ("00AF4D", True), ("00AF50", True)]


def test_plugin_hints():
    assert plugin_from_games("FO4NW") == "DLCNukaWorld.esm"
    assert plugin_from_games("FO4FH, FOS, FOSO") == "DLCCoast.esm"
    assert plugin_from_games("FO4") is None
    assert plugin_from_edid("DLC04RaiderKickout") == "DLCNukaWorld.esm"
    assert plugin_from_edid("MQ101") is None
    assert plugin_from_header("! colspan=7|''Far Harbor''") == "DLCCoast.esm"
    assert plugin_from_header("! colspan=7|Main quests") is None


def test_wire_format_round_trips():
    assert format_id_for_game("027704", "DLCNukaWorld.esm") == "161540@DLCNukaWorld.esm"
    assert format_id_for_game("000EDCEF", BASE_PLUGIN) == "974063"
    assert split_id_field("161540@DLCNukaWorld.esm") == ("161540", "DLCNukaWorld.esm")
    assert split_id_field("974063") == ("974063", None)
    assert hex_for("161540", "DLCNukaWorld.esm") == "027704"
    assert hex_for("974063", None) == "000EDCEF"


def test_quest_trigger_keeps_the_plugin():
    from src.quest_trigger import parse_running_quests
    quests = parse_running_quests(
        "974063:Reunions:400|161540@DLCNukaWorld.esm:Open Season:20|974063:Reunions:400")
    assert [(q["formid_decimal"], q.get("plugin", "")) for q in quests] == [
        ("974063", ""), ("161540", "DLCNukaWorld.esm")]


# ---------------------------------------------------------------- migration
def _tiny_db(path: Path) -> None:
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.execute("CREATE TABLE quests (id INTEGER PRIMARY KEY, formid TEXT, edid TEXT, title TEXT, "
                "quest_type TEXT, location TEXT, wiki_content TEXT)")
    cur.execute("CREATE TABLE characters (id INTEGER PRIMARY KEY, name TEXT, formid TEXT, race TEXT, "
                "gender TEXT, role TEXT, location TEXT, affiliation TEXT, wiki_content TEXT)")
    cur.executemany("INSERT INTO quests (formid, edid, title, wiki_content) VALUES (?,?,?,?)", [
        ("000EDCEF", "MQ203", "Reunions", "{{Infobox quest\n|games=FO4\n}}"),
        ("{{DLC ID|027704", "DLC04RaiderKickout", "Open Season", "{{Infobox quest\n|games=FO4NW\n}}"),
        ("{{DLC ID|003e8a (A1)<br />{{DLC ID|00af4d (A2)", "DLC01MQPostQuestRadiant", "Rogue Robot",
         "{{Infobox quest\n|games=FO4AUT\n}}"),
        ("{{CC ID|872", "ccBGSFO4044", "Giddyup!", "{{Infobox quest\n|games=FO4\n}}"),
    ])
    cur.executemany("INSERT INTO characters (name, formid, wiki_content) VALUES (?,?,?)", [
        ("Porter Gage", "{{DLC ID|00881d", "{{Infobox character\n|games       =FO4NW\n}}"),
        ("Piper Wright", "0002F1F8", "{{Infobox character\n|games=FO4\n}}"),
    ])
    con.commit()
    con.close()


def test_migration_repairs_addon_rows_and_splits_multi_ids(tmp_path):
    from src.wiki.fix_addon_ids import migrate
    db = tmp_path / "wiki.db"
    _tiny_db(db)
    stats = migrate(db, backup=False)
    con = sqlite3.connect(db)
    rows = con.execute("SELECT title, formid, plugin FROM quests ORDER BY id").fetchall()
    assert ("Reunions", "000EDCEF", "Fallout4.esm") in rows
    assert ("Open Season", "027704", "DLCNukaWorld.esm") in rows
    assert ("Rogue Robot", "003E8A", "DLCRobot.esm") in rows
    assert ("Rogue Robot", "00AF4D", "DLCRobot.esm") in rows          # the split row
    assert ("Giddyup!", "{{CC ID|872", "") in rows                     # left alone
    chars = con.execute("SELECT name, formid, plugin FROM characters ORDER BY id").fetchall()
    assert chars == [("Porter Gage", "00881D", "DLCNukaWorld.esm"), ("Piper Wright", "0002F1F8", "Fallout4.esm")]
    assert stats["split_rows"] == 1 and stats["addon"] == 3
    # Idempotent: a second pass changes nothing more.
    again = migrate(db, backup=False)
    assert again["split_rows"] == 0


def test_wiki_db_hands_papyrus_ids_with_plugins(tmp_path):
    from src.wiki.fix_addon_ids import migrate
    from src.wiki.wiki_db import WikiDB
    db = tmp_path / "wiki.db"
    _tiny_db(db)
    migrate(db, backup=False)
    wiki = WikiDB(db)
    ids, plugins = wiki.get_all_quest_ids_with_plugins()
    pairs = set(zip(ids, plugins))
    assert (0x000EDCEF, "Fallout4.esm") in pairs
    assert (0x027704, "DLCNukaWorld.esm") in pairs
    assert (0x003E8A, "DLCRobot.esm") in pairs and (0x00AF4D, "DLCRobot.esm") in pairs
    assert wiki.get_all_quest_formids_decimal() == [0x000EDCEF]      # base game only
    assert wiki.get_quest_by_formid("027704", "DLCNukaWorld.esm")["title"] == "Open Season"


def test_the_overview_page_mapping_carries_the_plugin():
    from src.wiki.quest_lookup import QuestNPCMapper

    class FakeDB:
        def get_quests_overview_page(self):
            return (
                "{| class=\"wikitable\"\n|-\n! colspan=7|Main quests\n|-\n"
                "| icon\n| [[Reunions]]\n| loc\n| [[Nick Valentine]]\n| xp\n| {{ID|000edcef}}\n| MQ203\n"
                "|-\n! colspan=7|Add-on quests\n|-\n! colspan=7|''Nuka-World''\n|-\n"
                "| icon\n| [[Open Season]]\n| loc\n| [[Porter Gage]]\n| xp\n| {{DLC ID|027704}}\n| DLC04RaiderKickout\n"
                "|}\n")

    mapper = QuestNPCMapper(FakeDB())
    assert mapper.get_quests_for_npc("Nick Valentine") == ["974063"]
    assert mapper.get_quests_for_npc("Porter Gage") == ["161540@DLCNukaWorld.esm"]


# ---------------------------------------------------------------- stay put
def test_the_stay_put_action_is_the_summons_counterpart():
    stay = json.loads((ROOT / "data/actions/stay.json").read_text(encoding="utf-8"))
    summon = json.loads((ROOT / "data/actions/summon.json").read_text(encoding="utf-8"))
    assert stay["identifier"] == "mantella_npc_stay" and stay["key"] == "StayPut"
    for flag in ("allowed_games", "one-on-one", "multi-npc", "radiant", "always_offer"):
        assert stay[flag] == summon[flag]
    assert "OVER THE RADIO" in stay["prompt"] and "{key}" in stay["prompt"]
    from src.http.communication_constants import communication_constants as c
    assert c.ACTION_NPC_STAY == "mantella_npc_stay"


# ---------------------------------------------------------------- Atomic Radio
def test_atomic_radio_is_named_without_a_track():
    from src.radio_context import describe_radio
    text = describe_radio("station:atomicradio|dist:60")
    assert "Atomic Radio" in text
    assert "track on right now" not in text


# ---------------------------------------------------------------- one-eye crop
def test_a_stereo_capture_is_cut_to_the_left_eye():
    from src.image.image_manager import ImageManager
    stereo = np.zeros((3264, 6144, 3), dtype=np.uint8)
    eye = ImageManager._one_eye(stereo)
    h, w = eye.shape[:2]
    assert (h, w) == (int(3264 * 0.70) - int(3264 * 0.06), int(3072 * 0.87) - int(3072 * 0.13))
    flat = np.zeros((1080, 1920, 3), dtype=np.uint8)      # 16:9 is 1.78, not a pair
    assert ImageManager._one_eye(flat) is flat
    other_headset = np.zeros((2040, 4000, 3), dtype=np.uint8)   # 1.96: a pair
    assert ImageManager._one_eye(other_headset).shape[1] < 2000


# ---------------------------------------------------------------- join flag
def test_the_player_joined_flag_fires_once():
    from src.conversation.conversation import Conversation
    conv = object.__new__(Conversation)
    assert conv.consume_player_joined() is False
    conv._player_joined_pending = True
    assert conv.consume_player_joined() is True
    assert conv.consume_player_joined() is False


def test_is_vision_request_is_shared():
    from src.conversation.conversation import is_vision_request
    assert is_vision_request("Hey Cait, look at this.")
    assert not is_vision_request("Do what you see fit.")
