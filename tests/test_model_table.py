"""One table decides which model answers which kind of call (data/model_table.json).

One place to edit instead of many files. It replaces config.ini's model /
summary_model / summary_recall_model and
npc_model_overrides.json, which only seed the table on a first start.
"""
import inspect
import json
import os
import time

import pytest

pytestmark = pytest.mark.usefixtures("an_addon_task")

from src import model_table as mt


class _C:
    def __init__(self, name, combat=False, teammate=False, game_name=None, player=False, faction=""):
        self.name = self.prompt_name = name
        self.game_name = game_name or name
        self.is_in_combat, self.is_teammate, self.is_player_character = combat, teammate, player
        self._faction = faction

    def get_custom_character_value(self, key):
        return self._faction if key.endswith("actor_faction") else None


class _Room:
    def __init__(self, *people):
        self.people = list(people)

    def get_all_characters(self):
        return self.people


PLAYER = _C("Sebastian", player=True)
TABLE = {
    "dialogue": {"model": "fast/one", "max_tokens": 250},
    "follower": {"model": "good/one"},
    "group": {"model": "group/one", "max_tokens": 300},
    "combat": {"model": "tiny/one", "max_tokens": 120},
    "pilot": {"model": "pilot/one"},
    "activity": {"model": "activity/one"},
    "summary": {"model": "sum/one", "max_tokens": 1000},
    "recall": {"model": "big/one"},
    "npc": {"Cait": {"model": "special/one"}},
}


@pytest.fixture
def table(tmp_path, monkeypatch):
    path = tmp_path / "model_table.json"
    path.write_text(json.dumps(TABLE), encoding="utf-8")
    monkeypatch.setattr(mt, "PATH", path)
    mt.reset_for_tests()
    yield path
    mt.reset_for_tests()


class TestWhichEntry:

    def test_the_order(self, table):
        piper = _C("Piper", teammate=True)
        settler = _C("Settler")
        assert mt.for_reply(piper, _Room(PLAYER, piper))[:2] == ("follower", "good/one")
        assert mt.for_reply(settler, _Room(PLAYER, settler))[:2] == ("dialogue", "fast/one")
        assert mt.for_reply(piper, _Room(PLAYER, piper, settler))[:2] == ("group", "group/one")
        reyes = _C("Pilot Reyes", game_name="My Pilot")
        # the pilot's model is for the pilot's own replies; with the pilot merely present, another
        # companion's lines must not run on it (they narrated a flight they were not on)
        assert mt.for_reply(piper, _Room(PLAYER, piper, reyes))[:2] == ("group", "group/one")
        assert mt.for_reply(reyes, _Room(PLAYER, piper, reyes))[:2] == ("pilot", "pilot/one")
        fighting = _C("Piper", teammate=True, combat=True)
        assert mt.for_reply(fighting, _Room(PLAYER, fighting, reyes))[:2] == ("combat", "tiny/one")
        assert mt.for_reply(fighting, _Room(PLAYER, fighting), task_now="activity")[:2] == ("activity", "activity/one")
        cait = _C("Cait", teammate=True, combat=True)
        # an add-on's task first, even with someone named under "npc" in it
        assert mt.for_reply(settler, _Room(PLAYER, settler, cait), task_now="activity")[:2] == ("activity", "activity/one")
        assert mt.for_reply(settler, _Room(PLAYER, settler, cait))[:2] == ("npc", "special/one")

    def test_a_companion_not_following_still_counts_as_one(self, table):
        nick = _C("Nick Valentine", faction="companion")
        assert mt.for_reply(nick, _Room(PLAYER, nick))[0] == "follower"

    def test_settings_come_from_the_entry_and_fall_back_to_dialogue(self, table):
        piper = _C("Piper", teammate=True)
        assert mt.for_reply(piper, _Room(PLAYER, piper))[2] == {"max_tokens": 250}        # from dialogue
        fighting = _C("Piper", teammate=True, combat=True)
        assert mt.for_reply(fighting, _Room(PLAYER, fighting))[2] == {"max_tokens": 120}
        cait = _C("Cait", teammate=True)
        assert mt.for_reply(cait, _Room(PLAYER, cait)) == ("npc", "special/one", {"max_tokens": 250})

    def test_an_empty_entry_is_dialogue_s(self, table):
        TABLE2 = dict(TABLE, follower={})
        table.write_text(json.dumps(TABLE2), encoding="utf-8")
        os.utime(table, (time.time() + 5, time.time() + 5))
        piper = _C("Piper", teammate=True)
        assert mt.for_reply(piper, _Room(PLAYER, piper)) == ("follower", "fast/one", {"max_tokens": 250})

    def test_summary_and_recall(self, table):
        assert mt.for_task("summary", "config/sum") == ("sum/one", {"max_tokens": 1000})
        assert mt.for_task("recall", "config/recall") == ("big/one", {})

    def test_a_task_the_table_leaves_out_runs_on_its_dialogue_model_not_config_ini_s(self, tmp_path, monkeypatch):
        path = tmp_path / "t.json"
        path.write_text(json.dumps({"dialogue": {"model": "fast/one"}}), encoding="utf-8")
        monkeypatch.setattr(mt, "PATH", path)
        mt.reset_for_tests()
        assert mt.for_task("summary", "config/sum")[0] == "fast/one"
        assert mt.for_task("recall", "config/recall")[0] == "fast/one"
        assert mt.model_for("dialogue", "config/main") == "fast/one"


