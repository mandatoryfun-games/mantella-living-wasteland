"""Each playthrough has its own settlers.

The registry of named settlers is one file, and an entry used to be found by the in-game reference id
alone. A new game met the main game's people: the game's own placed settlers have the same id in every
playthrough (same name, bio and voice, rand_ voices included), and a mod's id changes owner when the
load order changes (a stranger got someone else's name, even another gender). The first playthrough
("default") keeps its entries where they always were; any other world's are kept apart.
"""
import json
import types

import pytest

from src.config.definitions.tts_definitions import TTSEnum
from src.games.fallout4 import Fallout4
from src.generic_npc_registry import GenericNPCRegistry
from src.tts.omnivoice import Omnivoice

POOL = {"male": ["maleboston", "maleold"], "female": ["femaleboston", "femaleold"]}
OLD_POOL = {"male": ["rand_m01"], "female": ["rand_f01"]}


def _reg(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "generic_npc_registry.json"))


class TestTheRegistry:

    def test_the_main_games_settler_is_not_met_in_a_new_game(self, tmp_path):
        reg = _reg(tmp_path)
        reg.register("0A1B2C", 1, "Human", "Settler", OLD_POOL)
        reg.set_world("abc123")
        assert reg.lookup("0A1B2C") is None

    def test_each_world_keeps_its_own_person_under_the_same_ref(self, tmp_path):
        reg = _reg(tmp_path)
        old = reg.register("0A1B2C", 1, "Human", "Settler", OLD_POOL)
        old_name, old_bio = old.assigned_name, old.bio
        reg.set_world("abc123")
        new = reg.register("0A1B2C", 1, "Human", "Settler", POOL)
        assert new.voice_model in POOL["female"]
        reg.set_world("default")
        back = reg.lookup("0A1B2C")
        assert (back.assigned_name, back.bio, back.voice_model) == (old_name, old_bio, "rand_f01")
        reg.set_world("abc123")
        assert reg.lookup("0A1B2C").voice_model == new.voice_model

    def test_the_main_games_entries_stay_where_they_were_on_disk(self, tmp_path):
        reg = _reg(tmp_path)
        reg.register("0A1B2C", 1, "Human", "Settler", OLD_POOL)
        reg.set_world("abc123")
        reg.register("0A1B2C", 1, "Human", "Settler", POOL)
        raw = json.loads((tmp_path / "generic_npc_registry.json").read_text(encoding="utf-8"))
        assert set(raw) == {"0A1B2C", "0A1B2C@abc123"}
        # the entry keeps the bare id: incoming calls dial settlers by it
        assert raw["0A1B2C@abc123"]["ref_id"] == "0A1B2C"
        reloaded = _reg(tmp_path)
        assert reloaded.lookup("0A1B2C").voice_model == "rand_f01"

    def test_a_world_id_matches_in_any_casing(self, tmp_path):
        reg = _reg(tmp_path)
        reg.set_world("ABC123")
        e = reg.register("0A1B2C", 0, "Human", "Settler", POOL)
        reg.set_world("abc123")
        assert reg.lookup("0A1B2C") is e

    def test_only_the_world_being_played_is_listed(self, tmp_path):
        reg = _reg(tmp_path)
        reg.register("000001", 0, "Human", "Settler", OLD_POOL)
        reg.set_world("abc123")
        reg.register("000002", 1, "Human", "Settler", POOL)
        assert [e.ref_id for e in reg.all_entries()] == ["000002"]
        reg.set_world("default")
        assert [e.ref_id for e in reg.all_entries()] == ["000001"]

    def test_a_sighting_moves_only_that_worlds_settler(self, tmp_path):
        reg = _reg(tmp_path)
        reg.register("0A1B2C", 0, "Human", "Settler", OLD_POOL)
        reg.record_sighting("0A1B2C", "Sanctuary Hills", "farmer", 300.0, world_id="default")
        reg.set_world("abc123")
        reg.register("0A1B2C", 0, "Human", "Settler", POOL)
        reg.record_sighting("0A1B2C", "Red Rocket", "guard", 2.0, world_id="abc123")
        reg.set_world("default")
        assert reg.lookup("0A1B2C").last_seen_settlement == "Sanctuary Hills"

    def test_a_new_game_hands_out_voices_by_its_own_settlers(self, tmp_path):
        # least-used first counted the main game's hundreds of settlers: a new game's first
        # settlers all got the voices the main game happened to use least
        reg = _reg(tmp_path)
        for i in range(6):
            e = reg.register(f"00000{i}", 0, "Human", "Settler", {"male": ["maleboston"], "female": []})
            assert e.voice_model == "maleboston"
        reg.set_world("abc123")
        voices = {reg.register(f"10000{i}", 0, "Human", "Settler", POOL).voice_model for i in range(2)}
        assert voices == {"maleboston", "maleold"}


