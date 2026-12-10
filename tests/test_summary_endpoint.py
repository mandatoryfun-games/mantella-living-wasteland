"""Summaries can be sent somewhere other than the dialogue model.

A summary is the distilled, persisted content of an entire conversation -
the most sensitive text the system produces, and the least
latency-sensitive, since it runs after the conversation has ended. That
makes it the natural thing to keep on your own hardware while dialogue
carries on through whatever cloud model you like.

`model_override` was not enough for this: it swaps the model NAME on the one
client, so the base URL and key stay whatever the dialogue model uses. This
adds an optional second endpoint.

Two rules matter more than the feature itself:

  * It is OFF by default. An unset `summary_llm_api` behaves exactly as
    before, so nobody else's install changes and the shipped configuration
    keeps its zero-data-retention routing.

  * When it IS set, it FAILS CLOSED. If the local box is asleep, the summary
    is skipped - never quietly re-sent to the cloud, which would leak the
    exact text the setting exists to keep at home.
"""
import types

import pytest


def make_config(**overrides):
    config = types.SimpleNamespace(
        summary_llm_api="",
        summary_llm_key_file="",
        summary_model="",
        llm="dialogue-model",
        llm_params={"extra_body": {"provider": {"zdr": True}}},
        custom_token_count=4096,
        memory_prompt="prompt",
        resummarize_prompt="prompt",
        memory_prompt_datetime_prefix=False,
        # message_thread reads these when a summary thread is built.
        narration_indicators=[],
        narration_handling="",
    )
    for key, value in overrides.items():
        setattr(config, key, value)
    return config


class TestOffByDefault:
    """Anyone else's install must be untouched by this existing."""

    def test_no_second_client_when_unset(self):
        from src.remember.summary_endpoint import build_summary_client
        assert build_summary_client(make_config(), "KEY.txt") is None

    def test_whitespace_counts_as_unset(self):
        from src.remember.summary_endpoint import build_summary_client
        assert build_summary_client(make_config(summary_llm_api="   "), "KEY.txt") is None

    def test_a_table_without_a_summary_server_means_none(self, tmp_path, monkeypatch):
        import json
        from src import model_table
        path = tmp_path / "model_table.json"
        path.write_text(json.dumps({"dialogue": {"model": "fast/one"}, "summary": {"model": "sum/one"}}), encoding="utf-8")
        monkeypatch.setattr(model_table, "PATH", path)
        model_table.reset_for_tests()
        config = make_config(summary_llm_api="http://old")
        model_table.apply_to_config(config)
        assert config.summary_llm_api == ""


class TestWhenItIsSet:

    def test_a_client_is_built_for_the_named_endpoint(self, monkeypatch):
        from src.remember import summary_endpoint
        captured = {}

        class FakeClient:
            def __init__(self, api_url, llm, llm_params, custom_token_count,
                         secret_key_files):
                captured.update(api_url=api_url, llm=llm,
                                keys=secret_key_files)

        monkeypatch.setattr(summary_endpoint, "ClientBase", FakeClient)
        config = make_config(summary_llm_api="http://192.168.1.40:8080/v1",
                             summary_model="local-8b")
        client = summary_endpoint.build_summary_client(config, "KEY.txt")

        assert client is not None
        assert captured["api_url"] == "http://192.168.1.40:8080/v1"
        assert captured["llm"] == "local-8b"

    def test_it_falls_back_to_the_main_key_file(self, monkeypatch):
        from src.remember import summary_endpoint
        captured = {}

        class FakeClient:
            def __init__(self, api_url, llm, llm_params, custom_token_count,
                         secret_key_files):
                captured["keys"] = secret_key_files

        monkeypatch.setattr(summary_endpoint, "ClientBase", FakeClient)
        summary_endpoint.build_summary_client(
            make_config(summary_llm_api="http://localbox:8080/v1"), "KEY.txt")
        assert "KEY.txt" in captured["keys"]

    def test_a_local_endpoint_without_a_key_is_not_an_error(self, monkeypatch):
        from src.remember import summary_endpoint
        monkeypatch.setattr(summary_endpoint, "ClientBase",
                            lambda **kw: types.SimpleNamespace())
        config = make_config(summary_llm_api="http://192.168.1.40:8080/v1",
                             summary_llm_key_file="")
        assert summary_endpoint.build_summary_client(config, "") is not None

    def test_a_broken_endpoint_setting_does_not_crash_startup(self, monkeypatch):
        from src.remember import summary_endpoint

        def explode(**kwargs):
            raise RuntimeError("no such host")

        monkeypatch.setattr(summary_endpoint, "ClientBase", explode)
        config = make_config(summary_llm_api="http://nowhere:9999/v1")
        # Returns nothing and logs; a bad setting must not stop Mantella.
        assert summary_endpoint.build_summary_client(config, "KEY.txt") is None


