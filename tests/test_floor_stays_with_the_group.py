"""The group does not wait for the player unless they were asked something.

Before: every NPC line was followed by a wait of the full silence timeout
with the whole group staring at the player. Now the full wait applies only after a
direct question to the player; otherwise a short beat, and the characters
carry on among themselves. The player can still cut in at any moment: the
STT timeout never fires once speech has been detected.
"""
import inspect

from src.conversation.floor import is_direct_question_to_player, last_sentence

NPCS = ["Cait", "Nick Valentine", "Piper", "Josephine Cooke"]


class TestDirectQuestion:

    def test_a_bare_question_waits_for_the_player(self):
        assert is_direct_question_to_player("Alright, settle in. So, what do you want to hear?", NPCS)

    def test_a_question_naming_the_player_waits(self):
        assert is_direct_question_to_player("You holding up alright out there, Sebastian?", NPCS, "Sebastian")

    def test_a_question_to_another_npc_does_not_wait(self):
        assert not is_direct_question_to_player(
            "Tell us, Piper, did you manage to take down Blackheart Betty, or did you have to run?", NPCS)
        assert not is_direct_question_to_player("Oh, come on, Piper, spill the details, what happened next?", NPCS)

    def test_the_player_name_beats_an_npc_name(self):
        assert is_direct_question_to_player("Sebastian, you were there with Cait, weren't you?", NPCS, "Sebastian")

    def test_the_speaker_prefix_is_not_the_addressee(self):
        # Stored replies read "<name>: ..."; the speaker asking is not the speaker being asked.
        assert is_direct_question_to_player("Piper: You want the long version or the short one?", NPCS)
        assert is_direct_question_to_player("Cait: Fine. Piper: So, what do you reckon?", NPCS)
        assert not is_direct_question_to_player("Nick Valentine: Tell us, Piper, what happened next?", NPCS)

    def test_a_statement_does_not_wait(self):
        assert not is_direct_question_to_player("Fine, fine, so I gained Betty's trust...", NPCS)
        assert not is_direct_question_to_player("Good to hear, we were just enjoying the evening.", NPCS)

    def test_only_the_last_sentence_counts(self):
        assert not is_direct_question_to_player("Did you hear that? Never mind, it was the wind.", NPCS)
        assert is_direct_question_to_player("It was the wind. Or was it? What do you think?", NPCS)

    def test_empty(self):
        assert not is_direct_question_to_player("", NPCS)
        assert not is_direct_question_to_player(None, NPCS)
        assert last_sentence(None) == ""


class TestOnTheRealObject:

    def _conversation(self, npc_names, last_text):
        import types
        from src.conversation.conversation import Conversation
        conv = Conversation.__new__(Conversation)
        chars = [types.SimpleNamespace(name=n, is_player_character=False) for n in npc_names]
        chars.append(types.SimpleNamespace(name="Sebastian", is_player_character=True))
        npcs = types.SimpleNamespace(get_all_characters=lambda: chars, get_player_name=lambda: "Sebastian")
        conv._Conversation__context = types.SimpleNamespace(npcs_in_conversation=npcs)
        last = None if last_text is None else types.SimpleNamespace(text=last_text)
        conv._Conversation__messages = types.SimpleNamespace(get_last_assistant_message=lambda: last)
        return conv

    def test_group_statement_is_a_beat(self):
        conv = self._conversation(["Cait", "Piper"], "Piper: Fine, so I gained Betty's trust.")
        assert conv._Conversation__last_line_asked_the_player() is False

    def test_group_question_to_the_player_waits(self):
        conv = self._conversation(["Cait", "Piper"], "Piper: You want the long version or the short one?")
        assert conv._Conversation__last_line_asked_the_player() is True

    def test_one_to_one_always_waits(self):
        conv = self._conversation(["Piper"], "Piper: Fine, so I gained Betty's trust.")
        assert conv._Conversation__last_line_asked_the_player() is True

    def test_no_line_yet_in_a_group_is_a_beat(self):
        conv = self._conversation(["Cait", "Piper"], None)
        assert conv._Conversation__last_line_asked_the_player() is False


class TestTheWaitUsesIt:

    def test_the_full_wait_is_the_default_and_the_beat_is_for_scenes_only(self):
        # The beat after every statement chained many unprompted lines
        # in a few minutes and made the silence setting
        # meaningless. The full wait applies unless a scene is running.
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        i = src.index("use_silence_timeout = (")
        block = src[i:i + 2500]
        # A group should carry on without the player speaking every turn:
        # the beat is back for groups, capped per player turn (GROUP_CHAIN_MAX)
        # and never after a line put to the player - see test_group_carry_on.
        assert "self.__group_chain < GROUP_CHAIN_MAX" in block
        assert "not self.__last_line_asked_the_player()" in block
        # Narrowed: the beat only carries a reaction that is
        # already waiting; as the whole activity's timeout it was a line every
        # five seconds of silence.
        assert "if use_silence_timeout and addons.activity_running() and addons.pending_reaction():" in block
        assert "silence_beat_timeout" in block

    def test_one_to_one_keeps_the_full_wait(self):
        # A single character carrying on after a short beat is a monologue.
        # The beat is for a group; one-to-one the pause is the player's.
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        i = src.index("def __last_line_asked_the_player")
        block = src[i:i + 1200]
        assert "if len(others) < 2:" in block
        assert block.index("if len(others) < 2:") < block.index("is_direct_question_to_player(")

    def test_the_setting_exists(self):
        from src.config.definitions.stt_definitions import STTDefinitions
        value = STTDefinitions.get_silence_beat_timeout_config_value()
        assert value.identifier == "silence_beat_timeout"
        assert value.value == 3.0
