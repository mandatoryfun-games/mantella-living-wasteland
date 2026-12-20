"""The companion memory graph, phase 2: facts written after conversations, batched,
on the "memory" model; every fact stands on the lines it cites.
Design: https://claude.ai/artifact/U8sBWREu1GE2AeZrSjbxcr
"""
import contextlib
import json
import time
import types

import pytest

from src import model_table
from src.conversation.conversation_db import ConversationDB
from src.remember import graph_writer as gw
from src.remember.graph import MemoryGraph, SEED_VERSION

WORLD = "w1"


def config():
    c = types.SimpleNamespace()
    for k, v in dict(system_message_prompt="", max_count_events=5, game="Fallout4", image_llm_api="",
                     remove_mei_folders=False).items():
        setattr(c, k, v)
    return c


class _Thread:
    def __init__(self, prompt):
        self.msgs = [{"role": "system", "content": prompt}]

    def add_message(self, text):
        self.msgs.append({"role": "user", "content": text})

    def get_openai_messages(self):
        return self.msgs


class FakeClient:
    def __init__(self, reply_fn):
        self.reply_fn, self.calls, self.overrides = reply_fn, [], []
        self._request_params = {"extra_body": {"provider": {"zdr": True}, "reasoning": {"enabled": False}}}

    def override_params(self, **kw):
        self.overrides.append(kw)
        return contextlib.nullcontext()

    def request_call(self, thread, model_override=None, timeout=None):
        msgs = thread.get_openai_messages()
        self.calls.append((model_override, msgs[-1]["content"]))
        return self.reply_fn(msgs[-1]["content"])


@pytest.fixture
def world(tmp_path, monkeypatch):
    table = tmp_path / "model_table.json"
    table.write_text(json.dumps({"dialogue": {"model": "fast/one"}, "memory": {"model": "anthropic/claude-sonnet-5.5"}}))
    monkeypatch.setattr(model_table, "PATH", table)
    model_table.reset_for_tests()
    import src.llm.message_thread as _mt
    import src.llm.messages as _msgs
    monkeypatch.setattr(_mt, "message_thread", lambda cfg, prompt: _Thread(prompt))
    monkeypatch.setattr(_msgs, "UserMessage", lambda cfg, text: text)
    db = ConversationDB(tmp_path / "conversations.db")
    g = MemoryGraph(tmp_path / "memory_graph.db")
    g.add_entity("person", "Cait", role="companion", has_memory=True, source="test", aliases={"Cait"})
    g.add_entity("person", "Jack Cabot", role="named", has_memory=True, source="test", aliases={"Jack Cabot", "Jack", "Cabot"})
    g.add_entity("place", "Cabot House", source="test", aliases={"Cabot House"})
    g._conn.commit()
    g._set_meta("seed_version", str(SEED_VERSION))
    yield types.SimpleNamespace(db=db, g=g, table=table)
    model_table.reset_for_tests()
    g.close()
    db.close()


def talk(db, lines, day=610.0, ended_at=None):
    conv = db.start_conversation(WORLD)
    ids = []
    for i, (who, role, text) in enumerate(lines):
        ids.append(db.save_message(conv, WORLD, who, "079305", role, text, created_at=time.time() + i))
    db.end_conversation(conv, game_days=day, ended_at=ended_at if ended_at is not None else time.time() + 5)
    return conv, ids


def reply(facts, entities=()):
    return json.dumps({"entities": list(entities), "facts": facts})


def writer(w, client):
    return gw.GraphWriter(w.db, w.g, client, config())


