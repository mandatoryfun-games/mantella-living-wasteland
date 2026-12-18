"""Mantella Radio news, text stage: which facts reach a bulletin, and what the writer is given.

The station only reports what a news desk could hear of, late: no adult content, nobody's private life,
no private deals, nothing from the last hours, the player never named, and a place only when the data
names one.
"""
import json
import sqlite3

import pytest

from src.radio_news import facts as nf
from src.radio_news.writer import write_bulletin, messages, NEWS_OPENING

WORLD = "w1"
PLAYER = "Rowan"


@pytest.fixture
def graph(tmp_path):
    db = tmp_path / "memory_graph.db"
    con = sqlite3.connect(db)
    con.executescript("""
        create table entity (id integer primary key, world_id text, kind text, name text, norm text, role text,
                             description text);
        create table fact (id integer primary key, world_id text, subject_id integer, predicate text,
                           object_id integer, value text, valid_from_day real, importance real);""")
    con.executemany("insert into entity (id, world_id, kind, name, norm, role) values (?,?,?,?,?,?)", [
        (1, WORLD, "person", PLAYER, PLAYER.lower(), ""),
        (2, WORLD, "person", "the player", "the player", ""),
        (3, WORLD, "place", "Greygarden", "greygarden", ""),
        (4, WORLD, "person", "Mara", "mara", ""),
    ])
    con.commit()
    con.close()
    return db


def add_fact(db, subject, predicate, value, day, obj=None, importance=5, world=WORLD):
    con = sqlite3.connect(db)
    con.execute("insert into fact (world_id, subject_id, predicate, object_id, value, valid_from_day, importance) "
                "values (?,?,?,?,?,?,?)", (world, subject, predicate, obj, value, day, importance))
    con.commit()
    con.close()


@pytest.fixture
def conv(tmp_path):
    db = tmp_path / "conversations.db"
    con = sqlite3.connect(db)
    con.executescript("""
        create table conversations (id text primary key, world_id text, started_at real, ended_at real,
                                    game_days real, source text);
        create table faction_rumors (id integer primary key, world_id text, faction text, source_npc_name text,
                                     source_npc_ref_id text, content text, game_days real, created_at real);""")
    con.commit()
    con.close()
    return db


def add_rumour(db, text, day):
    con = sqlite3.connect(db)
    con.execute("insert into faction_rumors (world_id, faction, source_npc_name, source_npc_ref_id, content, "
                "game_days, created_at) values (?,?,?,?,?,?,0)", (WORLD, "Settler", "x", "1", text, day))
    con.commit()
    con.close()


class TestWhatMakesTheNews:

    def test_deeds_out_in_the_world_are_news(self, graph):
        add_fact(graph, 1, "fought", "drove off raiders at the bridge", 100.2)
        add_fact(graph, 1, "finished_mission", "delivered the water pumps", 100.5)
        texts = [f.text for f in nf.graph_facts(graph, WORLD, 100, 101, [PLAYER])]
        assert any("drove off raiders" in t for t in texts)
        assert any("water pumps" in t for t in texts)

    @pytest.mark.parametrize("predicate", ["feels_about", "promised", "told_about", "asked", "hired", "gave",
                                           "travelled_with", "met", "other"])
    def test_private_kinds_of_fact_stay_out(self, graph, predicate):
        add_fact(graph, 1, predicate, "something between two people", 100.2, obj=4)
        assert nf.graph_facts(graph, WORLD, 100, 101, [PLAYER]) == []

    @pytest.mark.parametrize("value", ["they slept with each other at the inn", "a long kiss by the river",
                                       "talked about her struggles with grief", "admitted a crush on Mara",
                                       "an intimate night", "danced naked on the roof"])
    def test_adult_or_private_content_stays_out_even_in_a_public_kind(self, graph, value):
        add_fact(graph, 1, "visited", value, 100.2)
        assert nf.graph_facts(graph, WORLD, 100, 101, [PLAYER]) == []

    def test_the_window_bounds_hold(self, graph):
        add_fact(graph, 1, "fought", "early fight", 99.9)
        add_fact(graph, 1, "fought", "inside fight", 100.0)
        add_fact(graph, 1, "fought", "late fight", 101.0)
        texts = [f.text for f in nf.graph_facts(graph, WORLD, 100, 101, [PLAYER])]
        assert len(texts) == 1 and "inside fight" in texts[0]

    def test_another_world_is_not_this_one(self, graph):
        add_fact(graph, 1, "fought", "elsewhere", 100.2, world="other")
        assert nf.graph_facts(graph, WORLD, 100, 101, [PLAYER]) == []


