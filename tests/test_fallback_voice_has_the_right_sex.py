"""An NPC with no voice reference of their own gets a stand-in voice of their own sex.

The speaker's sex never reached the voice service: every NPC without a reference clip came out with a
male rand_ voice. Followed through the three hand-offs: the reply's synthesis options, the TTS base
class switching voice, and OmniVoice's choice of stand-in.
"""
import pytest

import src.tts.omnivoice as ov
from src.tts.omnivoice import Omnivoice
from src.tts.synthesization_options import SynthesizationOptions
from src.tts.ttsable import TTSable
from tests.test_reply_behaviour import chunkings, party, pipeline  # noqa: F401  (fixtures)


class TestTheReplyCarriesTheSpeakersSex:

    def test_a_female_speaker(self, pipeline, party):
        out = pipeline(["Piper: Nice night for it."], party, "Piper")
        assert [o.gender for o in out["tts"].options] == [1]


class _Stop(Exception):
    pass


class TestTheVoiceSwitchIsToldIt:

    def test_change_voice_gets_the_sex(self):
        seen = {}

        class _Recording(TTSable):
            def change_voice(self, *a, voice_gender=None, **k):
                seen["gender"] = voice_gender
                raise _Stop()

            def tts_synthesize(self, *a, **k):
                pass

        tts = _Recording.__new__(_Recording)
        tts._last_voice, tts._last_accent = "", None
        with pytest.raises(_Stop):
            tts._synthesize("npcfnewcomer", "Hello.", "NPCFNewcomer", "NPCFNewcomer", "en",
                            SynthesizationOptions(False, True, gender=1))
        assert seen["gender"] == 1


class TestOmniVoicePicksAStandIn:

    @pytest.mark.parametrize("gender,prefix", [(1, "rand_f"), (0, "rand_m")])
    def test_of_the_right_sex(self, gender, prefix):
        tts = Omnivoice.__new__(Omnivoice)
        tts._loglevel = 23
        tts._manifest = {"rand_f01", "rand_f02", "rand_m01", "rand_m02", "npcfpiper"}
        tts.change_voice("Newcomer", "NPCFNewcomer (000A1B2C)", "NPCFNewcomer", None, "en", voice_gender=gender)
        assert tts._last_voice.startswith(prefix), tts._last_voice
