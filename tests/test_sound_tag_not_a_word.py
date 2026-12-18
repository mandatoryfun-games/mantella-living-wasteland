"""A sound tag the model wrote mid-sentence is never spoken as the bare word.

Two real replies on a handset call: "... for a fee [chuckle]... you actually pay for that kind of thing?" and
"... here at Covenant [sigh]... honestly, ...". The companion said the words "chuckle" and "sigh": the tag
reached the voice as a line of its own with its brackets gone, so the voice step could not tell it from speech.
Either the sound is performed or it is left out; the word itself is never a line.
"""
import re

import pytest

from src.characters_manager import Characters
from tests.test_reply_behaviour import HEATHER_REF, chunkings, companion, pipeline  # noqa: F401  (fixture)

REPLIES = [
    "Agnes Whit, the doctor. Word is she flushed some radiation out of your system for a fee [chuckle]... "
    "you actually pay for that kind of thing?",
    "Not much. Just the usual stiff atmosphere here at Covenant [sigh]... honestly, I'm starting to get an itch "
    "to actually leave this place for a while.",
    "Good. [chuckle] Word is she helped you flush some radiation out of your system for a fee. How'd that go?",
]
SOUND_WORDS = re.compile(r"^\W*(chuckles?|sighs?|laughs?)\W*$", re.I)


@pytest.fixture
def heather(example_skyrim_player_character) -> Characters:
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(companion("Heather", HEATHER_REF, "body:Mechanic Shorts w/out Sash", "apparel:Mechanic Shorts w/out Sash", "0x3"))
    return chars


@pytest.mark.parametrize("reply", REPLIES)
@pytest.mark.parametrize("how", list(chunkings("x")))
def test_the_sound_word_is_never_a_line(pipeline, heather, default_config, reply, how):
    # the player's own narration settings
    default_config.narration_start_indicators = ["*", "(", "[", "<"]
    default_config.narration_end_indicators = ["*", ")", "]", ">"]
    out = pipeline(chunkings(reply)[how], heather, "Heather")
    lines = [text for _who, text, _ in out["spoken"]]
    assert not [t for t in lines if SOUND_WORDS.match(t)], (how, lines)
    voiced = [str(c) for c in out["tts"].synthesized]
    assert not [v for v in voiced if re.search(r"(?<![\w\[])(chuckle|sigh)(?![\w\]])", v)], (how, voiced)
    # the words around the tag are all still said
    said = " ".join(lines)
    assert "pay for that kind of thing" in said or "leave this place" in said or "How'd that go" in said, (how, lines)