@pytest.fixture
def game(default_config, monkeypatch, tmp_path):
    default_config.tts_service = TTSEnum.OMNIVOICE
    default_config.save_folder = str(tmp_path)
    monkeypatch.setattr(Omnivoice, "_load_manifest",
                        staticmethod(lambda: {"maleboston", "maleold", "femaleboston", "rand_m01"}))
    g = Fallout4(default_config)
    g._ensure_voice_pool()
    return g


def _talk_to(game, ref_id):
    return game.load_external_character_info("00000001", "Settler", "[Race <HumanRace (00013746)>]",
                                             0, "[VoiceType <MaleRough (00023323)>]", ref_id=ref_id)


class TestANewGame:

    def test_a_placed_settler_is_a_new_person_with_a_pool_voice(self, game):
        reg = game._generic_npc_registry
        old = reg.register("0A1B2C", 0, "Human", "Settler", OLD_POOL)
        game.set_world("abc123")
        info = _talk_to(game, "0A1B2C")
        new = reg.lookup("0A1B2C")
        assert new is not old and new.voice_model in ("maleboston", "maleold")
        assert info.name == new.assigned_name
        game.set_world("default")
        assert _talk_to(game, "0A1B2C").name == old.assigned_name

    def test_a_settlers_edited_bio_stays_in_its_own_world(self, game):
        from src import settler_texts
        reg = game._generic_npc_registry
        reg.register("0A1B2C", 0, "Human", "Settler", OLD_POOL)
        settler_texts.set_bio(game._settler_db, "0A1B2C", "Runs the still behind the Red Rocket.", by="ui")
        game.set_world("abc123")
        assert "Runs the still" not in _talk_to(game, "0A1B2C").bio
        game.set_world("default")
        assert "Runs the still" in _talk_to(game, "0A1B2C").bio


class TestTheServerPassesTheWorldOn:

    def test_an_idle_check_from_another_save_switches_the_settlers(self, tmp_path):
        from src.http.communication_constants import communication_constants as cc
        from src.game_manager import GameStateManager
        told = []
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__game = types.SimpleNamespace(set_world=told.append)
        gm._GameStateManager__last_world_id = "default"
        gm._GameStateManager__talk = None
        gm._GameStateManager__config = types.SimpleNamespace(save_folder=str(tmp_path))
        world, day = gm._loaded_world_and_day({cc.KEY_STARTCONVERSATION_WORLDID: "AbC123",
                                               "mantella_game_days": 12.5}, "Load check")
        assert (world, told) == ("abc123", ["abc123"])