class TestTheFile:

    def test_saved_changes_are_read_without_a_restart(self, table):
        piper = _C("Piper", teammate=True)
        assert mt.for_reply(piper, _Room(PLAYER, piper))[1] == "good/one"
        table.write_text(json.dumps(dict(TABLE, follower={"model": "new/one"})), encoding="utf-8")
        os.utime(table, (time.time() + 10, time.time() + 10))
        assert mt.for_reply(piper, _Room(PLAYER, piper))[1] == "new/one"

    def test_no_file_or_a_broken_one_means_config_ini(self, tmp_path, monkeypatch):
        monkeypatch.setattr(mt, "PATH", tmp_path / "absent.json")
        mt.reset_for_tests()
        settler = _C("Settler")
        assert mt.for_reply(settler, _Room(PLAYER, settler)) == ("dialogue", None, {})
        assert mt.for_task("summary", "config/sum") == ("config/sum", {})
        broken = tmp_path / "broken.json"
        broken.write_text("{ not json", encoding="utf-8")
        monkeypatch.setattr(mt, "PATH", broken)
        assert mt.for_reply(settler, _Room(PLAYER, settler)) == ("dialogue", None, {})

    def test_the_shipped_table_is_whole(self):
        # The table a new install starts from (the player's own is stored with the settings, not in the repo):
        # every entry is there and readable.
        data = json.loads(mt.TEMPLATE_PATH.read_text(encoding="utf-8"))
        for task in ("dialogue", "follower", "group", "combat", "pilot", "summary", "recall", "npc"):
            assert task in data
        assert data["dialogue"].get("model")
        assert "max_tokens" not in data["dialogue"]          # config.ini's llm_params (250) as before
        assert data["summary"].get("model") and data["summary"].get("max_tokens") == 1000


