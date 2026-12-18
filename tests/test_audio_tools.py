"""Sound files converted in the server's own process: what the ffmpeg command lines of the pack builder did."""
import wave

import numpy as np
import pytest

from src import audio_tools
from tests.test_voice_library import clip


def _read(path):
    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
        return w.getframerate(), w.getnchannels(), w.getnframes() / w.getframerate(), float(np.sqrt(np.mean(data ** 2)))


@pytest.fixture
def song(tmp_path):
    path = tmp_path / "song.wav"
    path.write_bytes(clip(seconds=10, rate=48000, channels=2, level=0.05))
    return path


def test_a_stereo_recording_becomes_one_channel_at_the_rate_asked(song, tmp_path):
    seconds = audio_tools.convert(song, tmp_path / "out.wav", rate=24000, channels=1)
    rate, channels, length, _ = _read(tmp_path / "out.wav")
    assert (rate, channels) == (24000, 1) and abs(length - 10.0) < 0.05 and abs(seconds - length) < 0.001


def test_two_channels_are_kept_when_asked(song, tmp_path):
    audio_tools.convert(song, tmp_path / "out.wav", rate=44100, channels=2)
    assert _read(tmp_path / "out.wav")[:2] == (44100, 2)


def test_loudness_is_evened_to_the_level_asked(tmp_path):
    quiet, loud = tmp_path / "quiet.wav", tmp_path / "loud.wav"
    quiet.write_bytes(clip(seconds=10, level=0.01))
    loud.write_bytes(clip(seconds=10, level=0.5))
    for source in (quiet, loud):
        audio_tools.convert(source, source.with_suffix(".out.wav"), rate=44100, filters="loudnorm=I=-18:TP=-2:LRA=11")
    a, b = _read(quiet.with_suffix(".out.wav"))[3], _read(loud.with_suffix(".out.wav"))[3]
    assert 0.8 < a / b < 1.25 and a > 1500              # fifty times apart going in, level coming out


def test_it_can_be_cut_short_and_started_late_or_early(song, tmp_path):
    assert abs(audio_tools.convert(song, tmp_path / "a.wav", rate=24000, max_seconds=4) - 4.0) < 0.05
    assert abs(audio_tools.convert(song, tmp_path / "b.wav", rate=44100, filters="adelay=500") - 10.5) < 0.05
    early = audio_tools.convert(song, tmp_path / "c.wav", rate=44100, filters="atrim=start=0.500,asetpts=PTS-STARTPTS")
    assert abs(early - 9.5) < 0.05


def test_a_flac_copy_can_be_kept_and_read_again(song, tmp_path):
    kept = tmp_path / "keep.flac"
    audio_tools.convert(song, kept, rate=44100, channels=1)
    assert kept.read_bytes()[:4] == b"fLaC"
    assert abs(audio_tools.convert(kept, tmp_path / "again.wav", rate=44100) - 10.0) < 0.05


def test_a_file_that_is_not_sound_is_said_to_be_and_nothing_is_written(tmp_path):
    text = tmp_path / "notes.mp3"
    text.write_text("these are words")
    with pytest.raises(audio_tools.NotSound, match="notes.mp3"):
        audio_tools.convert(text, tmp_path / "out.wav", rate=44100)
    with pytest.raises(audio_tools.NotSound):
        audio_tools.convert(tmp_path / "missing.wav", tmp_path / "out.wav", rate=44100)
    assert not (tmp_path / "out.wav").exists()
