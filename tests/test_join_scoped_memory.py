"""A character who joined a conversation late (e.g. a pilot called in by radio hours into it) must not
remember what was said before they joined. A character's memory covers only the part of the
conversation they were in."""
from src.characters_manager import Characters
from src.llm.message_thread import message_thread
from src.llm.messages import AssistantMessage, UserMessage
from src.llm.sentence import Sentence
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum


def _thread(config, n: int, speaker=None) -> message_thread:
    t = message_thread(config, "system")
    for i in range(1, n + 1):
        if i % 2:
            t.add_message(UserMessage(config, f"player line {i}", "Sebastian"))
        else:
            m = AssistantMessage(config)
            m.add_sentence(Sentence(SentenceContent(speaker, f"npc line {i}", SentenceTypeEnum.SPEECH, False), "", 0))
            t.add_message(m)
    return t


class _Db:
    def __init__(self):
        self.saved = {}

    def get_latest_summary_to_ts(self, *a, **k):
        return 0.0

    def save_summary(self, world_id, base_name, ref_id, summary, *a, **k):
        self.saved[base_name] = summary

    def get_all_summaries(self, *a, **k):
        return []


class TestTheSummaryStartsWhereTheyJoined:

    def test_a_late_joiner_sees_only_what_came_after(self, default_rememberer, default_config,
                                                     example_skyrim_player_character, example_skyrim_npc_character,
                                                     another_example_skyrim_npc_character, monkeypatch):
        seen = {}

        def fake_summarize(text, prompt, npc_name, player_name="the player"):
            seen[npc_name] = (text, prompt)
            return f"summary for {npc_name}"

        monkeypatch.setattr(default_rememberer, "summarize_conversation", fake_summarize)
        monkeypatch.setattr(default_rememberer, "_Summaries__db", _Db())
        chars = Characters()
        for c in (example_skyrim_player_character, example_skyrim_npc_character, another_example_skyrim_npc_character):
            chars.add_or_update_character(c)
        guard, lydia = example_skyrim_npc_character.name, another_example_skyrim_npc_character.name
        default_rememberer.save_conversation_state(_thread(default_config, 10, example_skyrim_npc_character), chars, "w1", False, None, None,
                                                   joined_at={lydia: 6})
        assert "player line 1" in seen[guard][0] and "npc line 10" in seen[guard][0]
        assert "joined this conversation partway" not in seen[guard][1]
        assert "player line 1" not in seen[lydia][0] and "npc line 6" not in seen[lydia][0]
        assert "player line 7" in seen[lydia][0] and "npc line 10" in seen[lydia][0]
        assert f"{lydia} joined this conversation partway" in seen[lydia][1]

    def test_too_little_after_the_join_is_no_memory_at_all(self, default_rememberer, default_config,
                                                           example_skyrim_player_character,
                                                           another_example_skyrim_npc_character, monkeypatch):
        calls = []
        monkeypatch.setattr(default_rememberer, "summarize_conversation",
                            lambda text, prompt, npc_name, player_name="the player": calls.append(npc_name) or "s")
        monkeypatch.setattr(default_rememberer, "_Summaries__db", _Db())
        chars = Characters()
        chars.add_or_update_character(example_skyrim_player_character)
        chars.add_or_update_character(another_example_skyrim_npc_character)
        default_rememberer.save_conversation_state(_thread(default_config, 10, another_example_skyrim_npc_character), chars, "w1", False, None, None,
                                                   joined_at={another_example_skyrim_npc_character.name: 8})
        assert calls == []          # two lines heard: nothing worth a diary entry


class TestTheConversationRecordsTheJoin:

    def test_who_joined_when(self, default_conversation, default_config, another_example_skyrim_npc_character):
        default_conversation._Conversation__messages = _thread(default_config, 6)
        assert default_conversation.joined_at() == {}                # the starters: from the beginning
        default_conversation.add_or_update_character([another_example_skyrim_npc_character])
        assert default_conversation.joined_at() == {another_example_skyrim_npc_character.name: 6}
        # reported again later: the first join stands
        default_conversation._Conversation__messages = _thread(default_config, 9)
        default_conversation.add_or_update_character([another_example_skyrim_npc_character])
        assert default_conversation.joined_at() == {another_example_skyrim_npc_character.name: 6}