class TestWiring:

    def test_every_spoken_reply_goes_through_it_and_the_log_names_the_task(self):
        from src import output_manager
        src = inspect.getsource(output_manager)
        assert "_model_table.for_reply(" in src and '{"params_override": task_params} if task_params else {}' in src
        assert 'f"model {used_model or self.__client.model_name}, task {used_task}"' in src

    def test_the_settings_reach_the_request(self):
        from src.llm import client_base
        src = inspect.getsource(client_base.ClientBase.streaming_call)
        assert "request_params.update(params_override)" in src
        assert "self._provider_rules(request_params, effective_model, base_url)" in src

    def test_summaries_diary_arc_rumours_and_recall(self):
        from src.remember import arc, diary, rumors, summaries
        from src.conversation import conversation
        for mod in (arc, diary, rumors):
            assert '_model_table.for_task("summary"' in inspect.getsource(mod)
        assert '_model_table.for_task("summary"' in inspect.getsource(summaries)
        assert '_model_table.for_task("recall"' in inspect.getsource(conversation)

    def test_the_memory_writers_keep_their_own_token_limit(self):
        # the summary entry's 1000 would cut arcs (4000) and diaries (3000) short
        import contextlib
        from src import model_table
        got = {}

        class C:
            def override_params(self, **kw):
                got.update(kw)
                return contextlib.nullcontext()
        with model_table.with_params(C(), {"max_tokens": 1000, "temperature": 0.5, "stop": ["x"]},
                                     without=("max_tokens", "stop")):
            pass
        assert got == {"temperature": 0.5}
        from src.remember import arc, diary, rumors
        for mod in (arc, diary, rumors):
            assert 'without=("max_tokens", "stop")' in inspect.getsource(mod)

    def test_review_smaller_items(self, tmp_path, monkeypatch):
        import json as _json
        from src.llm.client_base import ClientBase
        from src import output_manager
        # something other than a name where a model id belongs is never sent as the model: the
        # table fails its check, and the check names the place
        path = tmp_path / "t.json"
        path.write_text(_json.dumps({"dialogue": {"model": "fast/one"}, "npc": {"Piper": {"model": 5}}}), encoding="utf-8")
        monkeypatch.setattr(mt, "PATH", path)
        mt.reset_for_tests()
        piper = _C("Piper", teammate=True)
        assert mt.for_reply(piper, _Room(PLAYER, piper))[:2] == ("follower", None)     # no table: the client's own
        assert any(p.startswith("npc.Piper.model:") for p in mt.check(path))
        # a dedicated summary endpoint keeps the model it was built with
        class Dedicated:
            dedicated_summary_endpoint = True
        assert mt.for_task("summary", "local/model", client=Dedicated()) == (None, {})
        # an unreadable file is no table
        path.write_text("{broken", encoding="utf-8")
        mt.reset_for_tests()
        assert mt.loaded() is False
        assert "if _model_table.loaded():" in inspect.getsource(output_manager)
        # the group floor comes after the table's settings
        src = inspect.getsource(ClientBase.streaming_call)
        assert src.index("request_params.update(params_override)") < src.index("max(request_params.get(\"max_tokens\")")

    def test_the_provider_order_follows_the_model_of_each_call(self):
        from src.llm.client_base import ClientBase
        fake = ClientBase.__new__(ClientBase)
        fake._base_url = "https://openrouter.ai/api/v1"
        main_was_anthropic = {"extra_body": {"provider": {"order": ["Anthropic"], "zdr": True}}}
        out = ClientBase._provider_rules(fake, main_was_anthropic, "google/gemma-4-31b-it")
        assert out["extra_body"]["provider"] == {"zdr": True}
        assert main_was_anthropic["extra_body"]["provider"]["order"] == ["Anthropic"]      # not changed in place
        other = {"extra_body": {"provider": {"order": ["Azure"]}}}
        out = ClientBase._provider_rules(fake, other, "anthropic/claude-sonnet-5")
        assert out["extra_body"]["provider"]["order"] == ["Anthropic"]

    def test_an_anthropic_model_picked_per_call_goes_to_anthropic(self):
        from src.llm.client_base import ClientBase
        fake = ClientBase.__new__(ClientBase)
        fake._base_url = "https://openrouter.ai/api/v1"
        params = {"max_tokens": 250, "extra_body": {"provider": {"sort": "latency"}}}
        out = ClientBase._provider_rules(fake, params, "anthropic/claude-sonnet-5")
        assert out["extra_body"]["provider"] == {"sort": "latency", "order": ["Anthropic"]}
        assert params["extra_body"]["provider"] == {"sort": "latency"}               # the shared copy untouched
        assert ClientBase._provider_rules(fake, params, "meta-llama/llama-3.3-70b-instruct") is params


