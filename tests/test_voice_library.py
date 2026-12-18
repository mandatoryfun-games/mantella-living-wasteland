"""The player's own voices: a clip uploaded on a page, stored as what the voice server clones from."""
import io
import wave

import numpy as np
import pytest
import soundfile

from src import voice_library, voice_preview


def clip(seconds: float = 8.0, rate: int = 44100, channels: int = 2, level: float = 0.2) -> bytes:
    """A wav as a phone or a recorder would save it: stereo, 44.1 kHz."""
    t = np.arange(int(seconds * rate)) / rate
    tone = (np.sin(2 * np.pi * 220 * t) * level * 32767).astype(np.int16)
    data = np.repeat(tone[:, None], channels, axis=1)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())
    return out.getvalue()


@pytest.fixture
def folder(tmp_path):
    voice_library.use_folder(tmp_path)
    yield tmp_path
    voice_library.use_folder(None)


class TestAdding:
    def test_a_clip_becomes_a_voice_the_server_can_clone(self, folder):
        stem, fault = voice_library.add("My Uncle  Bob!", "male", clip())
        assert fault == "" and stem == "own_my_uncle_bob"
        samples, rate = soundfile.read(str(folder / "voices" / "own_my_uncle_bob.wav"), dtype="int16")
        assert rate == 24000 and samples.ndim == 1 and abs(len(samples) / rate - 8.0) < 0.2
        assert voice_library.listing() == [{"stem": stem, "name": "My Uncle Bob!", "gender": "male", "seconds": 8.0,
                                            "new_settlers": False}]
        assert voice_library.known() == {stem}

    def test_a_quiet_clip_is_brought_up_and_a_long_one_cut(self, folder):
        stem, fault = voice_library.add("Quiet", "female", clip(seconds=50, level=0.02, channels=1, rate=16000))
        assert fault == ""
        samples, rate = soundfile.read(str(folder / "voices" / f"{stem}.wav"), dtype="int16")
        assert abs(len(samples) / rate - voice_library.MAX_SECONDS) < 0.1
        assert np.abs(samples).max() > 20000

    def test_it_is_there_at_the_next_start(self, folder):
        voice_library.add("Bob", "male", clip(), new_settlers=True)
        voice_library.use_folder(folder)
        assert voice_library.for_new_settlers("male") == ["own_bob"] and voice_library.for_new_settlers("female") == []

    @pytest.mark.parametrize("name, gender, what, said", [
        ("", "male", "a clip", "Give the voice a name"),
        ("?!", "male", "a clip", "Give the voice a name"),
        ("Bob", "", "a clip", "male or female"),
        ("Bob", "male", "nothing", "Choose a sound file"),
        ("Bob", "male", "text", "could not be read as sound"),
        ("Bob", "male", "two seconds", "at least 5 seconds"),
        ("Bob", "male", "silence", "silent"),
    ])
    def test_what_cannot_be_a_voice_is_refused_with_the_reason(self, folder, name, gender, what, said):
        data = {"a clip": clip, "nothing": lambda: b"", "text": lambda: b"this is not sound at all",
                "two seconds": lambda: clip(seconds=2), "silence": lambda: clip(level=0.0)}[what]()
        stem, fault = voice_library.add(name, gender, data)
        assert stem == "" and said in fault
        assert voice_library.listing() == [] and not list(folder.glob("voices/*.wav"))

    def test_a_second_voice_of_the_same_name_is_refused(self, folder):
        voice_library.add("Bob", "male", clip())
        stem, fault = voice_library.add("bob", "female", clip())
        assert stem == "" and "already" in fault and voice_library.listing()[0]["gender"] == "male"

    def test_without_a_folder_nothing_is_stored(self):
        voice_library.use_folder(None)
        assert voice_library.add("Bob", "male", clip())[1] != "" and voice_library.listing() == []


class TestManaging:
    def test_new_settlers_is_switched_on_and_off(self, folder):
        stem, _ = voice_library.add("Bob", "male", clip())
        assert voice_library.set_new_settlers(stem, True) and voice_library.for_new_settlers("male") == [stem]
        assert voice_library.set_new_settlers(stem, False) and voice_library.for_new_settlers("male") == []
        assert voice_library.set_new_settlers("own_nobody", True) is False

    def test_a_removed_voice_is_gone_with_its_clip(self, folder):
        stem, _ = voice_library.add("Bob", "male", clip())
        assert voice_library.remove(stem) is True
        assert voice_library.listing() == [] and not (folder / "voices" / f"{stem}.wav").exists()
        assert voice_library.remove(stem) is False

    def test_only_the_players_own_voices_can_be_removed(self, folder):
        assert voice_library.remove("femaleeventoned") is False

    def test_a_voice_whose_clip_was_deleted_by_hand_is_not_listed(self, folder):
        stem, _ = voice_library.add("Bob", "male", clip())
        (folder / "voices" / f"{stem}.wav").unlink()
        assert voice_library.listing() == []
        assert voice_library.add("Bob", "male", clip())[1] == ""


