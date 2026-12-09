"""Models and the servers they run on are set in one place, data/model_table.json.

An entry can name its own server ("api": a service name or a URL) next to its model, so one kind of call can run
on a local model while everything else stays on the main service. config.ini has no model settings; the
start-up settings the clients are built from follow the table, and there is no start without one.
"""
import asyncio
import json
import types
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.usefixtures("an_addon_task")

from src import model_table as mt
from src.llm.client_base import ClientBase
from src.llm.message_thread import message_thread
from src.llm.sentence_queue import SentenceQueue
from src.output_manager import ChatManager

LOCAL = "http://192.168.1.20:5001/v1"


@pytest.fixture
def table_path(tmp_path, monkeypatch):
    path = tmp_path / "model_table.json"
    monkeypatch.setattr(mt, "PATH", path)
    mt.reset_for_tests()
    yield path
    mt.reset_for_tests()


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    mt.reset_for_tests()


class TestTheTableIsRequired:
    """The table is the one place models are set. A missing or broken one stops the start; nothing
    stands in for it - a broken table used to put every model on a built-in default while the log said
    config.ini's models were in use."""

    def test_a_missing_table_is_named(self, table_path):
        problems = mt.check(table_path)
        assert problems and "missing" in problems[0]

    def test_a_broken_table_sets_no_model_and_fails_the_check(self, table_path):
        table_path.write_text('{"dialogue": {"model": "fast/one",}', encoding="utf-8")
        mt.reset_for_tests()
        cfg = types.SimpleNamespace()
        mt.apply_to_config.__wrapped__(cfg)              # the real one: tests get a stand-in model (conftest)
        assert cfg.llm is None
        assert mt.check(table_path) and "not readable JSON" in mt.check(table_path)[0]

    def test_a_valid_table_sets_its_model(self, table_path):
        _write(table_path, {"dialogue": {"model": "fast/one"}})
        cfg = types.SimpleNamespace()
        mt.apply_to_config(cfg)
        assert cfg.llm == "fast/one" and mt.check(table_path) == []


class TestTheSchema:
    """schemas/model_table.schema.json: checked when the server starts and on every save."""

    def test_entries_with_their_own_servers_pass_it(self, table_path):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"}, "activity": {"model": "activity/one"},
                            "summary": {"api": LOCAL, "model": "sum/one"}, "function": {"model": "tools/one"}})
        assert mt.check(table_path) == []
        _write(table_path, {"dialogue": {"model": "fast/one"}, "npc": {"MacCready": "fast/one"}})
        assert mt.check(table_path) != []                         # an npc entry is settings, not a name

    def test_each_problem_is_named_where_it_is(self):
        bad = {"dialogue": {"model": "fast/one"}, "combt": {}, "activity": {"model": LOCAL},
               "npc": {"Nick": {"temprature": 0.1}}, "follower": {"temperature": 3}}
        found = mt.problems(bad)
        assert any(p.startswith("(top level): unknown name 'combt'") for p in found), found
        assert any(p.startswith("activity.model:") and "\"api\"" in p for p in found), found
        assert any(p.startswith("npc.Nick: unknown name 'temprature'") for p in found), found
        assert any(p.startswith("follower.temperature:") for p in found), found
        assert mt.problems({"follower": {}}) == ["(top level): 'dialogue' is a required property"]

    def test_an_entry_of_a_pack_no_longer_installed_is_kept_and_not_used(self, table_path):
        # a pack's own task stays in the table when the pack is taken out: the table was refused whole, no model
        # was set, and nobody answered - removing a pack must leave everything else working
        left = {"dialogue": {"model": "fast/one"}, "story": {"api": LOCAL, "model": "alt/one", "temperature": 1.1}}
        assert mt.problems(left) == []
        assert mt.unused(left) == ["story"]
        _write(table_path, left)
        assert mt.model_for("dialogue") == "fast/one"
        assert mt.raw(table_path)["story"]["model"] == "alt/one"         # kept for when the pack is back
        # it must still be an entry, and a near miss of a known name is still a typo
        assert any(p.startswith("story: unknown name 'temprature'") for p in mt.problems(
            {"dialogue": {"model": "fast/one"}, "story": {"temprature": 1.1}}))
        assert any("unknown name 'follwer'" in p for p in mt.problems(
            {"dialogue": {"model": "fast/one"}, "follwer": {"model": "x/one"}}))
        assert mt.unused({"dialogue": {"model": "fast/one"}, "activity": {"model": "a/one"}}) == []

    def test_a_bad_save_mid_session_keeps_the_table_as_it_was(self, table_path):
        _write(table_path, {"dialogue": {"model": "fast/one"}})
        assert mt.model_for("dialogue") == "fast/one"
        import os, time
        table_path.write_text(json.dumps({"dialogue": {"modle": "typo/one"}}), encoding="utf-8")
        os.utime(table_path, (time.time() + 5, time.time() + 5))
        assert mt.model_for("dialogue") == "fast/one"
        table_path.write_text(json.dumps({"dialogue": {"model": "new/one"}}), encoding="utf-8")
        os.utime(table_path, (time.time() + 10, time.time() + 10))
        assert mt.model_for("dialogue") == "new/one"

    def test_the_table_a_new_install_starts_from_passes_it(self):
        assert mt.check(mt.TEMPLATE_PATH) == []