class TestTemperaturePerCharacter:
    """Each character can have their own temperature; in a group, the average of everyone, so a
    calm character joining makes a wild one's conversation more sensible."""

    def _table(self, tmp_path, monkeypatch, npc, follower=None, group=None):
        t = dict(TABLE, npc=npc)
        if follower is not None:
            t["follower"] = follower
        if group is not None:
            t["group"] = group
        path = tmp_path / "t.json"
        path.write_text(json.dumps(t), encoding="utf-8")
        monkeypatch.setattr(mt, "PATH", path)
        mt.reset_for_tests()

    def test_one_on_one_each_gets_their_own_and_keeps_the_task_model(self, tmp_path, monkeypatch):
        self._table(tmp_path, monkeypatch, {"Cait": {"temperature": 1.0}, "Nick Valentine": {"temperature": 0.1}})
        cait, nick = _C("Cait", teammate=True), _C("Nick Valentine", teammate=True)
        task, model, params = mt.for_reply(cait, _Room(PLAYER, cait))
        assert (task, model, params["temperature"]) == ("follower", "good/one", 1.0)
        assert mt.for_reply(nick, _Room(PLAYER, nick))[2]["temperature"] == 0.1

    def test_a_group_takes_the_average_and_others_count_at_the_normal_temperature(self, tmp_path, monkeypatch):
        self._table(tmp_path, monkeypatch, {"Cait": {"temperature": 1.0}, "Nick Valentine": {"temperature": 0.1}})
        cait, nick, settler = _C("Cait", teammate=True), _C("Nick Valentine", teammate=True), _C("Settler")
        task, model, params = mt.for_reply(cait, _Room(PLAYER, cait, nick))
        assert (task, model, params["temperature"]) == ("group", "group/one", 0.55)
        assert mt.for_reply(cait, _Room(PLAYER, cait, nick, settler))[2]["temperature"] == round((1.0 + 0.1 + 1.0) / 3, 2)
        assert "temperature" not in mt.for_reply(settler, _Room(PLAYER, settler))[2]   # nobody has one: unchanged

    def test_the_normal_temperature_is_the_entry_s_when_it_has_one(self, tmp_path, monkeypatch):
        self._table(tmp_path, monkeypatch, {"Nick Valentine": {"temperature": 0.1}},
                    follower={"model": "good/one", "temperature": 0.7}, group={"model": "group/one", "temperature": 0.7})
        nick, cait = _C("Nick Valentine", teammate=True), _C("Cait", teammate=True)
        assert mt.for_reply(cait, _Room(PLAYER, cait))[2]["temperature"] == 0.7
        assert mt.for_reply(nick, _Room(PLAYER, nick, cait))[2]["temperature"] == 0.4

    def test_an_npc_entry_is_always_an_object(self, tmp_path, monkeypatch):
        # one shape: a plain model name is refused by the check
        assert mt.problems(dict(TABLE, npc={"Cait": "special/one"})) == ["npc.Cait: 'special/one' is not of type 'object'"]

    def test_a_model_alone_and_a_model_with_settings_both_pick_the_model(self, tmp_path, monkeypatch):
        self._table(tmp_path, monkeypatch, {"Cait": {"model": "special/one"}, "Nick Valentine": {"model": "nick/one", "temperature": 0.1}})
        cait, nick = _C("Cait", teammate=True), _C("Nick Valentine", teammate=True)
        assert mt.for_reply(cait, _Room(PLAYER, cait))[:2] == ("npc", "special/one")
        assert mt.for_reply(nick, _Room(PLAYER, nick)) == ("npc", "nick/one", {"max_tokens": 250, "temperature": 0.1})


class TestANewInstall:

    def test_recaps_are_answered_by_the_model_that_writes_the_summaries(self, tmp_path, monkeypatch):
        """A recap (the player asks what was said before) was sent to the dearest model in the table, Claude Opus,
        on every new install. It is the same kind of work as a summary and goes to the same model."""
        path = tmp_path / "model_table.json"
        monkeypatch.setattr(mt, "PATH", path)
        mt.reset_for_tests()
        try:
            assert mt.ensure_exists(path)
            recall, summary = mt.model_for("recall", path=path), mt.model_for("summary", path=path)
            assert recall == summary and "opus" not in recall.lower()
        finally:
            mt.reset_for_tests()