class _Reply:
    def __init__(self, content=b"", status=200, data=None, text=""):
        self.content, self.status_code, self._data, self.text = content, status, data, text

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


class TestPlaying:
    WAV = b"RIFF" + b"\0" * 40

    def test_a_voice_the_server_holds_is_asked_for_by_name(self, monkeypatch):
        asked = []
        monkeypatch.setattr(voice_preview.requests, "post",
                            lambda url, **kw: asked.append((url, kw.get("json"))) or _Reply(self.WAV))
        wav, fault = voice_preview.speak("http://host:7860/", "femaleeventoned", "  Hello   there. ")
        assert wav == self.WAV and fault == ""
        assert asked == [("http://host:7860/tts_to_audio", {"text": "Hello there.", "speaker_wav": "femaleeventoned",
                                                           "language": "en"})]

    def test_a_voice_the_server_lacks_says_so(self, monkeypatch):
        monkeypatch.setattr(voice_preview.requests, "post", lambda url, **kw: _Reply(b"not found", 404))
        assert voice_preview.speak("http://host:7860", "no_such_voice") == (None, "The voice server has no voice called no_such_voice.")

    def test_an_uploaded_clip_is_sent_with_the_line(self, monkeypatch, tmp_path):
        sample = tmp_path / "own_bob.wav"
        sample.write_bytes(clip())
        calls = []

        def post(url, **kw):
            calls.append(url)
            if url.endswith("/gradio_api/upload"):
                return _Reply(data=["/tmp/up/own_bob.wav"])
            return _Reply(data={"event_id": "e1"})

        def get(url, **kw):
            calls.append(url)
            if url.endswith("/info"):
                return _Reply(data={})
            if url.endswith("/call/lambda/e1"):
                return _Reply(text='event: complete\ndata: [{"path": "/tmp/out/line.wav"}]\n')
            return _Reply(self.WAV)

        monkeypatch.setattr(voice_preview.requests, "post", post)
        monkeypatch.setattr(voice_preview.requests, "get", get)
        wav, fault = voice_preview.speak("http://host:7860", "own_bob", "Hello.", sample=sample)
        assert wav == self.WAV and fault == ""
        assert calls[0].endswith("/gradio_api/upload") and calls[-1] == "http://host:7860/gradio_api/file=/tmp/out/line.wav"

    def test_a_server_that_is_off_says_so(self, monkeypatch):
        def down(url, **kw):
            import requests
            raise requests.ConnectionError("refused")
        monkeypatch.setattr(voice_preview.requests, "post", down)
        wav, fault = voice_preview.speak("http://host:7860", "femaleeventoned")
        assert wav is None and "did not answer" in fault

    def test_no_address_and_no_voice_are_named(self):
        assert "Setup page" in voice_preview.speak("", "femaleeventoned")[1]
        assert voice_preview.speak("http://host:7860", "")[1] == "No voice was named."


class TestInTheGame:
    """A voice of the player's own is used like a settler's or a singer's: by its name, its clip sent along."""

    def test_new_settlers_may_be_given_it_once_ticked(self, folder):
        from src.games.fallout4 import Fallout4
        speakers = ["maleboston", "femaleboston", "rand_m01", "rand_f01"]
        voice_library.add("Bob", "male", clip())
        assert "own_bob" not in Fallout4.build_voice_pool(speakers, every_speaker_fallback=False)["male"]
        voice_library.set_new_settlers("own_bob", True)
        pool = Fallout4.build_voice_pool(speakers, every_speaker_fallback=False)
        assert pool["male"] == ["maleboston", "own_bob"] and "own_bob" not in pool["female"]

    def test_the_voice_engine_takes_it_over_the_characters_game_voice(self, folder, monkeypatch):
        from src.tts import omnivoice
        from src.tts.omnivoice import Omnivoice
        voice_library.add("Bob", "male", clip())
        monkeypatch.setattr(omnivoice, "_sample_dirs", [voice_library.clips_folder()])
        tts = Omnivoice.__new__(Omnivoice)
        tts._manifest = {"maleboston", "rand_m01"}
        assert Omnivoice._resolve_reference(tts, "own_bob", "MaleBoston", None, None, gender=0) == "own_bob"

    def test_a_removed_voice_falls_back_to_the_game_voice(self, folder, monkeypatch):
        from src.tts import omnivoice
        from src.tts.omnivoice import Omnivoice
        voice_library.add("Bob", "male", clip())
        voice_library.remove("own_bob")
        monkeypatch.setattr(omnivoice, "_sample_dirs", [voice_library.clips_folder()])
        tts = Omnivoice.__new__(Omnivoice)
        tts._manifest = {"maleboston", "rand_m01"}
        assert Omnivoice._resolve_reference(tts, "own_bob", "MaleBoston", None, None, gender=0) == "maleboston"