class TestItFailsClosed:
    """The whole point is that this text does not leave the machine."""

    def test_a_dedicated_endpoint_is_used_instead_of_the_main_client(self):
        from src.remember.summary_endpoint import summary_client_for
        main = types.SimpleNamespace(name="main")
        dedicated = types.SimpleNamespace(name="dedicated")
        assert summary_client_for(main, dedicated) is dedicated

    def test_without_one_the_main_client_is_used(self):
        from src.remember.summary_endpoint import summary_client_for
        main = types.SimpleNamespace(name="main")
        assert summary_client_for(main, None) is main

    def test_a_configured_endpoint_that_failed_to_build_never_uses_the_cloud(self):
        # This is the trap: the user asked for local, the local box was
        # unreachable at startup, and falling back would send the very text
        # they wanted kept at home.
        from src.remember.summary_endpoint import summary_client_for
        main = types.SimpleNamespace(name="main")
        assert summary_client_for(main, None, was_configured=True) is None

    def test_no_client_means_no_summary_rather_than_a_cloud_summary(self):
        from src.remember.summary_endpoint import summary_client_for
        assert summary_client_for(None, None, was_configured=True) is None


class TestSummariesUsesIt:
    """Wiring: the setting has to actually reach the code that writes."""

    def test_summarize_uses_the_dedicated_client(self):
        from src.remember.summaries import Summaries
        import inspect
        source = inspect.getsource(Summaries.summarize_conversation)
        assert "__summary_client" in source,             "summaries still go through the dialogue client"

    def test_no_summary_is_written_when_the_endpoint_is_gone(self, monkeypatch):
        # Fails closed: the user asked for local, local is unreachable, so
        # nothing is written - and nothing is sent to the cloud instead.
        from src.remember.summaries import Summaries
        summaries = Summaries.__new__(Summaries)
        summaries._Summaries__summary_client = None
        summaries._Summaries__config = make_config()
        result = Summaries.summarize_conversation(
            summaries, "some conversation text", "prompt", "Piper")
        assert result == ""

    def test_the_endpoint_is_reported_at_startup(self):
        import inspect
        from src.remember import summary_endpoint
        source = inspect.getsource(summary_endpoint.build_summary_client)
        assert "logger" in source