class TestTheRosterPage:

    def _client(self, default_config, tmp_path, register):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui import viewed_world
        from src.ui.start_ui import StartUI
        viewed_world._chosen.clear()
        default_config.save_folder = str(tmp_path)
        (tmp_path / "worlds.json").write_text(json.dumps({"worlds": register}), encoding="utf-8")
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        return TestClient(app)

    def _two_worlds(self, tmp_path):
        reg = _reg(tmp_path)
        a = reg.register("0A1B2C", 0, "Human", "Settler", OLD_POOL)
        reg.record_sighting("0A1B2C", "Sanctuary Hills", "farmer", 300.0, world_id="default")
        reg.set_world("abc123")
        b = reg.register("0A1B2C", 0, "Human", "Settler", POOL)
        reg.record_sighting("0A1B2C", "Red Rocket", "guard", 2.0, world_id="abc123")
        return a, b

    def test_it_shows_the_playthrough_played_last_and_the_bar_switches(self, default_config, tmp_path):
        a, b = self._two_worlds(tmp_path)
        client = self._client(default_config, tmp_path, {
            "default": {"player": "Sebastian", "last_used": 100.0},
            "abc123": {"last_used": 200.0}})
        page = client.get("/roster").text
        assert b.assigned_name in page and a.assigned_name not in page
        assert "/world/default?back=" in page
        other = client.get("/world/default?back=/roster").text
        assert a.assigned_name in other and b.assigned_name not in other

    def test_a_new_game_with_no_settlers_yet_does_not_show_the_old_one(self, default_config, tmp_path):
        reg = _reg(tmp_path)
        a = reg.register("0A1B2C", 0, "Human", "Settler", OLD_POOL)
        reg.record_sighting("0A1B2C", "Sanctuary Hills", "farmer", 300.0, world_id="default")
        client = self._client(default_config, tmp_path, {
            "default": {"last_used": 100.0}, "abc123": {"last_used": 200.0}})
        assert a.assigned_name not in client.get("/roster").text

    def test_playing_another_save_takes_the_pages_back_to_it(self, default_config, tmp_path):
        a, b = self._two_worlds(tmp_path)
        client = self._client(default_config, tmp_path, {
            "default": {"last_used": 100.0}, "abc123": {"last_used": 200.0}})
        client.get("/world/default?back=/roster")
        (tmp_path / "worlds.json").write_text(json.dumps({"worlds": {
            "default": {"last_used": 300.0}, "abc123": {"last_used": 200.0}}}), encoding="utf-8")
        assert a.assigned_name in client.get("/roster").text
        (tmp_path / "worlds.json").write_text(json.dumps({"worlds": {
            "default": {"last_used": 300.0}, "abc123": {"last_used": 400.0}}}), encoding="utf-8")
        assert b.assigned_name in client.get("/roster").text

    def test_a_settler_of_a_new_game_opens_and_saves_its_own_texts(self, default_config, tmp_path):
        from src import settler_texts
        a, b = self._two_worlds(tmp_path)
        client = self._client(default_config, tmp_path, {"abc123": {"last_used": 200.0}})
        assert "/roster/settler/0A1B2C@abc123" in client.get("/roster").text
        r = client.post("/roster/settler/0A1B2C@abc123", data={"bio": "Keeps bees.", "profile": ""},
                        follow_redirects=False)
        assert r.status_code == 303
        db = settler_texts.db_path_for(str(tmp_path))
        assert settler_texts.get(db, "0A1B2C@abc123")["bio"] == "Keeps bees."
        assert settler_texts.get(db, "0A1B2C")["bio"] == ""

    def test_the_contacts_page_is_that_playthroughs_book_and_block_list(self, default_config, tmp_path):
        from src.incoming_calls import load_blocked
        (tmp_path / "radio_contacts.json").write_text(json.dumps({"Piper": {"name": "Piper"}}), encoding="utf-8")
        client = self._client(default_config, tmp_path, {
            "default": {"last_used": 100.0}, "abc123": {"last_used": 200.0}})
        assert "Piper" not in client.get("/contacts").text
        client.post("/contacts/block", data={"name": "Cait", "blocked": "1"}, follow_redirects=False)
        assert load_blocked(str(tmp_path), "abc123") == {"Cait"} and load_blocked(str(tmp_path)) == set()

    def test_the_singers_page_lists_that_playthroughs_holders(self, tmp_path):
        from src.ui.singers_page import read_holders
        f = tmp_path / "singers_state.json"
        f.write_text(json.dumps({"0A1B2C": {"pack": "elvis", "before": {"assigned_name": "Old"}},
                                 "0B@abc123": {"pack": "elvis", "before": {"assigned_name": "New"}}}), encoding="utf-8")
        assert [n for n, _ in read_holders(f, "abc123")["elvis"]] == ["New"]
        assert [n for n, _ in read_holders(f, "default")["elvis"]] == ["Old"]