class TestAJoinSurvivesATrimmedThread:
    """A reload keeps only the newest messages. The join point is a count of spoken messages, and it
    has to move back with the trim, or the late joiner's memory starts late (or is 'not enough dialogue')."""

    def test_the_late_joiner_still_remembers_from_their_arrival(self, default_conversation, default_config,
                                                                 default_rememberer,
                                                                 another_example_skyrim_npc_character,
                                                                 example_skyrim_npc_character, monkeypatch):
        conv = default_conversation
        conv._Conversation__messages = _thread(default_config, 10, example_skyrim_npc_character)
        lydia = another_example_skyrim_npc_character.name
        conv.add_or_update_character([another_example_skyrim_npc_character])
        assert conv.joined_at() == {lydia: 10}
        # four more lines with Lydia there, then a reload that keeps only the last eight
        thread = conv._Conversation__messages
        for i in range(11, 15):
            if i % 2:
                thread.add_message(UserMessage(default_config, f"player line {i}", "Sebastian"))
            else:
                m = AssistantMessage(default_config)
                m.add_sentence(Sentence(SentenceContent(another_example_skyrim_npc_character, f"npc line {i}",
                                                        SentenceTypeEnum.SPEECH, False), "", 0))
                thread.add_message(m)
        monkeypatch.setattr(conv._Conversation__llm_client, "is_too_long",
                            lambda messages, pct: len(messages) > 8)
        conv._Conversation__update_conversation_type()
        talk = conv._Conversation__messages.get_talk_only()
        assert len(talk) == 8 and talk[0].text == "player line 7"
        assert conv.joined_at() == {lydia: 4}

        seen = {}
        monkeypatch.setattr(default_rememberer, "summarize_conversation",
                            lambda text, prompt, npc_name, player_name="the player": seen.setdefault(npc_name, text) or "s")
        monkeypatch.setattr(default_rememberer, "_Summaries__db", _Db())
        chars = Characters()
        for c in conv.context.npcs_in_conversation.get_all_characters():
            chars.add_or_update_character(c)
        default_rememberer.save_conversation_state(conv._Conversation__messages, chars, "w1", False, None, None,
                                                   joined_at=conv.joined_at())
        assert "player line 11" in seen[lydia] and "npc line 14" in seen[lydia]
        assert "npc line 10" not in seen[lydia]

    def test_the_token_limit_reload_moves_them_too(self, default_conversation, default_config,
                                                   another_example_skyrim_npc_character,
                                                   example_skyrim_npc_character, monkeypatch):
        """The other reload (the token limit reached mid-conversation) trimmed the thread alone: the join
        point stayed past the lines the joiner heard, and the persist counter stayed at the old length, so
        every new line went unsaved until the thread grew back past it."""
        conv = default_conversation
        conv._Conversation__messages = _thread(default_config, 10, example_skyrim_npc_character)
        lydia = another_example_skyrim_npc_character.name
        conv.add_or_update_character([another_example_skyrim_npc_character])
        thread = conv._Conversation__messages
        for i in range(11, 15):
            thread.add_message(UserMessage(default_config, f"player line {i}", "Sebastian"))
        conv._Conversation__db_saved_msg_count = 14
        monkeypatch.setattr(conv._Conversation__rememberer, "save_conversation_state", lambda *a, **k: None)
        monkeypatch.setattr(conv._Conversation__llm_client, "is_too_long", lambda messages, pct: len(messages) > 8)
        conv.reload_conversation()
        talk = conv._Conversation__messages.get_talk_only(include_system_generated_messages=True)
        assert conv.joined_at() == {lydia: 4}
        assert conv._Conversation__db_saved_msg_count == len(talk)

    def test_a_join_inside_the_trimmed_part_starts_at_the_top(self, default_conversation, default_config,
                                                              another_example_skyrim_npc_character, monkeypatch):
        conv = default_conversation
        conv._Conversation__messages = _thread(default_config, 4)
        conv.add_or_update_character([another_example_skyrim_npc_character])
        thread = conv._Conversation__messages
        for i in range(5, 21):
            thread.add_message(UserMessage(default_config, f"player line {i}", "Sebastian"))
        monkeypatch.setattr(conv._Conversation__llm_client, "is_too_long", lambda messages, pct: len(messages) > 6)
        conv._Conversation__update_conversation_type()
        assert conv.joined_at() == {another_example_skyrim_npc_character.name: 0}
