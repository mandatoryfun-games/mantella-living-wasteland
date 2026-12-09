"""Replay a recorded game session against a running Mantella, offline.

Recording captures what the game sent; this sends it back. Because every
request goes through one endpoint, replaying the sequence exercises the real
request handling, the real conversation state machine and the real prompt
building - in the real order.

The order is the whole value. A conversation is a state machine spread
across many requests, and the bugs that survive unit testing are the ones
that need two calls in a row, or a hang-up then a redial, or a silence
arriving at the wrong moment.

What gets compared is a normalised trace rather than the raw reply. An NPC's
words come from a model and a voiceline path carries a timestamp; neither is
stable between runs and neither is what breaks. The shape of the exchange -
reply type, speaker, actions - is both.
"""
from __future__ import annotations

from typing import Any, Iterable

from src.http.communication_constants import communication_constants as comm_consts
from src.wire_recorder import Exchange

# Everything in a reply that is worth comparing. Deliberately short: adding
# the model's prose here would make every replay fail for no reason.
_ACTION_KEY = comm_consts.KEY_ACTOR_ACTIONS


def trace_of(reply: dict[str, Any] | None) -> dict[str, Any]:
    """Reduce one reply to the part that should not change between runs."""
    reply = reply if isinstance(reply, dict) else {}
    actions = reply.get(_ACTION_KEY) or []
    if isinstance(actions, str):
        actions = [actions]
    return {
        "reply_type": reply.get(comm_consts.KEY_REPLYTYPE),
        "speaker": reply.get(comm_consts.KEY_ACTOR_SPEAKER),
        "actions": sorted(
            a.get("identifier") if isinstance(a, dict) else a for a in actions
        ),
    }


def replay(client, exchanges: Iterable[Exchange], url: str = "/mantella") -> list[dict]:
    """Send every recorded request through `client`, in order.

    Returns one trace entry per exchange. `client` is anything with a
    requests-style `post(url, json=...)` - in tests, FastAPI's TestClient.
    """
    trace: list[dict] = []
    for exchange in exchanges:
        response = client.post(url, json=exchange.request)
        try:
            reply = response.json()
        except Exception:
            reply = {}
        trace.append(trace_of(reply))
    return trace


def compare(recorded: Iterable[Exchange], replayed: list[dict]) -> list[str]:
    """Differences between what the game got then and what it gets now.

    Reported rather than raised, so one replay lists every divergence
    instead of stopping at the first.
    """
    problems: list[str] = []
    recorded = list(recorded)
    if len(recorded) != len(replayed):
        problems.append(f"{len(recorded)} exchanges recorded, "
                        f"{len(replayed)} replayed")
    for exchange, now in zip(recorded, replayed):
        then = trace_of(exchange.response)
        if then != now:
            problems.append(f"exchange {exchange.seq}: was {then}, now {now}")
    return problems