class TestThePlayerIsNeverNamed:

    def test_the_player_is_replaced_in_the_subject_and_in_the_words(self, graph):
        add_fact(graph, 1, "saved", f"saved Mara, who thanked {PLAYER} loudly", 100.2, obj=4)
        add_fact(graph, 2, "fought", "fought off ghouls", 100.3)
        lines = " ".join(f.line() for f in nf.graph_facts(graph, WORLD, 100, 101, [PLAYER]))
        assert PLAYER not in lines and "the player" not in lines.lower()
        assert nf.PLAYER_STAND_IN in lines

    def test_rumours_lose_the_name_too(self, conv):
        add_rumour(conv, f"Folks say {PLAYER} cleared the old factory", 100.5)
        out = nf.rumours(conv, WORLD, 100, 101, [PLAYER])
        assert out and PLAYER not in out[0].text


class TestPlaces:

    def test_a_place_comes_only_from_the_data(self, graph):
        add_fact(graph, 1, "visited", "looked around", 100.2, obj=3)
        add_fact(graph, 1, "fought", "fought off ghouls", 100.3)
        out = {f.text.split(" - ")[-1]: f.place for f in nf.graph_facts(graph, WORLD, 100, 101, [PLAYER])}
        assert out["looked around"] == "Greygarden"
        assert out["fought off ghouls"] == ""


class TestRumours:

    def test_private_rumours_stay_out(self, conv):
        add_rumour(conv, "There's talk that Mara is getting a bit too close for comfort with someone", 100.4)
        add_rumour(conv, "Word is the caravans are avoiding the north road", 100.5)
        out = nf.rumours(conv, WORLD, 100, 101, [PLAYER])
        assert [r.text for r in out] == ["Word is the caravans are avoiding the north road"]


class TestTheLag:

    def test_the_window_ends_hours_before_now(self):
        day_from, day_to = nf.window(now_day=200.0, days=3, lag_hours=12)
        assert day_to == pytest.approx(199.5) and day_from == pytest.approx(196.5)

    def test_the_default_lag_is_hours_not_zero(self):
        assert nf.DEFAULT_LAG_HOURS >= 6

    def test_something_from_the_last_hours_is_not_yet_news(self, graph, conv):
        add_fact(graph, 1, "fought", "the fight just now", 199.9)
        day_from, day_to = nf.window(200.0, 3)
        assert nf.graph_facts(graph, WORLD, day_from, day_to, [PLAYER]) == []

    def test_now_is_the_latest_conversation(self, conv):
        con = sqlite3.connect(conv)
        con.executemany("insert into conversations values (?,?,0,0,?,?)",
                        [("a", WORLD, 150.0, "x"), ("b", WORLD, 152.25, "x"), ("c", "other", 999.0, "x")])
        con.commit()
        con.close()
        assert nf.latest_game_day(conv, WORLD) == pytest.approx(152.25)


class TestAdverts:

    @pytest.fixture
    def singers(self, tmp_path):
        packs = tmp_path / "packs"
        state, registry = {}, {}
        for i, (ref, stage, place) in enumerate([("01", "Bing Crosby", "Greygarden"), ("02", "Doris Day", ""),
                                                  ("03", "Dean Martin", "Oakhill")]):
            (packs / f"p{i}" / "_built").mkdir(parents=True)
            (packs / f"p{i}" / "_built" / "songs.json").write_text(json.dumps({"stage_name": stage}))
            state[ref] = {"pack": f"p{i}"}
            registry[ref] = {"assigned_name": f"Singer {ref}", "last_seen_settlement": place}
        (tmp_path / "state.json").write_text(json.dumps(state))
        (tmp_path / "registry.json").write_text(json.dumps(registry))
        return tmp_path / "state.json", tmp_path / "registry.json", packs

    def test_an_advert_names_the_act_the_place_and_every_night(self, singers):
        out = nf.singer_adverts(*singers, rotation=0, limit=3)
        first = next(a for a in out if "Bing Crosby" in a.text)
        assert first.place == "Greygarden" and "every night" in first.text

    def test_no_known_place_means_no_place(self, singers):
        out = nf.singer_adverts(*singers, rotation=0, limit=3)
        assert next(a for a in out if "Doris Day" in a.text).place == ""

    def test_adverts_take_turns(self, singers):
        a = [x.text for x in nf.singer_adverts(*singers, rotation=0, limit=2)]
        b = [x.text for x in nf.singer_adverts(*singers, rotation=1, limit=2)]
        assert len(a) == 2 and len(b) == 2 and a != b

    def test_missing_files_mean_no_adverts(self, tmp_path):
        assert nf.singer_adverts(tmp_path / "none.json", tmp_path / "none.json", tmp_path) == []


