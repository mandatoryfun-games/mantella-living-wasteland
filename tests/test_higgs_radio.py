"""The Higgs backend must honour radio_comms like OmniVoice does.

The muted-fuz radio path plays the SYNTHESIZED wav in-ear, so the radio EQ
has to be applied at synthesis time. OmniVoice passed the flag through to
_convert_to_16bit; the Higgs call site did not, so radio lines came out
studio-clean.
"""
import io
import types

from src.tts.higgs import Higgs
from src.tts.synthesization_options import SynthesizationOptions


class _Resp:
    status_code = 200
    content = b"RIFFfakewav"


def _bare_higgs():
    h = object.__new__(Higgs)
    h._last_voice = "rand_m07"
    h._last_gender = 0
    h._Higgs__base_url = "http://127.0.0.1:9999"
    h._loglevel = 23
    return h


def test_radio_flag_reaches_the_converter(monkeypatch):
    h = _bare_higgs()
    seen = {}

    def record(input_file, output_file=None, radio=False):
        seen["radio"] = radio

    h._convert_to_16bit = record
    monkeypatch.setattr("src.tts.higgs.requests.post", lambda *a, **k: _Resp())

    options = SynthesizationOptions(False, False, radio_comms=True)
    h.tts_synthesize("Copy that.", "out.wav", options)
    assert seen.get("radio") is True
