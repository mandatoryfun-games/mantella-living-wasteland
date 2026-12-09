"""OmniVoice performs a laugh or a sigh the model writes, from its own tag for it.

The model writes [chuckle], [laugh], *laughs softly*, (sighs) ... OmniVoice knows only its own names - [laughter],
[sigh], [surprise-oh], [dissatisfaction-hnn] and a few more - and reads any other bracket out as a word: a
listening test on two companions' voices gave "Chuckle, you actually pay for that?". Its own tags were performed.
So with OmniVoice the sound goes to the voice as OmniVoice's tag, in its place in the line; the subtitle and the
conversation record never show it. Any other voice service: the sound is cut, as before.
"""
import re

import pytest

from src.characters_manager import Characters
from src.tts.omnivoice import Omnivoice, omnivoice_sound_tag
from tests.test_reply_behaviour import HEATHER_REF, RecordingTTS, chunkings, companion, pipeline  # noqa: F401  (fixture)


class OmniVoiceTTS(RecordingTTS):
    """The recording stand-in, with OmniVoice's own map of what it can perform."""
    sound_tag = staticmethod(omnivoice_sound_tag)


@pytest.fixture
def heather(example_skyrim_player_character) -> Characters:
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(companion("Heather", HEATHER_REF, "body:Mechanic Shorts w/out Sash", "apparel:Mechanic Shorts w/out Sash", "0x3"))
    return chars


@pytest.fixture
def omnivoice(monkeypatch):
    monkeypatch.setattr("tests.test_reply_behaviour.RecordingTTS", OmniVoiceTTS)


@pytest.fixture
def players_narration(default_config):
    default_config.narration_start_indicators = ["*", "(", "[", "<"]
    default_config.narration_end_indicators = ["*", ")", "]", ">"]


# (the model's reply, what the voice gets, what the subtitle shows)
REPLIES = [
    ("Agnes Whit, the doctor. Word is she flushed some radiation out of your system for a fee [chuckle]... "
     "you actually pay for that kind of thing?",
     "for a fee [laughter]", "for a fee... you actually pay"),
    ("Not much. Just the usual stiff atmosphere here at Covenant [sigh]... honestly, I'm starting to get an itch "
     "to actually leave this place for a while.",
     "Covenant [sigh]", "Covenant... honestly"),
    ("Good. [chuckle] Word is she helped you flush some radiation out of your system for a fee. How'd that go?",
     "[laughter] Word is", "Word is she helped"),
    ("*laughs softly* Fair enough, I'll take it.", "[laughter] Fair enough", "Fair enough"),
    ("(sighs) Fine. Lead the way, then.", "[sigh] Fine", "Fine."),
    ("[gasp] Look out, behind you!", "[surprise-oh] Look out", "Look out"),
    ("*scoffs* Covenant again. Great.", "[dissatisfaction-hnn] Covenant again", "Covenant again"),
]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


@pytest.mark.parametrize("reply,voiced_part,shown_part", REPLIES)
@pytest.mark.parametrize("how", list(chunkings("x")))
def test_the_sound_is_performed_and_never_shown(omnivoice, players_narration, pipeline, heather, reply, voiced_part,
                                                shown_part, how):
    out = pipeline(chunkings(reply)[how], heather, "Heather")
    voiced = _norm(" ".join(out["tts"].synthesized))
    shown = _norm(" ".join(text for _who, text, _ in out["spoken"]))
    assert voiced_part in voiced, (how, out["tts"].synthesized)
    assert shown_part in shown, (how, out["spoken"])
    for word in ("chuckle", "laughter", "sigh", "laughs", "gasp", "scoff", "surprise", "dissatisfaction", "[", "]"):
        assert word not in shown.lower(), (how, word, out["spoken"])
    assert "chuckle" not in voiced and "laughs" not in voiced, (how, out["tts"].synthesized)


@pytest.mark.parametrize("how", list(chunkings("x")))
def test_a_stage_direction_is_still_cut(omnivoice, players_narration, pipeline, heather, how):
    out = pipeline(chunkings("*leans on the bar and laughs* Fair enough, I'll take it.")[how], heather, "Heather")
    voiced = _norm(" ".join(out["tts"].synthesized))
    assert "Fair enough" in voiced and "[" not in voiced and "leans" not in voiced, (how, out["tts"].synthesized)


@pytest.mark.parametrize("how", list(chunkings("x")))
def test_another_voice_service_still_cuts_the_sound(players_narration, pipeline, heather, how):
    out = pipeline(chunkings(REPLIES[0][0])[how], heather, "Heather")
    voiced = _norm(" ".join(out["tts"].synthesized))
    assert "pay for that kind of thing" in voiced and "[" not in voiced and "chuckle" not in voiced.lower(), (
        how, out["tts"].synthesized)


class TestWhatOmniVoiceIsSent:
    """The line as it goes to the OmniVoice server."""

    @pytest.fixture
    def clean(self):
        return Omnivoice._clean_text.__get__(Omnivoice.__new__(Omnivoice))

    def test_its_own_tags_go_through(self, clean):
        assert clean("[laughter] You actually pay for that?") == "[laughter] You actually pay for that?"
        assert clean("for a fee [sigh]... honestly") == "for a fee [sigh]... honestly"
        assert clean("[surprise-oh] Look out!") == "[surprise-oh] Look out!"

    def test_the_models_names_become_its_tags(self, clean):
        assert clean("[chuckle] You actually pay for that?") == "[laughter] You actually pay for that?"
        assert clean("[sighs] Fine.") == "[sigh] Fine."

    @pytest.mark.parametrize("inner,tag", [
        ("chuckle", "laughter"), ("chuckles", "laughter"), ("laugh", "laughter"), ("laughs softly", "laughter"),
        ("giggles", "laughter"), ("laughter", "laughter"), ("snickers", "laughter"), ("sigh", "sigh"),
        ("sighs heavily", "sigh"), ("gasp", "surprise-oh"), ("gasps", "surprise-oh"), ("scoffs", "dissatisfaction-hnn"),
        ("groans", "dissatisfaction-hnn"), ("huffs", "dissatisfaction-hnn"), ("surprise-ah", "surprise-ah"),
        ("question-en", "question-en"), ("confirmation-en", "confirmation-en"),
    ])
    def test_the_map(self, inner, tag):
        assert omnivoice_sound_tag(inner) == tag

    @pytest.mark.parametrize("inner", ["leans on the bar and laughs", "smirks", "nods", "wear: Vault Suit",
                                       "coughs", "", "grins and sighs at the sky"])
    def test_not_a_sound_it_can_make(self, inner):
        assert omnivoice_sound_tag(inner) is None