class TestThePlaythroughDropdown:

    def test_every_page_has_it_with_the_shown_one_selected_and_no_ids(self, default_config, tmp_path):
        client = TestTheRosterPage()._client(default_config, tmp_path, {
            "default": {"player": "Sebastian", "created": 1000.0, "last_used": 100.0},
            "24952d6fcc77": {"player": "Nate", "created": 2000.0, "last_used": 200.0}})
        from tests.picker_markup import choices, read_picker
        page = client.get("/roster").text
        switcher = read_picker(page, "mt-world")
        shown = [label for _, label in choices(switcher)]
        assert len(shown) == 2 and shown[0].startswith("Sebastian - started") or shown[1].startswith("Sebastian - started")
        assert any(label.startswith("Nate - started") for label in shown) and not any("24952d6f" in label for label in shown)
        # the one being shown is the one picked, and picking another opens its address
        assert switcher["value"] == "/world/24952d6fcc77?back=%2Froster" and switcher["shown"].startswith("Nate - started")
        assert switcher["flags"] == {"navigate"} and '<label class="mt-nav-label" for="mt-world">Playthrough</label>' in page
        assert read_picker(client.get("/contacts").text, "mt-world")["value"] == "/world/24952d6fcc77?back=%2Fcontacts"

    def test_it_goes_back_to_the_page_it_was_used_on(self, default_config, tmp_path):
        client = TestTheRosterPage()._client(default_config, tmp_path, {
            "default": {"last_used": 100.0}, "abc123": {"last_used": 200.0}})
        assert "back=%2Fmemory" in client.get("/memory").text
        r = client.get("/world/default?back=%2Fmemory", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/memory"

    def test_it_never_sends_anyone_off_the_site(self, default_config, tmp_path):
        client = TestTheRosterPage()._client(default_config, tmp_path, {"default": {"last_used": 100.0}})
        r = client.get("/world/default?back=//evil.example", follow_redirects=False)
        assert r.headers["location"] == "/roster"

    def test_a_playthrough_gets_its_players_name_once_known(self, tmp_path):
        from src import worlds
        from src.game_manager import GameStateManager
        worlds.resolve(str(tmp_path), "abc123")
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__last_world_id = "abc123"
        gm._GameStateManager__config = types.SimpleNamespace(save_folder=str(tmp_path))
        gm._note_player_name(types.SimpleNamespace(name="Nate"))
        assert dict(worlds.played(str(tmp_path)))["abc123"]["player"] == "Nate"


class TestTheMemoryAndBoardPages:

    def test_memory_links_show_one_playthrough(self, tmp_path):
        from src.remember.graph import MemoryGraph
        from src.ui.memory_page import build_memory_entity, build_memory_index
        db = tmp_path / "memory_graph.db"
        g = MemoryGraph(db)
        g._conn.commit()
        g.close()
        import sqlite3
        c = sqlite3.connect(db)
        c.execute("delete from entity")
        c.execute("insert into entity (id, world_id, kind, name, norm, role, source, created_at) values (1,'default','person','Old Hand','old hand','named','t',1)")
        c.execute("insert into entity (id, world_id, kind, name, norm, role, source, created_at) values (2,'abc123','person','New Hand','new hand','named','t',1)")
        c.execute("insert into fact (id, world_id, subject_id, predicate, value, valid_from_day, importance, recorded_at) "
                  "values (1,'default',1,'fought','x',1,5,1)")
        c.execute("insert into fact (id, world_id, subject_id, predicate, value, valid_from_day, importance, recorded_at) "
                  "values (2,'abc123',2,'fought','y',1,5,1)")
        c.commit()
        c.close()
        page = build_memory_index(db, world="abc123")
        assert "New Hand" in page and "Old Hand" not in page
        assert "New Hand" not in build_memory_entity(db, None, 2, world="default")

    def test_the_settlement_board_shows_one_playthrough(self, tmp_path):
        import sqlite3
        from src.ui.settlement_board import _build_board_html, _get_npc_list, _list_editable_records
        db = tmp_path / "conversations.db"
        c = sqlite3.connect(db)
        c.execute("create table summaries (id integer primary key, world_id text, npc_name text, npc_ref_id text, "
                  "content text, from_ts real, to_ts real, created_at real)")
        c.execute("insert into summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at) "
                  "values ('default','Old Hand','1','the old war',1,2,3)")
        c.execute("insert into summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at) "
                  "values ('abc123','New Hand','2','a new day',1,2,3)")
        c.commit()
        c.close()
        assert _get_npc_list(db, "abc123") == ["New Hand"]
        html = _build_board_html(db, world="abc123")
        assert "a new day" in html and "the old war" not in html
        assert _list_editable_records(db, "Old Hand", "abc123") == []


class TestWhatNpcsAreTold:
    """The main game's finished missions were told to a new game's settlers as common knowledge."""

    def test_a_new_game_starts_with_none_of_the_main_games_events(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        snap = QuestSnapshot(str(tmp_path / "quest_snapshot.json"))
        snap.report_completed_milestones(["123456"])
        snap.update_running_quests([{"name": "When Freedom Calls"}])
        snap.set_world("abc123")
        assert snap.get_completed_milestones() == set() and snap.get_running_quests() == []
        snap.report_completed_milestones(["654321"])
        snap.set_world("default")
        assert snap.get_completed_milestones() == {"123456"}
        snap.set_world("abc123")
        assert snap.get_completed_milestones() == {"654321"}

    def test_the_game_switches_them_with_the_settlers(self, game, tmp_path):
        from src.quest_snapshot import get_quest_snapshot
        get_quest_snapshot().report_completed_milestones(["123456"])
        game.set_world("abc123")
        assert get_quest_snapshot().get_completed_milestones() == set()
        game.set_world("default")
        assert get_quest_snapshot().get_completed_milestones() == {"123456"}

    def test_a_contact_met_in_another_game_is_not_in_this_ones_book(self, tmp_path):
        from src.radio_contacts import RadioContacts
        book = RadioContacts(tmp_path / "radio_contacts.json")
        book.observe("Piper", True, False, "npcfpiper", 1, "002F1F", bio="main game bio")
        book.set_world("abc123")
        assert book.get("Piper") is None
        book.observe("Piper", True, False, "npcfpiper", 1, "002F1F", bio="new game bio")
        book.set_world("default")
        assert book.get("Piper")["bio"] == "main game bio"
        assert RadioContacts(tmp_path / "radio_contacts.abc123.json").get("Piper")["bio"] == "new game bio"

    def test_loading_a_save_tells_the_pages_with_nobody_spoken_to(self, tmp_path):
        from src import worlds
        from src.http.communication_constants import communication_constants as cc
        from src.game_manager import GameStateManager
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__game = types.SimpleNamespace(set_world=lambda w: None)
        gm._GameStateManager__last_world_id = "default"
        gm._GameStateManager__talk = None
        gm._GameStateManager__config = types.SimpleNamespace(save_folder=str(tmp_path))
        gm._loaded_world_and_day({cc.KEY_STARTCONVERSATION_WORLDID: "AbC123", "mantella_game_days": 12.5}, "Load check")
        assert worlds.current(str(tmp_path)) == "abc123"


class TestBarSingers:
    """The acts are dealt per playthrough: a new game's singers get the acts the main game's singers
    hold, and loading one save never gives back another's acts (the singer of the main game kept the
    act's voice and an act line in their bio, with nobody holding the act)."""

    def _setup(self, tmp_path):
        import random
        from tests.test_bar_singers import make_pack, make_magnolia, SONGLINES
        from src.bar_singers import BarSingers
        reg = _reg(tmp_path)
        root = tmp_path / "singers"
        make_pack(root, "elvis", "M", "Elvis Presley", ["Blue Hawaii"])
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES,
                        rng=random.Random(1), fallback_root=make_magnolia(tmp_path))
        return reg, bs

    def test_a_new_games_singer_gets_an_act_the_main_game_holds(self, tmp_path):
        reg, bs = self._setup(tmp_path)
        reg.register("0A0001", 0, "HumanRace", "Settler", POOL)
        assert bs.assigned("0A0001", 0, "HumanRace", "Settler")["id"] == "elvis"
        reg.set_world("abc123")
        reg.register("0B0002", 0, "HumanRace", "Settler", POOL)
        assert bs.assigned("0B0002", 0, "HumanRace", "Settler")["id"] == "elvis"

    def test_loading_a_new_game_leaves_the_main_games_singer_as_they_are(self, tmp_path):
        reg, bs = self._setup(tmp_path)
        reg.register("0A0001", 0, "HumanRace", "Settler", POOL)
        bs.assigned("0A0001", 0, "HumanRace", "Settler")
        reg.set_world("abc123")
        bs.roster([])            # the new save has no singer yet
        bs.roster(["0B0002"])    # then one that is not the main game's
        reg.set_world("default")
        assert bs.pack_of("0A0001") == "elvis"
        assert reg.lookup("0A0001").voice_model == "singer_elvis"

    def test_the_same_settler_can_sing_in_both_games_with_their_own_persona(self, tmp_path):
        reg, bs = self._setup(tmp_path)
        main = reg.register("0A0001", 0, "HumanRace", "Settler", OLD_POOL)
        bs.assigned("0A0001", 0, "HumanRace", "Settler")
        reg.set_world("abc123")
        new = reg.register("0A0001", 0, "HumanRace", "Settler", POOL)
        new_name = new.assigned_name
        bs.assigned("0A0001", 0, "HumanRace", "Settler")
        assert bs.unassigned("0A0001")
        assert reg.lookup("0A0001").voice_model in POOL["male"] and reg.lookup("0A0001").assigned_name == new_name
        reg.set_world("default")
        assert bs.pack_of("0A0001") == "elvis" and reg.lookup("0A0001").assigned_name == main.assigned_name

    def test_the_radio_advertises_only_this_playthroughs_singers(self, tmp_path):
        from src.radio_news.facts import singer_adverts
        reg, bs = self._setup(tmp_path)
        reg.set_world("abc123")
        reg.register("0B0002", 0, "HumanRace", "Settler", POOL)
        bs.assigned("0B0002", 0, "HumanRace", "Settler")
        reg.record_sighting("0B0002", "Red Rocket", "singer", 3.0)   # no world: an older sighting
        args = (tmp_path / "singers_state.json", tmp_path / "generic_npc_registry.json", tmp_path / "singers")
        assert singer_adverts(*args, world="default") == []
        assert len(singer_adverts(*args, world="abc123")) == 1