class TestTheStartUpSettingsFollowTheTable:

    def test_main_service_vision_tools_and_summary_server(self, table_path):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"},
                            "summary": {"api": LOCAL, "model": "local/sum", "key_file": "LOCAL_KEY.txt"},
                            "vision": {}, "function": {"model": "tools/one"}})
        cfg = types.SimpleNamespace(llm="config/main", custom_vision_model=True)
        mt.apply_to_config(cfg)
        assert (cfg.llm_api, cfg.llm) == ("OpenRouter", "fast/one")
        assert (cfg.summary_llm_api, cfg.summary_llm_key_file, cfg.summary_model) == (LOCAL, "LOCAL_KEY.txt", "local/sum")
        assert cfg.custom_vision_model is False                       # an empty entry = the main model
        assert (cfg.custom_function_model, cfg.function_llm, cfg.function_llm_api) == (True, "tools/one", "OpenRouter")
        assert cfg.summary_recall_model == "fast/one"                 # no recall entry: dialogue's model

    def test_a_summary_server_that_is_the_main_service_is_no_separate_server(self, table_path):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"},
                            "summary": {"api": "openrouter", "model": "sum/one"}})
        cfg = types.SimpleNamespace(summary_llm_api="http://old")
        mt.apply_to_config(cfg)
        assert cfg.summary_llm_api == ""

    def test_an_address_written_as_the_model_is_never_sent_as_one(self, table_path):
        _write(table_path, {"dialogue": {"model": "fast/one"}, "activity": {"model": LOCAL}})
        piper = types.SimpleNamespace(name="Piper", prompt_name="Piper", game_name="Piper", is_player_character=False,
                                      is_in_combat=False, is_teammate=True)
        room = types.SimpleNamespace(get_all_characters=lambda: [piper])
        assert mt.for_reply(piper, room, task_now="activity")[1] != LOCAL
        assert any(p.startswith("activity.model:") for p in mt.check(table_path))

    def test_which_services_the_table_uses(self, table_path):
        # OpenRouter's model list (context lengths, which models take images) is fetched at start only
        # when some entry's calls go there
        _write(table_path, {"dialogue": {"api": "http://192.168.1.20:5001/v1", "model": "local/one"}})
        assert not mt.uses_service("openrouter")
        _write(table_path, {"dialogue": {"api": "http://192.168.1.20:5001/v1", "model": "local/one"},
                            "summary": {"api": "OpenRouter", "model": "sum/one"}})
        assert mt.uses_service("openrouter")
        _write(table_path, {"dialogue": {"model": "fast/one"}})
        assert mt.uses_service("openrouter")                        # no api = the default service

    def test_memory_stays_off_without_its_own_entry(self, table_path):
        _write(table_path, {"dialogue": {"model": "fast/one"}})
        assert mt.for_task("memory")[0] is None
        _write(table_path, {"dialogue": {"model": "fast/one"}, "memory": {"model": "mem/one"}})
        assert mt.for_task("memory")[0] == "mem/one"


class TestOneCallToAnotherServer:

    def _client(self):
        return ClientBase("OpenRouter", "main/model", {"max_tokens": 250, "extra_body": {"provider": {"sort": "latency"}}},
                          8192, ["NO_SUCH_KEY_FILE.txt"])

    def test_a_url_or_a_service_name_routes_and_the_own_server_does_not(self):
        c = self._client()
        assert c._route(LOCAL) == (LOCAL, "abc123")                    # a local server needs no key
        assert c._route("OpenRouter") is None and c._route(None) is None

    def test_openrouter_only_fields_stay_off_another_server(self):
        params = {"max_tokens": 250, "extra_body": {"provider": {"sort": "latency"}, "usage": {"include": True},
                                                    "reasoning": {"enabled": False}}}
        out = ClientBase._params_for_server(params, LOCAL)
        assert out == {"max_tokens": 250, "extra_body": {"reasoning": {"enabled": False}}}
        assert ClientBase._params_for_server(params, "https://openrouter.ai/api/v1") is params


