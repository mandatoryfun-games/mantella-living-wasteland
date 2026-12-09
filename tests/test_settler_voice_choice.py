"""A settler voice the player does not like is switched off for new settlers, and stays theirs who has it."""
import pytest

from src import settler_voices
from src.games.fallout4 import Fallout4
from src.settler_voices import SETTLER_VOICES

ALL = list(SETTLER_VOICES["female"]) + list(SETTLER_VOICES["male"]) + ["rand_f01", "rand_m01", "femaleghoul"]
DISLIKED = SETTLER_VOICES["female"][3]


@pytest.fixture
def choice(tmp_path):
    settler_voices.use_folder(tmp_path)
    yield tmp_path
    settler_voices.use_folder(None)


def test_every_voice_is_on_until_one_is_switched_off(choice):
    assert DISLIKED in Fallout4.build_voice_pool(ALL, every_speaker_fallback=False)["female"]


def test_a_voice_switched_off_is_not_given_to_new_settlers(choice):
    assert settler_voices.set_off(DISLIKED, True) == ""
    pool = Fallout4.build_voice_pool(ALL, every_speaker_fallback=False)
    assert DISLIKED not in pool["female"] and len(pool["female"]) == len(SETTLER_VOICES["female"]) - 1
    assert pool["male"] == list(SETTLER_VOICES["male"])


def test_a_settler_who_has_it_keeps_it(choice):
    settler_voices.set_off(DISLIKED, True)
    assert settler_voices.chosen_voice(DISLIKED) is True


def test_the_choice_is_there_at_the_next_start_and_can_be_undone(choice):
    settler_voices.set_off(DISLIKED, True)
    settler_voices.use_folder(choice)                      # the next start
    assert settler_voices.switched_off() == frozenset({DISLIKED})
    assert settler_voices.set_off(DISLIKED, False) == ""
    assert DISLIKED in Fallout4.build_voice_pool(ALL, every_speaker_fallback=False)["female"]


def test_the_last_voice_of_a_gender_stays_on(choice):
    for voice in SETTLER_VOICES["female"][:-1]:
        assert settler_voices.set_off(voice, True) == ""
    assert settler_voices.set_off(SETTLER_VOICES["female"][-1], True) == "At least one voice of each gender stays on."
    assert settler_voices.handed_out("female") == (SETTLER_VOICES["female"][-1],)


def test_only_settler_voices_can_be_switched(choice):
    assert settler_voices.set_off("rand_f01", True) != "" and settler_voices.set_off("", True) != ""
    assert settler_voices.switched_off() == frozenset()


def test_without_a_folder_every_voice_is_on():
    settler_voices.use_folder(None)
    assert settler_voices.switched_off() == frozenset()
    assert settler_voices.set_off(DISLIKED, True) != ""
