"""Settlers talking among themselves sound like people who live side by side: a greeting is a whole
conversation, a remark can go unanswered, and nobody announces work or plans that never happen in the game
("I was reviewing the storage crates", "I shall assist with the transport of the materials")."""
import pytest

from src.conversation.conversation_type import radiant


class TestTheShapesASettlerChatTakes:

    def _radiant(self, default_config, roll, monkeypatch):
        monkeypatch.setattr("random.random", lambda: roll)
        return radiant(default_config)

    def test_a_greeting_in_passing(self, default_config, default_context, monkeypatch):
        from src.llm.message_thread import message_thread
        r = self._radiant(default_config, 0.1, monkeypatch)
        assert r._effective_turns() == 0
        text = r.get_user_message(default_context, message_thread(default_config, "system")).text
        assert "greeting in passing" in text and "No topic" in text

    def test_a_passing_remark(self, default_config, default_context, monkeypatch):
        from src.llm.message_thread import message_thread
        r = self._radiant(default_config, 0.4, monkeypatch)
        assert r._effective_turns() == 0
        text = r.get_user_message(default_context, message_thread(default_config, "system")).text
        assert "passing remark" in text and "greeting in passing" not in text

    def test_a_greeting_is_handed_no_topic_to_change(self, default_config, default_context, monkeypatch):
        """The "you've recently talked about X - bring up a different topic" hint gave a bare greeting a topic."""
        from types import SimpleNamespace
        from src.llm.message_thread import message_thread
        default_context._Context__conversation_db = SimpleNamespace(
            get_recent_radiant_topics=lambda *a, **k: ["The stores are short of salt again, I counted twice."])
        greeting = self._radiant(default_config, 0.1, monkeypatch)
        assert "recently talked about" not in greeting.get_user_message(default_context, message_thread(default_config, "system")).text
        chat = self._radiant(default_config, 0.9, monkeypatch)
        assert "recently talked about" in chat.get_user_message(default_context, message_thread(default_config, "system")).text

    def test_otherwise_a_chat_of_the_configured_length(self, default_config, monkeypatch):
        r = self._radiant(default_config, 0.9, monkeypatch)
        assert r._effective_turns() == int(default_config.radiant_max_turns) > 0

    def test_the_greeting_is_the_commonest_shape(self):
        assert radiant.GREETING_CHANCE > radiant.SOLO_REMARK_CHANCE
        assert radiant.GREETING_CHANCE + radiant.SOLO_REMARK_CHANCE < 1.0


class TestWhatTheyAreToldAboutTalking:

    def test_the_start_asks_for_a_greeting_or_a_remark_not_a_plan(self, default_config):
        start = default_config.radiant_start_prompt
        assert "greetings are not needed" not in start
        assert "greeting" in start and "I was thinking" in start and "fetch" in start

    def test_settler_chats_carry_the_rule_that_nothing_they_say_happens(self, default_context):
        assert "TALKING AMONG YOURSELVES" in default_context.get_game_context(radiant=True)
        assert "TALKING AMONG YOURSELVES" not in default_context.get_game_context()


class TestTwoWhoHaveBeenTogetherAllAfternoon:
    """Deacon and Curie on the couch together greeted each other at every chat. Two who were talking together
    not long ago get no greeting shape, and are told to go on from where they are."""

    def _context_with_last_talk(self, default_context, day_then, ended_at=0.0):
        from types import SimpleNamespace
        default_context._Context__game_days = 100.5
        default_context._Context__conversation_db = SimpleNamespace(
            last_talk_between=lambda world, names: (day_then, ended_at),
            get_recent_radiant_topics=lambda *a, **k: [])
        return default_context

    def test_a_talk_the_crash_recovery_closed_is_of_unknown_age_not_recent(self, default_config, default_context, monkeypatch):
        """A conversation closed by orphan recovery has no game day. The clock said it ended just now, so for
        two real hours after a restart every pair was "together" whatever the gap in the game."""
        import time
        from src.llm.message_thread import message_thread
        ctx = self._context_with_last_talk(default_context, None, ended_at=time.time() - 60)
        monkeypatch.setattr("random.random", lambda: 0.1)
        text = radiant(default_config).get_user_message(ctx, message_thread(default_config, "system")).text
        assert "greeting in passing" in text and "No hello" not in text

    def test_their_remark_share_is_the_usual_one_not_the_greetings_too(self, default_config, default_context, monkeypatch):
        from src.llm.message_thread import message_thread
        ctx = self._context_with_last_talk(default_context, 100.4)
        shapes = {}
        for roll in (0.1, 0.2, 0.4):
            monkeypatch.setattr("random.random", lambda roll=roll: roll)
            r = radiant(default_config)
            r.get_user_message(ctx, message_thread(default_config, "system"))
            shapes[roll] = r._mode
        assert shapes == {0.1: "remark", 0.2: "chat", 0.4: "chat"}, shapes

    def test_no_hello_between_them(self, default_config, default_context, monkeypatch):
        from src.llm.message_thread import message_thread
        ctx = self._context_with_last_talk(default_context, 100.4)        # 2.4 game hours ago
        monkeypatch.setattr("random.random", lambda: 0.1)
        r = radiant(default_config)
        text = r.get_user_message(ctx, message_thread(default_config, "system")).text
        assert "greeting in passing" not in text and "No hello" in text

    def test_a_day_apart_and_a_greeting_is_natural_again(self, default_config, default_context, monkeypatch):
        from src.llm.message_thread import message_thread
        ctx = self._context_with_last_talk(default_context, 99.2)         # yesterday
        monkeypatch.setattr("random.random", lambda: 0.1)
        r = radiant(default_config)
        text = r.get_user_message(ctx, message_thread(default_config, "system")).text
        assert "greeting in passing" in text and "No hello" not in text

    def test_the_database_knows_when_two_last_talked(self, tmp_path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(tmp_path / "conversations.db")
        both = db.start_conversation("w1", started_at=1000.0)
        db.save_message(both, "w1", "Deacon", "1", "assistant", "Deacon: Quiet one.", created_at=1001.0)
        db.save_message(both, "w1", "Curie", "2", "user", "(a minute goes by)", created_at=1001.5)
        db.end_conversation(both, game_days=100.4, ended_at=1002.0)
        alone = db.start_conversation("w1", started_at=2000.0)
        db.save_message(alone, "w1", "Deacon", "1", "assistant", "Deacon: Hm.", created_at=2001.0)
        db.end_conversation(alone, game_days=100.6, ended_at=2002.0)
        running = db.start_conversation("w1", started_at=3000.0)
        db.save_message(running, "w1", "Deacon", "1", "user", "x", created_at=3001.0)
        db.save_message(running, "w1", "Curie", "2", "user", "x", created_at=3001.0)
        assert db.last_talk_between("w1", ["Deacon", "Curie"]) == (100.4, 1002.0)   # the pair's, not Deacon's alone
        assert db.last_talk_between("w1", ["Deacon", "Piper"]) is None