class TestTheWriter:

    def test_nothing_to_report_means_no_bulletin_and_no_model_call(self):
        calls = []
        assert write_bulletin([], lambda m: calls.append(m) or "text") == ""
        assert calls == []

    def test_the_model_gets_the_rules_the_facts_and_the_previous_bulletin(self):
        fact = nf.NewsFact("event", "a certain traveller fought - drove off raiders", 100.2, "Greygarden")
        msgs = messages([fact], previous_bulletin="Last time: the dog came home.")
        system, user = msgs[0]["content"], msgs[1]["content"]
        assert NEWS_OPENING in system and "Rex Goodman" in system
        assert "never guess where" in system and "live" in system
        assert "drove off raiders" in user and "(at Greygarden)" in user
        assert "Last time: the dog came home." in user and "do not repeat" in user

    def test_the_bulletin_is_what_the_model_wrote(self):
        fact = nf.NewsFact("event", "a certain traveller fought", 100.2)
        assert write_bulletin([fact], lambda m: "  Rex's *grand* words.  ") == "Rex's grand words."


class TestLookingBack:

    def test_an_anniversary_comes_first(self, graph):
        add_fact(graph, 1, "finished_mission", "raised the flag over the old fort", 100.3)        # a year before
        add_fact(graph, 1, "fought", "an older, bigger battle", 300.0, importance=5)
        out = nf.archive_facts(graph, WORLD, day_from=465.0, player_names=[PLAYER])
        assert len(out) == 1 and out[0].kind == "on this day"
        assert "old fort" in out[0].text and out[0].ago == "about a year ago"

    def test_otherwise_a_notable_older_deed_taking_turns(self, graph):
        add_fact(graph, 1, "fought", "the battle of the bridge", 300.0, importance=5)
        add_fact(graph, 1, "saved", "the caravan at the crossroads", 320.0, importance=5)
        first = nf.archive_facts(graph, WORLD, day_from=400.0, player_names=[PLAYER], rotation=0)
        second = nf.archive_facts(graph, WORLD, day_from=400.0, player_names=[PLAYER], rotation=1)
        assert first[0].kind == "from the archives" and first[0].text != second[0].text
        assert first[0].ago.startswith("about")

    def test_recent_or_minor_deeds_are_not_history(self, graph):
        add_fact(graph, 1, "fought", "last week's scrap", 395.0, importance=5)
        add_fact(graph, 1, "fought", "a minor scuffle", 200.0, importance=1)
        assert nf.archive_facts(graph, WORLD, day_from=400.0, player_names=[PLAYER]) == []

    def test_the_archive_keeps_the_same_rules(self, graph):
        add_fact(graph, 1, "visited", "a secret meeting with a lover", 200.0, importance=5)
        add_fact(graph, 1, "promised", "a promise long ago", 200.0, importance=5)
        assert nf.archive_facts(graph, WORLD, day_from=400.0, player_names=[PLAYER]) == []

    def test_the_age_is_words_never_a_date(self):
        assert nf._ago(3) == "a few days ago"
        assert nf._ago(21) == "about 3 weeks ago"
        assert nf._ago(120) == "about 4 months ago"
        assert nf._ago(800) == "about 2 years ago"


class TestPlaceDescriptions:

    def test_a_place_carries_its_description(self, graph):
        con = sqlite3.connect(graph)
        con.execute("insert into entity (id, world_id, kind, name, norm, role, description) values (9, ?, 'place', "
                    "'Crashed plane', 'crashed plane', '', 'part of the Glowing Sea')", (WORLD,))
        con.commit()
        con.close()
        add_fact(graph, 1, "visited", "looked through the wreck", 100.2, obj=9)
        out = nf.graph_facts(graph, WORLD, 100, 101, [PLAYER])
        assert out[0].place == "Crashed plane, part of the Glowing Sea"
        assert "(at Crashed plane, part of the Glowing Sea)" in out[0].line()

    def test_a_place_without_a_description_is_just_its_name(self):
        assert nf._place_words("Greygarden", "") == "Greygarden"
        assert nf._place_words("Greygarden", "greygarden") == "Greygarden"


