"""Second batch of fixes from a log review."""


def test_a_caller_beside_the_player_is_framed_as_present():
    from src.callee_context import describe_callee
    near = describe_callee("name:Pilot Reyes|at:Sanctuary|ws:Commonwealth|km:0")
    assert "right here with you" in near and "other end of the radio" not in near
    far = describe_callee("name:Pilot Reyes|at:Sanctuary|ws:Commonwealth|km:3.2")
    assert "other end of the radio" in far


def test_empty_other_fact_renders_nothing():
    from src.remember.graph_reader import render
    assert render("Piper Wright", "other", "Sebastian", None, 0) == ""
    assert render("Piper Wright", "other", None, "runs the paper", 0).startswith("Piper Wright: runs the paper")


def test_pilot_is_told_which_orders_exist_and_not_to_invent_numbers():
    from src.pilot_chart import describe_chart
    text = describe_chart("fuel:58|hull:100|state:2")
    assert "the only orders the aircraft takes are" in text and "switching to manual" in text
    assert "nearest thing to hovering is patrolling over this spot" in text
    assert "Never make up a number" in text


def test_the_stream_open_is_capped():
    import inspect
    from src.llm import client_base
    assert client_base.OPEN_STREAM_TIMEOUT_SECONDS == 20.0
    src = inspect.getsource(client_base)
    assert "asyncio.wait_for(async_client.chat.completions.create(" in src
    # stalled turns: a stall is known well before 15 s, and the warning
    # names the model that was asked, not the config default
    assert client_base.FIRST_CHUNK_TIMEOUT_SECONDS == 15.0
    assert "first_chunk_timeout = FIRST_CHUNK_TIMEOUT_SECONDS" in src
    assert "0 chunks (finish_reason={last_finish_reason}, model={effective_model})" in src


def test_a_new_callers_opening_is_heard_out():
    import inspect
    from src.conversation import conversation
    src = inspect.getsource(conversation)
    assert "self._opener_until = time.time() + OPENER_PROTECT_SECONDS" in src
    assert src.count("and not self._hearing_out_opener()") == 2
