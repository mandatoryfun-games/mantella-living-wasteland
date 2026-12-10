"""Real replies, replayed through the real pipeline at several chunkings.

tests/fixtures/real_replies.json holds what the models actually wrote back
in game (tools/replay_fixtures.py pulls them from the log). Each is streamed through the
accumulator and the full ChatManager pipeline whole, by word, by three characters and by
one. The outcome - who gets each order, what is spoken by whom - must not depend on where
the chunks break, and every token must land with the character whose "Name:" it was
written under. Two real token mix-ups between companions were both chunk-dependent; neither hand-written fixture had the shape of the real reply.
"""
import json
import pathlib
import re

import pytest

from src import outfit_orders
from src.characters_manager import Characters
from src.http.communication_constants import communication_constants as cc
from src.llm.output.sentence_accumulator import sentence_accumulator
from tests.test_reply_behaviour import chunkings, companion, pipeline, by_ref  # noqa: F401  (fixture + helpers)

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "real_replies.json"
REPLIES = json.loads(FIXTURE.read_text(encoding="utf-8"))["replies"] if FIXTURE.exists() else []
TOKEN = re.compile(r"\[\s*(wear|put on|remove|take off|use|eat|drink|give|mood)\s*:[^\]\n]*\]", re.I)

WORN = "body:Vault 111 Jumpsuit|armor:Combat Armor Chest Piece,Combat Armor Left Arm|head:Combat Armor Helmet"
INVENTORY = ("apparel:Vault 111 Jumpsuit,Combat Armor Chest Piece,Combat Armor Left Arm,Combat Armor Helmet,Red Dress,"
             "Flight Helmet|aid:Stimpak x3,Nuka-Cola x2,RadAway")


def _ids(reply: dict) -> str:
    return reply["when"].replace(" ", "_")


def expected_writers(text: str, names: list[str], speaker: str) -> list[str]:
    """Per token, the last "Name:" label before it in the text, else the active speaker."""
    out = []
    for m in TOKEN.finditer(text):
        before = text[:m.start()]
        writer = speaker
        for lm in sentence_accumulator.LABEL.finditer(before):
            label = lm.group(1).strip()
            if label in names:
                writer = label
        out.append(writer)
    return out


@pytest.mark.parametrize("reply", REPLIES, ids=_ids)
def test_the_writer_of_each_token_does_not_depend_on_the_chunking(reply):
    names = reply["names"] or ["Companion"]
    speaker = names[0]
    want = expected_writers(reply["text"], names, speaker)
    for how, chunks in chunkings(reply["text"]).items():
        toks = []
        a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append, names=names)
        for c in chunks:
            a.accumulate(c)
        got = [w if w in names else speaker for w in (s or speaker for s in a.token_speakers)]
        assert len(toks) == len(want), (how, toks)
        assert got == want, (how, got, want, reply["text"][:200])


@pytest.fixture
def cast(example_skyrim_player_character):
    def make(names: list[str]) -> Characters:
        chars = Characters()
        chars.add_or_update_character(example_skyrim_player_character)
        for i, n in enumerate(names):
            chars.add_or_update_character(companion(n, f"{0x2000 + i:08X}", WORN, INVENTORY, f"0x{10 + i}"))
        return chars
    return make


@pytest.mark.parametrize("reply", [r for r in REPLIES if TOKEN.search(r["text"])], ids=_ids)
def test_what_reaches_the_game_does_not_depend_on_the_chunking(pipeline, cast, reply):
    names = reply["names"] or ["Companion"]
    speaker = names[0]
    outcomes = {}
    for how, chunks in chunkings(reply["text"]).items():
        if how == "1 char" and len(reply["text"]) > 600:
            continue        # the long ones: three chunkings are enough
        out = pipeline(chunks, cast(names), speaker)
        spoken = [(who, re.sub(r"\s+", " ", text)) for who, text, _ in out["spoken"]]
        assert all("[" not in text and "]" not in text for _, text in spoken), (how, spoken)
        assert all(who in names for who, _ in spoken), (how, spoken)
        assert not any("and all your armour and all your armour" in n for n in out["notes"]), out["notes"]
        # the notes are worded per batch of tokens, which the cut points decide; the orders and
        # the lines are what the game gets
        outcomes[how] = (sorted(out["orders"]), spoken)
    first = next(iter(outcomes.values()))
    for how, outcome in outcomes.items():
        assert outcome == first, (how, outcome, first, reply["text"][:200])