class TestWhatIsSent:

    def test_conversations_before_phase_2_are_left_for_the_rebuild(self, world):
        talk(world.db, [("Cait", "assistant", "Old news about Cabot.")], ended_at=time.time() - 100)
        wr = writer(world, FakeClient(lambda t: reply([])))
        assert wr.pending(WORLD) == []
        talk(world.db, [("Cait", "assistant", "New news about Cabot.")])
        assert len(wr.pending(WORLD)) == 1

    def test_a_small_batch_waits_until_it_is_stale(self, world):
        client = FakeClient(lambda t: reply([]))
        wr = writer(world, client)
        wr.pending(WORLD)                                   # the start point
        talk(world.db, [("Cait", "assistant", "Short one.")])
        assert wr.maybe_extract(WORLD, "Sebastian") == 0 and client.calls == []
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60)
        assert len(client.calls) == 1
        assert client.calls[0][0] == "anthropic/claude-sonnet-5.5"
        over = client.overrides[0]
        assert over["extra_body"]["reasoning"] == {"effort": "low"} and over["extra_body"]["provider"] == {"zdr": True}
        # sent once: the conversation has its episode now
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 120)
        assert len(client.calls) == 1

    def test_no_memory_entry_means_nothing_is_sent(self, world):
        world.table.write_text(json.dumps({"dialogue": {"model": "fast/one"}}))
        model_table.reset_for_tests()
        client = FakeClient(lambda t: reply([]))
        wr = writer(world, client)
        wr.pending(WORLD)
        talk(world.db, [("Cait", "assistant", "x " * 20000)])
        assert wr.maybe_extract(WORLD, "Sebastian") == 0 and client.calls == []

    def test_the_daily_cap(self, world, monkeypatch):
        monkeypatch.setattr(gw, "MAX_CALLS_PER_DAY", 1)
        monkeypatch.setattr(gw, "BATCH_CHARS", 100)              # one conversation per batch
        client = FakeClient(lambda t: reply([]))
        wr = writer(world, client)
        wr.pending(WORLD)
        talk(world.db, [("Cait", "assistant", "a " * 100)])
        talk(world.db, [("Cait", "assistant", "b " * 100)])
        wr.maybe_extract(WORLD, "Sebastian")
        assert len(client.calls) == 1
        assert len(wr.pending(WORLD)) == 1                         # the other one waits for tomorrow


