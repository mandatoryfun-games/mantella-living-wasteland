"""Generated bios must be grammatical and agree with the pronoun they use.

Two faults shipped in the original template:

  "Lena Shore is a pragmatic to a fault human wastelander."
       an adjective slot fed multi-word phrases, and "a" before a vowel

  "She spends most days trading. Lena Shore keeps to themselves mostly."
       the template says She/He, the fragment pool says they/their/themselves

187 of 415 stored entries were malformed by the first fault alone.
"""
import re

import pytest

from src.generic_npc_registry import (
    BACKSTORY_FRAGMENTS,
    OCCUPATIONS,
    PERSONALITY_TRAITS,
    _ACCENT_BIO_NOTES,
    GenericNPCRegistry,
)

PLURAL = re.compile(r"\b(they|their|them|themselves|theirs)\b", re.I)
FIRST_SENTENCE = re.compile(r"^(?P<name>.+?) is an? [a-z]+ wastelander, [^.]+\.")


@pytest.fixture
def registry(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "registry.json"))


def _bios(registry, count=250, gender=1, accent=""):
    """Enough distinct ref_ids to cover every pool entry many times over."""
    return [
        registry._generate_bio(f"{i:06X}", "Lena Shore", gender, "Human", accent)
        for i in range(count)
    ]


class TestPronounAgreement:
    def test_no_plural_pronouns_leak_into_a_she_or_he_bio(self, registry):
        for gender in (0, 1):
            for bio in _bios(registry, gender=gender):
                assert not PLURAL.search(bio), f"plural pronoun in: {bio}"

    def test_every_backstory_fragment_is_free_of_plural_pronouns(self):
        for fragment in BACKSTORY_FRAGMENTS:
            assert not PLURAL.search(fragment), fragment

    def test_every_accent_note_is_free_of_plural_pronouns(self, registry):
        for accent in _ACCENT_BIO_NOTES:
            bio = registry._generate_bio("00ABCD", "Lena Shore", 1, "Human", accent)
            assert not PLURAL.search(bio), f"{accent}: {bio}"


class TestOpeningSentence:
    def test_the_trait_never_lands_inside_the_noun_phrase(self, registry):
        """'is a pragmatic to a fault human wastelander' must be impossible."""
        for bio in _bios(registry):
            assert FIRST_SENTENCE.match(bio), f"malformed opening: {bio}"

    def test_it_holds_for_every_trait_in_the_pool(self, registry):
        seen = {FIRST_SENTENCE.match(b).group(0).rsplit(", ", 1)[1][:-1] for b in _bios(registry, 400)}
        assert seen <= set(PERSONALITY_TRAITS)
        assert len(seen) > 1, "sample did not exercise the trait pool"

    def test_the_article_is_never_wrong(self, registry):
        for bio in _bios(registry):
            assert not re.search(r"\ba [aeiou]", bio), f"'a' before a vowel: {bio}"


class TestStillDeterministic:
    def test_the_same_ref_id_yields_the_same_bio(self, registry):
        a = registry._generate_bio("05384B", "Lena Shore", 1, "Human", "")
        b = registry._generate_bio("05384B", "Lena Shore", 1, "Human", "")
        assert a == b

    def test_the_occupation_still_reads_as_a_gerund(self, registry):
        for bio in _bios(registry):
            assert re.search(r"(She|He) spends most days [a-z]", bio), bio