class TestEveryMemoryWriterUsesIt:
    """Conversation summaries are not the only distilled record kept.

    Diary entries, character arcs and rumours are all generated from stored
    conversation text and all persist. The setting is described as covering
    memory consolidation, so all of them have to honour it - otherwise the
    text is kept local by one path and sent to the cloud by three others.
    """

    def test_the_consolidators_are_given_the_summary_client(self):
        import inspect
        from src.remember.summaries import Summaries
        source = inspect.getsource(Summaries.__init__)
        for writer in ("DiaryConsolidator", "ArcConsolidator", "RumorGenerator"):
            line = next(l for l in source.splitlines() if writer + "(" in l)
            assert "__summary_client" in line,                 f"{writer} still writes through the dialogue client: {line.strip()}"

    def test_consolidation_is_disabled_when_the_endpoint_is_gone(self):
        # Fail closed applies to all of them, not just summaries.
        import inspect
        from src.remember.summaries import Summaries
        source = inspect.getsource(Summaries.__init__)
        guard = next(l for l in source.splitlines() if "_memory_ready =" in l)
        assert "__summary_client is not None" in guard, guard
        for writer in ("DiaryConsolidator", "ArcConsolidator", "RumorGenerator"):
            line = next(l for l in source.splitlines() if writer + "(" in l)
            assert "_memory_ready" in line, f"{writer} is built unguarded"


class TestSummariesStillGoThroughZeroDataRetention:
    """The shipped default. With no dedicated endpoint configured, summaries
    use the dialogue client - which means they inherit its llm_params, and
    that is where the OpenRouter `zdr` routing directive lives.

    This is asserted rather than assumed: `model_override` swaps the model
    name only, so it would be easy to believe the provider rules travel with
    the model. They travel with the CLIENT, and these tests pin that.
    """

    def _client_recording_params(self):
        import types
        sent = {}

        class FakeClient:
            def override_params(self, **kwargs):
                import contextlib
                return contextlib.nullcontext()

            def request_call(self, messages, model_override=None, timeout=None):
                sent["model"] = model_override
                sent["params"] = self.request_params
                return "a summary"

        client = FakeClient()
        client.request_params = {"extra_body": {"provider": {"zdr": True,
                                                             "sort": "latency"}}}
        return client, sent

    def test_the_default_uses_the_dialogue_client(self):
        from src.remember.summary_endpoint import build_summary_client, summary_client_for
        config = make_config()                      # summary_llm_api unset
        main = object()
        dedicated = build_summary_client(config, "KEY.txt")
        assert dedicated is None
        assert summary_client_for(main, dedicated, was_configured=False) is main

    def test_the_summary_call_carries_the_providers_zdr_flag(self):
        from src.remember.summaries import Summaries
        client, sent = self._client_recording_params()
        summaries = Summaries.__new__(Summaries)
        summaries._Summaries__summary_client = client
        summaries._Summaries__config = make_config()
        summaries._Summaries__summary_model = "deepseek/deepseek-v3.2"
        summaries.loglevel = 28

        out = Summaries.summarize_conversation(
            summaries, "a long enough conversation to summarise", "prompt", "Piper")

        assert out
        assert sent["model"] == "deepseek/deepseek-v3.2"
        assert sent["params"]["extra_body"]["provider"]["zdr"] is True,             "summaries left OpenRouter's zero-retention routing behind"

    def test_openrouter_keeps_its_provider_rules_if_a_url_is_given(self):
        # Pointing the setting at OpenRouter explicitly must not strip them.
        from src.remember.summary_endpoint import _params_for
        params = {"extra_body": {"provider": {"zdr": True}}}
        kept = _params_for("https://openrouter.ai/api/v1", params)
        assert kept["extra_body"]["provider"]["zdr"] is True

    def test_a_local_endpoint_does_not_receive_them(self):
        from src.remember.summary_endpoint import _params_for
        params = {"max_tokens": 250,
                  "extra_body": {"provider": {"zdr": True, "sort": "latency"}}}
        stripped = _params_for("http://192.168.1.40:8080/v1", params)
        assert "provider" not in stripped.get("extra_body", {})
        assert stripped["max_tokens"] == 250, "unrelated settings were lost"

    def test_stripping_does_not_mutate_the_dialogue_params(self):
        from src.remember.summary_endpoint import _params_for
        params = {"extra_body": {"provider": {"zdr": True}}}
        _params_for("http://localbox:8080/v1", params)
        assert params["extra_body"]["provider"]["zdr"] is True,             "dialogue lost its own zdr routing as a side effect"