class TestWhatIsKept:

    def test_facts_on_their_lines_are_kept_with_sources_and_witnesses(self, world):
        wr = writer(world, None)
        wr.pending(WORLD)
        conv, ids = talk(world.db, [("Sebastian", "user", "We should go see Jack Cabot at Cabot House."),
                                    ("Cait", "assistant", "Jack Cabot hired us to find his father, and he's a creepy prick."),
                                    ("Cait", "assistant", "Nice weather.")])
        facts = [
            {"subject": "Jack Cabot", "predicate": "hired", "object": "Sebastian", "importance": 4, "feeling": -1,
             "lines": [ids[1]]},
            {"subject": "Cait", "predicate": "feels_about", "object": "Jack Cabot", "importance": 3, "feeling": -2,
             "lines": [ids[1]]},
            {"subject": "Cait", "predicate": "met", "object": "Lorenzo Cabot", "lines": [ids[2]]},     # not in that line
            {"subject": "Cait", "predicate": "found", "object": "Serum", "lines": [99999]},           # no such line
            {"subject": "Cait", "predicate": "danced_with", "object": "Jack Cabot", "lines": [ids[1]]},  # not a predicate
        ]
        wr.client = FakeClient(lambda t: reply(facts))
        assert wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60) == 2
        c = world.g._conn
        rows = c.execute("SELECT s.name, f.predicate, o.name, f.valid_from_day, f.feeling FROM fact f "
                         "JOIN entity s ON s.id=f.subject_id LEFT JOIN entity o ON o.id=f.object_id ORDER BY f.id").fetchall()
        assert rows == [("Jack Cabot", "hired", "Sebastian", 610.0, -1), ("Cait", "feels_about", "Jack Cabot", 610.0, -2)]
        assert c.execute("SELECT COUNT(*) FROM fact_source WHERE message_id=?", (ids[1],)).fetchone()[0] == 2
        known = c.execute("SELECT DISTINCT e.name, k.how FROM known_by k JOIN entity e ON e.id=k.entity_id").fetchall()
        assert known == [("Cait", "witnessed")]                     # the player has no graph of his own
        assert "[%d] Sebastian: We should go see Jack Cabot" % ids[0] in wr.client.calls[0][1]

    def test_a_new_place_to_live_closes_the_old_one(self, world):
        wr = writer(world, None)
        wr.pending(WORLD)
        _, a = talk(world.db, [("Cait", "assistant", "Cait lives at Cabot House now.")], day=600.0)
        wr.client = FakeClient(lambda t: reply([{"subject": "Cait", "predicate": "lives_at", "object": "Cabot House",
                                                  "lines": [a[0]]}]))
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60)
        _, b = talk(world.db, [("Cait", "assistant", "Cait lives at Sanctuary Hills these days.")], day=650.0)
        wr.client = FakeClient(lambda t: reply([{"subject": "Cait", "predicate": "lives_at", "object": "Sanctuary Hills",
                                                  "lines": [b[0]]}], [{"name": "Sanctuary Hills", "type": "place"}]))
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 600)
        rows = world.g._conn.execute("SELECT o.name, f.valid_from_day, f.valid_to_day FROM fact f "
                                     "JOIN entity o ON o.id=f.object_id ORDER BY f.id").fetchall()
        assert rows == [("Cabot House", 600.0, 650.0), ("Sanctuary Hills", 650.0, None)]
        kind = world.g._conn.execute("SELECT kind, world_id FROM entity WHERE name='Sanctuary Hills'").fetchone()
        assert kind == ("place", WORLD)                             # new to the graph: made in this world

    def test_a_reply_that_is_not_json_is_tried_on_later_runs_then_given_up(self, world):
        # one cut-off reply no longer loses the batch for good
        wr = writer(world, FakeClient(lambda t: "sorry, no"))
        wr.pending(WORLD)
        talk(world.db, [("Cait", "assistant", "Something about Cabot.")])
        later = time.time() + gw.STALE_SECONDS + 60
        assert wr.maybe_extract(WORLD, "Sebastian", now=later) == 0
        assert len(wr.client.calls) == 2                       # tried once more within the run
        assert len(wr.pending(WORLD)) == 1                     # still waiting
        for _ in range(gw.UNREADABLE_TRIES - 1):
            wr.maybe_extract(WORLD, "Sebastian", now=later)
        assert wr.pending(WORLD) == []                         # given up after UNREADABLE_TRIES runs

    def test_given_up_even_when_every_run_has_a_new_writer(self, world):
        # as in the server: a writer is made for each extraction run, and one per server start
        client = FakeClient(lambda t: "sorry, no")
        writer(world, client).pending(WORLD)
        talk(world.db, [("Cait", "assistant", "Something about Cabot.")])
        later = time.time() + gw.STALE_SECONDS + 60
        for _ in range(gw.UNREADABLE_TRIES):
            writer(world, client).maybe_extract(WORLD, "Sebastian", now=later)
        assert writer(world, client).pending(WORLD) == []
        talk(world.db, [("Cait", "assistant", "Cabot House again.")])       # the next batch is not blocked
        client.reply_fn = lambda t: json.dumps({"entities": [], "facts": []})
        writer(world, client).maybe_extract(WORLD, "Sebastian", now=later + gw.STALE_SECONDS + 60)
        assert writer(world, client).pending(WORLD) == []

    def test_no_answer_at_all_leaves_the_batch_waiting(self, world):
        wr = writer(world, FakeClient(lambda t: None))           # no connection / no credit
        wr.pending(WORLD)
        talk(world.db, [("Cait", "assistant", "Something about Cabot.")])
        assert wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60) == 0
        assert len(wr.pending(WORLD)) == 1                         # not marked done

    def test_captured_game_dialogue_is_included(self, world):
        wr = writer(world, None)
        wr.pending(WORLD)
        conv = world.db.start_conversation(WORLD, source="vanilla_capture")
        world.db.save_message(conv, WORLD, "Jack Cabot", "047EB7", "assistant", "Come back and see me at Cabot House.",
                              created_at=time.time())
        world.db.end_conversation(conv, game_days=611.0, ended_at=time.time() + 5)
        other = world.db.start_conversation(WORLD, source="something_else")
        world.db.save_message(other, WORLD, "Cait", "079305", "assistant", "x", created_at=time.time())
        world.db.end_conversation(other, game_days=611.0, ended_at=time.time() + 5)
        assert [c["id"] for c in wr.pending(WORLD)] == [conv]

    def test_the_consolidation_thread_runs_it(self):
        import inspect
        from src.remember import summaries
        src = inspect.getsource(summaries)
        assert "self._write_graph_facts(world_id, player_name)" in src
        assert "GraphWriter(self.__db, g, self.__summary_client, self.__config).maybe_extract" in src