class TestPrivatePeopleStayOffTheAir:
    """The player's companions and pilots are private people: the news never names them (a few public figures
    aside), and the rumour mill's gossip about their own lives is not news at all."""

    def companions(self, graph):
        con = sqlite3.connect(graph)
        con.executemany("insert into entity (id, world_id, kind, name, norm, role) values (?,?,?,?,?,?)", [
            (5, WORLD, "person", "Deacon", "deacon", "companion"),
            (6, WORLD, "person", "Piper Wright", "piper wright", "companion"),
            (7, WORLD, "person", "Pilot Moreno", "pilot moreno", "pilot"),
        ])
        con.commit()
        con.close()

    def test_a_companion_is_not_named(self, graph):
        self.companions(graph)
        add_fact(graph, 5, "fought", "drove off Raiders at the checkpoint", 100.0)
        add_fact(graph, 7, "found", "a crashed vertibird", 100.1)
        texts = [f.text for f in nf.graph_facts(graph, WORLD, 99.0, 101.0, [PLAYER])]
        assert all("Deacon" not in t and "Moreno" not in t for t in texts)
        assert sum(nf.COMPANION_STAND_IN in t for t in texts) == 2

    def test_a_public_figure_is(self, graph):
        self.companions(graph)
        add_fact(graph, 6, "fought", "drove off Raiders at the checkpoint", 100.0)
        [fact] = nf.graph_facts(graph, WORLD, 99.0, 101.0, [PLAYER])
        assert fact.text.startswith("Piper Wright fought")

    def test_gossip_about_the_companions_is_not_news(self, conv):
        con = sqlite3.connect(conv)
        con.executemany("insert into faction_rumors (world_id, faction, source_npc_name, source_npc_ref_id, content, "
                        "game_days, created_at) values (?,?,?,?,?,?,0)", [
                            (WORLD, "Companion", "Deacon", "1", "There's talk that Deacon has been partying", 100.0),
                            (WORLD, "Settler", "Mara", "2", "Raiders were seen on the road north", 100.2)])
        con.commit()
        con.close()
        assert [r.text for r in nf.rumours(conv, WORLD, 99.0, 101.0, [PLAYER])] == [
            "Raiders were seen on the road north"]

    def test_companions_seeded_for_every_playthrough_and_their_aliases_are_not_named(self, graph):
        con = sqlite3.connect(graph)
        con.execute("create table alias (entity_id integer, alias text, norm text)")
        con.execute("insert into entity (id, world_id, kind, name, norm, role) values "
                    "(8, '*', 'person', 'Robert MacCready', 'robert maccready', 'companion')")
        con.execute("insert into alias values (8, 'MacCready', 'maccready')")
        con.commit()
        con.close()
        add_fact(graph, 8, "fought", "MacCready drove off Raiders at the checkpoint", 100.0)
        [fact] = nf.graph_facts(graph, WORLD, 99.0, 101.0, [PLAYER])
        assert "MacCready" not in fact.text and nf.COMPANION_STAND_IN in fact.text

    def test_a_rumour_about_a_companion_does_not_name_them(self, conv):
        con = sqlite3.connect(conv)
        con.execute("insert into faction_rumors (world_id, faction, source_npc_name, source_npc_ref_id, content, "
                    "game_days, created_at) values (?,?,?,?,?,?,0)",
                    (WORLD, "Minutemen", "Mara", "2", "Deacon was seen drinking at the Dugout", 100.0))
        con.commit()
        con.close()
        [r] = nf.rumours(conv, WORLD, 99.0, 101.0, [PLAYER], private=["Deacon"])
        assert r.text == f"{nf.COMPANION_STAND_IN} was seen drinking at the Dugout"


class TestAdvertsFromThisWorld:

    def test_a_singer_of_another_playthrough_is_not_advertised(self, tmp_path):
        packs = tmp_path / "packs"
        (packs / "p0" / "_built").mkdir(parents=True)
        (packs / "p0" / "_built" / "songs.json").write_text(json.dumps({"stage_name": "Bing Crosby"}))
        (tmp_path / "state.json").write_text(json.dumps({"01": {"pack": "p0"}}))
        (tmp_path / "registry.json").write_text(json.dumps(
            {"01": {"assigned_name": "Singer 01", "last_seen_settlement": "Greygarden", "last_seen_world": "first"}}))
        args = (tmp_path / "state.json", tmp_path / "registry.json", packs)
        assert nf.singer_adverts(*args, world="second") == []
        assert len(nf.singer_adverts(*args, world="first")) == 1


class TestASettlementsDescriptionForTheAttackNews:

    def test_by_name_or_alias_from_the_real_graph(self, tmp_path):
        from src.remember.graph import MemoryGraph
        g = MemoryGraph(tmp_path / "memory_graph.db")
        g.add_entity("place", "Abernathy Farm", description="a family farm south of Sanctuary", source="test",
                     aliases={"Abernathy Farm", "the Abernathy place"})
        g._conn.commit()
        g.close()
        db = tmp_path / "memory_graph.db"
        assert nf.place_description(db, WORLD, "Abernathy Farm") == "a family farm south of Sanctuary"
        assert nf.place_description(db, WORLD, "the Abernathy place") == "a family farm south of Sanctuary"
        assert nf.place_description(db, WORLD, "Somewhere Else") == ""
        assert nf.place_description(tmp_path / "none.db", WORLD, "Abernathy Farm") == ""
