"""Unit tests for accent-change detection and bleedover prevention in TTSable.synthesize()."""
import wave
import struct
import pytest
from src.config.config_loader import ConfigLoader
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions


class RecordingStubTTS(TTSable):
    """Stub TTS that records every change_voice() call and writes silent WAV files."""

    def __init__(self, config: ConfigLoader):
        super().__init__(config)
        self.voice_changes: list[dict] = []

    def change_voice(self, voice, in_game_voice=None, csv_in_game_voice=None,
                     advanced_voice_model=None, voice_accent=None, voice_gender=None,
                     voice_race=None, voice_language=None):
        self._last_voice = voice or ""
        self.voice_changes.append({
            "voice": voice,
            "voice_accent": voice_accent,
            "voice_language": voice_language,
        })

    def tts_synthesize(self, voiceline: str, final_voiceline_file: str, synth_options: SynthesizationOptions):
        n_frames = 1600
        with wave.open(final_voiceline_file, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(struct.pack(f"<{n_frames}h", *([0] * n_frames)))


@pytest.fixture
def stub_tts(default_config: ConfigLoader) -> RecordingStubTTS:
    return RecordingStubTTS(default_config)


@pytest.fixture
def synth_opts() -> SynthesizationOptions:
    return SynthesizationOptions(False, True)


class TestAccentChangeDetection:
    def test_change_voice_called_on_first_synthesize(self, stub_tts: RecordingStubTTS, synth_opts):
        stub_tts.synthesize("VoiceA", "Hello.", "VoiceA", "VoiceA", "en", synth_opts)
        assert len(stub_tts.voice_changes) == 1

    def test_change_voice_not_called_when_same_voice_and_accent(self, stub_tts: RecordingStubTTS, synth_opts):
        stub_tts.synthesize("VoiceA", "Hello.", "VoiceA", "VoiceA", "en", synth_opts)
        stub_tts.synthesize("VoiceA", "World.", "VoiceA", "VoiceA", "en", synth_opts)
        assert len(stub_tts.voice_changes) == 1

    def test_change_voice_called_when_accent_changes(self, stub_tts: RecordingStubTTS, synth_opts):
        stub_tts.synthesize("VoiceA", "Hello.", "VoiceA", "VoiceA", "en", synth_opts)
        stub_tts.synthesize("VoiceA", "Bonjour.", "VoiceA", "VoiceA", "fr", synth_opts)
        assert len(stub_tts.voice_changes) == 2
        assert stub_tts.voice_changes[1]["voice_accent"] == "fr"

    def test_accent_bleedover_prevented(self, stub_tts: RecordingStubTTS, synth_opts):
        """NPC A with 'fr' accent followed by NPC B with no accent must reset, not bleed."""
        stub_tts.synthesize("VoiceA", "Bonjour.", "VoiceA", "VoiceA", "fr", synth_opts)
        stub_tts.synthesize("VoiceB", "Hello.", "VoiceB", "VoiceB", "en", synth_opts)
        assert len(stub_tts.voice_changes) == 2
        assert stub_tts.voice_changes[1]["voice_accent"] == "en"

    def test_last_accent_updated_after_change(self, stub_tts: RecordingStubTTS, synth_opts):
        stub_tts.synthesize("VoiceA", "Hello.", "VoiceA", "VoiceA", "fr", synth_opts)
        assert stub_tts._last_accent == "fr"

    def test_voice_language_passed_through_on_voice_change(self, stub_tts: RecordingStubTTS, synth_opts):
        """voice_language must reach change_voice() when a voice switch occurs."""
        stub_tts.synthesize("VoiceA", "Hello.", "VoiceA", "VoiceA", "en", synth_opts, voice_language="fr")
        assert stub_tts.voice_changes[0]["voice_language"] == "fr"

    def test_voice_language_passed_through_on_npc_switch(self, stub_tts: RecordingStubTTS, synth_opts):
        """Switching from NPC A to NPC B must deliver NPC B's voice_language."""
        stub_tts.synthesize("VoiceA", "Hi.", "VoiceA", "VoiceA", "en", synth_opts, voice_language=None)
        stub_tts.synthesize("VoiceB", "Hola.", "VoiceB", "VoiceB", "es", synth_opts, voice_language="es")
        assert stub_tts.voice_changes[1]["voice_language"] == "es"


class TestSettlerPoolVoices:
    """Pool voices are game voice type names too (femaleboston, femalerough...). The voice was kept
    whenever the loaded one was among the next speaker's names, so a settler whose in-game type matched
    the previous speaker's voice spoke in that speaker's voice instead of their own."""

    def test_a_settler_whose_in_game_type_is_the_last_voice_still_gets_their_own(self, stub_tts, synth_opts):
        stub_tts.synthesize("femaleboston", "Morning.", "FemaleBoston", "", "en", synth_opts,
                            advanced_voice_model="femaleboston")
        stub_tts.synthesize("femalerough", "Water pump's working.", "FemaleBoston", "", "en", synth_opts,
                            advanced_voice_model="femalerough")
        assert [c["voice"] for c in stub_tts.voice_changes] == ["femaleboston", "femalerough"]

    def test_the_same_speaker_does_not_reload_the_voice_each_line(self, stub_tts, synth_opts):
        for line in ("One.", "Two.", "Three."):
            stub_tts.synthesize("femalerough", line, "FemaleBoston", "", "en", synth_opts,
                                advanced_voice_model="femalerough")
        assert len(stub_tts.voice_changes) == 1