class TestOnAndOff:
    """The graph switched off and on partway through a save must catch up, not leave NPCs stuck in the past."""

    def test_the_setting(self):
        from src.config.definitions.prompt_definitions import PromptDefinitions
        v = PromptDefinitions.get_memory_graph_config_value()
        assert v.default_value == "Write and use" and v.options == ["Off", "Write only", "Write and use"]
        mode = gw.graph_mode
        assert mode(types.SimpleNamespace(memory_graph="Off")) == "off"
        assert mode(types.SimpleNamespace(memory_graph="Write only")) == "write"
        assert mode(types.SimpleNamespace(memory_graph="Write and use")) == "use"
        assert mode(types.SimpleNamespace()) == "off" and mode(types.SimpleNamespace(memory_graph="maybe")) == "off"

    def test_off_means_the_consolidation_thread_sends_nothing(self):
        import inspect
        from src.remember import summaries
        src = inspect.getsource(summaries.Summaries._write_graph_facts)
        assert src.index('graph_mode(self.__config) == "off"') < src.index("open_graph(")

    def test_switched_back_on_it_catches_up_on_the_gap_oldest_first(self, world):
        wr = writer(world, FakeClient(lambda t: reply([])))
        wr.pending(WORLD)                                   # it ran once: the start point is set
        # switched off: conversations happen, nothing is extracted
        a, _ = talk(world.db, [("Cait", "assistant", "First, while it was off.")], ended_at=time.time() + 10)
        b, _ = talk(world.db, [("Cait", "assistant", "Second, while it was off.")], ended_at=time.time() + 20)
        # switched on again: both are waiting, in order, and one run sends them
        assert [c["id"] for c in wr.pending(WORLD)] == [a, b]
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60)
        assert wr.pending(WORLD) == [] and len(wr.client.calls) == 1


