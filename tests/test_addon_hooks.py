"""The hooks any add-on pack can plug into: a note for this turn, a sound in front of a line, and the version of the
hooks a pack was written for. A pack sees plain data only - each NPC as {"name", "ref_id"} - never the core's own
classes, so it needs no knowledge of how the core is built."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src import addons


@pytest.fixture
def pack():
    """A pack made of the given answers, loaded for one test."""
    def use(**answers):
        addons.use(SimpleNamespace(__name__="test_pack", MANTELLA_ADDON_API=addons.API_VERSION, **answers))
    yield use
    addons.use(addons.UNSET)


class TestTurnNotes:

    def test_a_note_reaches_the_players_turn(self, default_conversation, pack):
        seen = []
        pack(turn_notes=lambda npcs: seen.append(npcs) or ["Everyone here smells smoke."])
        with patch.object(default_conversation, "_Conversation__stop_generation"):
            default_conversation.process_player_input("Hello there")
        last = default_conversation._Conversation__messages.get_talk_only()[-1]
        assert "Everyone here smells smoke." in last.get_formatted_content()
        assert seen and all(set(npc) == {"name", "ref_id"} for npc in seen[0]), seen

    def test_a_note_reaches_settler_small_talk(self, default_context, default_config, pack):
        from src.conversation.conversation_type import radiant
        from src.llm.message_thread import message_thread
        pack(turn_notes=lambda npcs: ["Everyone here smells smoke."])
        message = radiant(default_config).get_user_message(default_context, message_thread(default_config, "system"))
        assert "Everyone here smells smoke." in message.text

    def test_the_player_is_never_handed_to_a_pack(self, default_conversation, pack):
        seen = []
        pack(turn_notes=lambda npcs: seen.extend(npcs) or [])
        with patch.object(default_conversation, "_Conversation__stop_generation"):
            default_conversation.process_player_input("Hello there")
        player = default_conversation._Conversation__context.npcs_in_conversation.get_player_character()
        assert seen and player.name not in [npc["name"] for npc in seen]


class _Client:
    async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None,
                             params_override=None, api_override=None, key_file_override=None):
        yield ("content", "Right here with you.")
        await asyncio.sleep(0)

    def get_count_tokens(self, text):
        return len(str(text).split())

    def is_too_long(self, messages, token_limit_percent):
        return False


class TestASoundBeforeALine:

    def _speak(self, default_config, fake_tts, monkeypatch, speaker, characters):
        from src.llm.message_thread import message_thread
        from src.llm.sentence_queue import SentenceQueue
        from src.output_manager import ChatManager
        fake_tts.synthesize = MagicMock(return_value="mock_audio_file.wav")
        monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
        asyncio.run(ChatManager(default_config, fake_tts, _Client()).process_response(
            speaker, SentenceQueue(), message_thread(default_config, None), characters, [], tools=None))
        return [c.args[5] for c in fake_tts.synthesize.call_args_list]

    def test_the_packs_sound_goes_in_front_of_the_speakers_line(
            self, default_config, fake_tts, monkeypatch, pack, example_skyrim_npc_character,
            example_characters_pc_to_npc, tmp_path):
        sound = tmp_path / "cough.wav"
        asked = []
        pack(sound_before_line=lambda name: asked.append(name) or str(sound))
        options = self._speak(default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
                              example_characters_pc_to_npc)
        assert asked and asked[0] == example_skyrim_npc_character.name
        assert options and options[0].prefix_audio == str(sound)

    def test_without_one_the_line_is_as_it_was(
            self, default_config, fake_tts, monkeypatch, example_skyrim_npc_character, example_characters_pc_to_npc):
        addons.use(None)
        try:
            options = self._speak(default_config, fake_tts, monkeypatch, example_skyrim_npc_character,
                                  example_characters_pc_to_npc)
        finally:
            addons.use(addons.UNSET)
        assert options and options[0].prefix_audio is None


class TestTheApiVersion:

    def _write_pack(self, folder, name, version_line):
        pkg = folder / "mantella_addons" / name
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text(f"{version_line}\ndef turn_notes(npcs):\n    return ['{name} here']\n",
                                         encoding="utf-8")

    def test_only_a_pack_written_for_these_hooks_is_loaded(self, tmp_path, monkeypatch, caplog):
        self._write_pack(tmp_path, "addon_current", f"MANTELLA_ADDON_API = {addons.API_VERSION}")
        self._write_pack(tmp_path, "addon_future", f"MANTELLA_ADDON_API = {addons.API_VERSION + 1}")
        self._write_pack(tmp_path, "addon_unmarked", "")
        monkeypatch.setattr(addons, "_folders", lambda: [tmp_path / "mantella_addons"])
        monkeypatch.delenv("MANTELLA_NO_ADDONS", raising=False)     # the core-only run switches packs off
        addons.use(addons.UNSET)
        try:
            assert addons.turn_notes([]) == ["addon_current here"]
        finally:
            addons.use(addons.UNSET)
        said = " ".join(r.getMessage() for r in caplog.records)
        assert "addon_future" in said and "addon_unmarked" in said