class RecordingClient:
    """Answers nothing from the entry's own server, a line from the main one."""

    def __init__(self):
        self.calls = []

    async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None,
                             params_override=None, api_override=None, key_file_override=None):
        self.calls.append((model_override, api_override))
        if api_override:
            return
        yield ("content", "Right here with you.")
        await asyncio.sleep(0)

    def get_count_tokens(self, text):
        return len(str(text).split())

    def is_too_long(self, messages, token_limit_percent):
        return False


class TestAnAddonTaskOnALocalServer:

    def _manager(self, default_config, fake_tts, monkeypatch, client):
        fake_tts.synthesize = MagicMock(return_value="mock_audio_file.wav")
        monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
        monkeypatch.setattr("src.addons.model_task_now", lambda: "activity")
        self.slept = []
        monkeypatch.setattr("src.output_manager.time.sleep", lambda s: self.slept.append(s))
        monkeypatch.setattr("src.output_manager._AWAY_DOWN_UNTIL", {})
        return ChatManager(default_config, fake_tts, client)

    def test_a_server_that_gave_nothing_is_left_alone_for_a_while(
            self, table_path, default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
            example_characters_pc_to_npc):
        """Switched off, it was asked again on every reply, and each reply waited on it before the main
        service answered."""
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"},
                            "activity": {"api": LOCAL, "model": "local/rp"}})
        client = RecordingClient()
        manager = self._manager(default_config, fake_tts, monkeypatch, client)
        for _ in range(2):
            asyncio.run(manager.process_response(example_skyrim_npc_character, SentenceQueue(),
                                                 message_thread(default_config, None), example_characters_pc_to_npc,
                                                 [], tools=None))
        assert [api for _, api in client.calls] == [LOCAL, None, None]
        assert self.slept == [], "the switch to the main service waited"

    def test_it_is_asked_again_later(
            self, table_path, default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
            example_characters_pc_to_npc):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"},
                            "activity": {"api": LOCAL, "model": "local/rp"}})
        client = RecordingClient()
        manager = self._manager(default_config, fake_tts, monkeypatch, client)
        monkeypatch.setattr("src.output_manager.AWAY_RETRY_SECONDS", -1.0)
        for _ in range(2):
            asyncio.run(manager.process_response(example_skyrim_npc_character, SentenceQueue(),
                                                 message_thread(default_config, None), example_characters_pc_to_npc,
                                                 [], tools=None))
        assert [api for _, api in client.calls] == [LOCAL, None, LOCAL, None]

    def test_goes_to_that_server_and_to_the_main_one_when_it_gives_nothing(
            self, table_path, default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
            example_characters_pc_to_npc):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"},
                            "activity": {"api": LOCAL, "model": "local/rp"}})
        client = RecordingClient()
        manager = self._manager(default_config, fake_tts, monkeypatch, client)
        queue = SentenceQueue()
        asyncio.run(manager.process_response(example_skyrim_npc_character, queue, message_thread(default_config, None),
                                             example_characters_pc_to_npc, [], tools=None))
        assert client.calls[0] == ("local/rp", LOCAL)
        assert client.calls[1] == ("fast/one", None)
        from tests.test_output_manager import get_sentence_list_from_queue
        spoken = " ".join(s.content.text.strip() for s in get_sentence_list_from_queue(queue))
        assert "Right here with you." in spoken

    def test_an_entry_on_the_main_service_is_no_route(
            self, table_path, default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
            example_characters_pc_to_npc):
        _write(table_path, {"dialogue": {"api": "OpenRouter", "model": "fast/one"}, "activity": {"model": "activity/one"}})
        client = RecordingClient()
        manager = self._manager(default_config, fake_tts, monkeypatch, client)
        asyncio.run(manager.process_response(example_skyrim_npc_character, SentenceQueue(),
                                             message_thread(default_config, None), example_characters_pc_to_npc, [], tools=None))
        assert client.calls == [("activity/one", None)]