class TestRetellingsAndDetails:
    """A retelling is not the event: a fact gets the day it happened, not the day it was retold, and
    no detail the cited lines do not say."""

    def _run(self, world, wr, lines, facts, day):
        _, ids = talk(world.db, lines, day=day)
        wr.client = FakeClient(lambda t: reply([dict(f, lines=[ids[i] for i in f["lines"]]) for f in facts]))
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60 + day)
        return ids

    def test_a_retelling_joins_the_fact_it_retells(self, world):
        world.g.add_entity("person", "Kellogg", source="test", aliases={"Kellogg"})
        world.g._conn.commit()
        world.g._aliases = None
        wr = writer(world, None)
        wr.pending(WORLD)
        self._run(world, wr, [("Cait", "assistant", "You blew Kellogg away at Fort Hagen, love.")],
                  [{"subject": "Sebastian", "predicate": "killed", "object": "Kellogg", "lines": [0], "when": "now"}], 16.0)
        self._run(world, wr, [("Cait", "assistant", "You got your revenge on Kellogg, that's somethin'.")],
                  [{"subject": "Sebastian", "predicate": "killed", "object": "Kellogg", "lines": [0], "when": "before",
                    "value": "revenge for his son Thomas"}], 525.0)
        rows = world.g._conn.execute("SELECT id, valid_from_day, value FROM fact").fetchall()
        assert len(rows) == 1 and rows[0][1] == 16.0                    # one fact, the first day
        assert world.g._conn.execute("SELECT COUNT(*) FROM fact_source WHERE fact_id=?", (rows[0][0],)).fetchone()[0] == 2

    def test_something_from_before_with_no_original_has_no_day(self, world):
        world.g.add_entity("person", "Kellogg", source="test", aliases={"Kellogg"})
        world.g._conn.commit()
        world.g._aliases = None
        wr = writer(world, None)
        wr.pending(WORLD)
        self._run(world, wr, [("Cait", "assistant", "You got your revenge on Kellogg.")],
                  [{"subject": "Sebastian", "predicate": "killed", "object": "Kellogg", "lines": [0], "when": "before"}], 525.0)
        assert world.g._conn.execute("SELECT valid_from_day FROM fact").fetchone()[0] is None
        assert world.g._conn.execute("SELECT how, since_day FROM known_by").fetchone() == ("told", 525.0)

    def test_a_name_the_lines_never_say_is_taken_out_of_the_detail(self, world):
        world.g.add_entity("person", "Kellogg", source="test", aliases={"Kellogg"})
        world.g.add_entity("person", "Brother Thomas", source="test", aliases={"Brother Thomas", "Thomas"})
        world.g._conn.commit()
        world.g._aliases = None
        wr = writer(world, None)
        wr.pending(WORLD)
        self._run(world, wr, [("Cait", "assistant", "You got your revenge on Kellogg, for your son.")],
                  [{"subject": "Sebastian", "predicate": "killed", "object": "Kellogg", "lines": [0],
                    "value": "revenge for his son Thomas"}], 525.0)
        assert world.g._conn.execute("SELECT value FROM fact").fetchone()[0] is None


class TestWhereTheCallsGo:
    """The writer is handed the summary client. A memory entry without its own server must still reach the
    main service, as the table's description says: with a local summary server, every run went there with
    an OpenRouter model id and failed."""

    class _Routed(FakeClient):
        def request_call(self, thread, model_override=None, timeout=None, **routed):
            self.routed = routed
            return super().request_call(thread, model_override, timeout)

    def _run(self, world, cfg):
        client = self._Routed(lambda t: reply([]))
        wr = gw.GraphWriter(world.db, world.g, client, cfg)
        wr.pending(WORLD)
        talk(world.db, [("Cait", "assistant", "Short one.")])
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 60)
        return client

    def test_no_server_of_its_own_means_the_main_service_with_its_key(self, world):
        # the summary client's own key file is the local server's: on the main service it is the wrong one
        cfg = config()
        cfg.llm_api = "OpenRouter"
        cfg.secret_key_file = "GPT_SECRET_KEY.txt"
        assert self._run(world, cfg).routed == {"api_override": "OpenRouter", "key_file_override": "GPT_SECRET_KEY.txt"}

    def test_its_own_server_wins(self, world):
        world.table.write_text(json.dumps({"dialogue": {"model": "fast/one"},
                                           "memory": {"model": "local/m", "api": "http://host:5001/v1"}}))
        model_table.reset_for_tests()
        cfg = config()
        cfg.llm_api = "OpenRouter"
        assert self._run(world, cfg).routed["api_override"] == "http://host:5001/v1"


