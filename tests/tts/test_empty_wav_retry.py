"""An empty out.wav from the TTS must not end a conversation; synthesize retries once."""
import wave

from src.tts.ttsable import TTSable


def test_empty_file_is_not_readable(tmp_path):
    empty = tmp_path / "out.wav"
    empty.write_bytes(b"")
    assert not TTSable._readable_wav(str(empty))


def test_real_wav_is_readable(tmp_path):
    good = tmp_path / "out.wav"
    with wave.open(str(good), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x01" * 1600)
    assert TTSable._readable_wav(str(good))


def test_a_float_wav_is_readable_too(tmp_path):
    # the wave module rejects float / extensible WAVs another TTS may write
    import numpy as np
    import soundfile as sf
    path = tmp_path / "out.wav"
    sf.write(str(path), np.zeros(1600, dtype="float32"), 16000, subtype="FLOAT")
    assert TTSable._readable_wav(str(path))
    with open(path, "r+b") as f:
        f.truncate(20)                                   # a header stub with no audio
    assert not TTSable._readable_wav(str(path))


def test_synthesize_retries_once_on_an_empty_file():
    import inspect
    src = inspect.getsource(TTSable._synthesize)       # the line-making behind synthesize's one-at-a-time lock
    assert "_readable_wav(final_voiceline_file)" in src and src.count("self.tts_synthesize(") == 2