class TestThePlayerIsOnePerson:
    """Settlers talking among themselves know the player only as "the player". In the graph that was a second
    person beside the one named as the player chose - their deeds split between the two."""

    FACT = {"subject": "the player", "predicate": "helped", "object": "Cait", "importance": 4}

    def _writer(self, world, tmp_path, name=None):
        from src import worlds
        cfg = config()
        (tmp_path / "save").mkdir(exist_ok=True)
        cfg.save_folder = str(tmp_path / "save")
        worlds.resolve(cfg.save_folder, WORLD)
        if name:
            worlds.note_player(cfg.save_folder, WORLD, name)
        wr = gw.GraphWriter(world.db, world.g, None, cfg)
        wr.pending(WORLD)
        return wr

    def _overheard(self, world, wr, said, later=60, predicate="helped"):
        _, ids = talk(world.db, [("Cait", "assistant", said)])
        wr.client = FakeClient(lambda t: reply([dict(self.FACT, predicate=predicate, lines=[ids[0]])]))
        return wr.maybe_extract(WORLD, "the player", now=time.time() + gw.STALE_SECONDS + later)

    def _people(self, world, world_id=WORLD):
        return world.g._conn.execute(
            "SELECT e.name, e.form_id, e.ref_id, (SELECT COUNT(*) FROM fact f WHERE f.subject_id=e.id), "
            "(SELECT COUNT(*) FROM episode_party p WHERE p.entity_id=e.id AND p.role='player') FROM entity e "
            "WHERE e.world_id=? AND e.kind='person' ORDER BY e.id", (world_id,)).fetchall()

    def test_what_is_said_of_the_player_is_filed_under_their_name_and_ids(self, world, tmp_path):
        wr = self._writer(world, tmp_path, "Sebastian")
        assert self._overheard(world, wr, "The player helped Cait get clean, you know.") == 1
        assert self._people(world) == [("Sebastian", "00000007", "000014", 1, 1)]
        assert "Sebastian" in wr.client.calls[0][1] and "The player is Sebastian" in gw.PROMPT.format(
            player=wr.player_of(WORLD, "the player"), types="", preds="")

    def test_what_was_filed_under_the_player_before_the_name_was_known_becomes_theirs(self, world, tmp_path):
        from src import worlds
        wr = self._writer(world, tmp_path)
        self._overheard(world, wr, "The player helped Cait get clean, you know.")
        assert self._people(world) == [("the player", None, None, 1, 1)]
        worlds.note_player(wr.config.save_folder, WORLD, "Sebastian")
        # another deed: the same one told twice is one fact, as for anybody
        self._overheard(world, wr, "And the player saved Cait at the Combat Zone.", later=600, predicate="saved")
        assert self._people(world) == [("Sebastian", "00000007", "000014", 2, 2)]
        assert world.g.entities_for("the player") and world.g.entities_for("the player")[0]["name"] == "Sebastian"

    def test_a_conversation_the_player_is_in_folds_the_placeholder_in_too(self, world, tmp_path):
        wr = self._writer(world, tmp_path)
        self._overheard(world, wr, "The player helped Cait get clean, you know.")
        _, ids = talk(world.db, [("Sebastian", "user", "I saved Cait, yes."), ("Cait", "assistant", "You saved me, Sebastian.")])
        wr.client = FakeClient(lambda t: reply([{"subject": "Sebastian", "predicate": "saved", "object": "Cait",
                                                 "lines": [ids[1]]}]))
        wr.maybe_extract(WORLD, "Sebastian", now=time.time() + gw.STALE_SECONDS + 600)
        assert self._people(world) == [("Sebastian", "00000007", "000014", 2, 2)]

    def test_another_playthroughs_player_is_left_alone(self, world, tmp_path):
        wr = self._writer(world, tmp_path, "Sebastian")
        other = world.g.add_entity("person", "the player", world_id="w2", source="conversation", aliases={"the player"})
        world.g._conn.commit()
        self._overheard(world, wr, "The player helped Cait get clean, you know.")
        assert world.g._conn.execute("SELECT name, world_id FROM entity WHERE id=?", (other,)).fetchone() == ("the player", "w2")

    def test_with_no_name_known_yet_nothing_is_guessed(self, world, tmp_path):
        wr = self._writer(world, tmp_path)
        assert wr.player_of(WORLD, "the player") == "the player" and wr.player_of(WORLD, "Sebastian") == "Sebastian"
