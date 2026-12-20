"""A crashed group conversation is recovered for everyone in it, each in their own words.

The lines are stored the way a running conversation stores them (Conversation's own persist): a group
reply once, under the first NPC, with the speakers' names in it; each player line once per NPC.
"""
from src.conversation.conversation_db import ConversationDB
from src.llm.messages import AssistantMessage, UserMessage
from src.llm.sentence import Sentence
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum


def _reply(config, *lines):
    m = AssistantMessage(config)
    m.is_multi_npc_message = True
    for speaker, text in lines:
        m.add_sentence(Sentence(SentenceContent(speaker, text, SentenceTypeEnum.SPEECH, False), "", 0))
    return m


def test_each_npc_gets_a_summary_with_the_right_speakers(default_conversation, default_config, default_rememberer,
                                                          example_skyrim_npc_character,
                                                          another_example_skyrim_npc_character, tmp_path, monkeypatch):
    guard, lydia = example_skyrim_npc_character, another_example_skyrim_npc_character
    conv = default_conversation
    conv.add_or_update_character([guard, lydia])
    db = ConversationDB(tmp_path / "conversations.db")
    conv._Conversation__conversation_db = db
    conv._Conversation__conversation_id = db.start_conversation(conv.context.world_id)
    from src.llm.message_thread import message_thread
    thread = conv._Conversation__messages = message_thread(default_config, "system")
    for i in range(3):
        u = UserMessage(default_config, f"Player question {i}?", "Dragonborn")
        u.is_multi_npc_message = True
        thread.add_message(u)
        thread.add_message(_reply(default_config, (guard, f"Guard answer {i}."), (lydia, f"Lydia answer {i}.")))
    conv._Conversation__persist_new_messages()          # ... and the game crashed: never ended

    seen = {}
    monkeypatch.setattr(default_rememberer, "summarize_conversation",
                        lambda text, prompt, npc_name, player_name="the player": seen.setdefault(npc_name, text) and f"{npc_name} remembers")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    default_rememberer.recover_orphaned_conversations(conv.context.npcs_in_conversation, conv.context.world_id)

    assert set(seen) == {guard.name, lydia.name}, seen
    for name in seen:
        text = seen[name]
        assert f"{guard.name}: Guard answer 0." in text and f"{lydia.name}: Lydia answer 0." in text, text
        assert f"{guard.name}: {guard.name}:" not in text                  # nobody's words filed under another
        assert text.count("Player question 1?") == 1                       # stored once per NPC, read once
    world = conv.context.world_id
    assert db.get_all_summaries(world, guard.name, guard.ref_id)[0]["content"] == f"{guard.name} remembers"
    assert db.get_all_summaries(world, lydia.name, lydia.ref_id)[0]["content"] == f"{lydia.name} remembers"
    assert db.get_orphaned_conversation_ids(world, lydia.name, lydia.ref_id) == []


def test_a_crash_after_a_few_lines_is_marked_done_without_a_summary(default_rememberer, example_skyrim_npc_character,
                                                                    example_skyrim_player_character, tmp_path, monkeypatch):
    from src.characters_manager import Characters
    db = ConversationDB(tmp_path / "conversations.db")
    cid = db.start_conversation("w1")
    npc = example_skyrim_npc_character
    db.save_message(cid, "w1", npc.name, npc.ref_id, "user", "Hello.")
    db.save_message(cid, "w1", npc.name, npc.ref_id, "assistant", "Hi.")
    calls = []
    monkeypatch.setattr(default_rememberer, "summarize_conversation", lambda *a, **k: calls.append(a) or "s")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(npc)
    default_rememberer.recover_orphaned_conversations(chars, "w1")
    assert calls == [] and db.get_orphaned_conversation_ids("w1", npc.name, npc.ref_id) == []


def test_the_running_conversation_is_left_alone(default_rememberer, example_skyrim_npc_character,
                                                example_skyrim_player_character, tmp_path, monkeypatch):
    """Recovery runs in the background as a conversation starts. The new one is 'not ended' too, and
    was summarised and closed under the player's feet."""
    from src.characters_manager import Characters
    db = ConversationDB(tmp_path / "conversations.db")
    npc = example_skyrim_npc_character
    crashed = db.start_conversation("w1", started_at=1000.0)
    live = db.start_conversation("w1", started_at=2000.0)
    for cid in (crashed, live):
        for i in range(3):
            db.save_message(cid, "w1", npc.name, npc.ref_id, "user", f"line {i} of {cid[:4]}", created_at=1000.0 + i)
            db.save_message(cid, "w1", npc.name, npc.ref_id, "assistant", f"reply {i}", created_at=1000.5 + i)
    monkeypatch.setattr(default_rememberer, "summarize_conversation", lambda *a, **k: "s")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(npc)
    default_rememberer.recover_orphaned_conversations(chars, "w1", live_conversation_id=live)
    assert db.get_orphaned_conversation_ids("w1", npc.name, npc.ref_id) == [live]


def test_a_recovered_summary_has_a_day(default_rememberer, example_skyrim_npc_character,
                                       example_skyrim_player_character, tmp_path, monkeypatch):
    """Rolling back to an earlier save filters memories by their day; one with no day stayed for good."""
    from src.characters_manager import Characters
    db = ConversationDB(tmp_path / "conversations.db")
    npc = example_skyrim_npc_character
    before = db.start_conversation("w1", started_at=500.0)
    db.end_conversation(before, game_days=312.5, ended_at=600.0)
    crashed = db.start_conversation("w1", started_at=1000.0)
    for i in range(3):
        db.save_message(crashed, "w1", npc.name, npc.ref_id, "user", f"line {i}", created_at=1000.0 + i)
        db.save_message(crashed, "w1", npc.name, npc.ref_id, "assistant", f"reply {i}", created_at=1000.5 + i)
    monkeypatch.setattr(default_rememberer, "summarize_conversation", lambda *a, **k: "s")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(npc)
    default_rememberer.recover_orphaned_conversations(chars, "w1")
    day = db.conn.execute("SELECT game_days FROM summaries WHERE npc_name = ?", (npc.name,)).fetchone()[0]
    assert day == 312.5


def test_someone_who_leaves_is_summarised_with_the_day(default_conversation, default_config, default_rememberer,
                                                       another_example_skyrim_npc_character, monkeypatch):
    import time as _time
    from tests.test_join_scoped_memory import _thread
    conv = default_conversation
    conv.add_or_update_character([another_example_skyrim_npc_character])
    conv._Conversation__messages = _thread(default_config, 8, another_example_skyrim_npc_character)
    conv.context._Context__game_days = 420.75
    seen = {}
    monkeypatch.setattr(default_rememberer, "save_conversation_state",
                        lambda *a, **k: seen.update(day=a[5] if len(a) > 5 else k.get("end_timestamp")))
    stayers = [c for c in conv.context.npcs_in_conversation.get_all_characters()
               if c.name != another_example_skyrim_npc_character.name]
    conv.add_or_update_character(stayers)                      # she leaves
    for _ in range(50):
        if seen:
            break
        _time.sleep(0.02)
    assert seen.get("day") == 420.75, seen


def test_two_npcs_crashed_apart_keep_their_own_talk(default_rememberer, example_skyrim_npc_character,
                                                    another_example_skyrim_npc_character,
                                                    example_skyrim_player_character, tmp_path, monkeypatch):
    from src.characters_manager import Characters
    db = ConversationDB(tmp_path / "conversations.db")
    a, b = example_skyrim_npc_character, another_example_skyrim_npc_character
    for npc, word in ((a, "apples"), (b, "bridges")):
        cid = db.start_conversation("w1")
        for i in range(3):
            db.save_message(cid, "w1", npc.name, npc.ref_id, "user", f"{word} {i}", created_at=1000.0 + i)
            db.save_message(cid, "w1", npc.name, npc.ref_id, "assistant", f"{word} reply {i}", created_at=1000.5 + i)
    seen = {}
    monkeypatch.setattr(default_rememberer, "summarize_conversation",
                        lambda text, prompt, npc_name, player_name="the player": seen.setdefault(npc_name, text) and "s")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    chars = Characters()
    for c in (example_skyrim_player_character, a, b):
        chars.add_or_update_character(c)
    default_rememberer.recover_orphaned_conversations(chars, "w1")
    assert "apples" in seen[a.name] and "bridges" not in seen[a.name]
    assert "bridges" in seen[b.name] and "apples" not in seen[b.name]


def test_the_switchboard_of_a_crashed_call_gets_no_memories(default_rememberer, example_skyrim_npc_character,
                                                            example_skyrim_player_character, tmp_path, monkeypatch):
    """A call that crashed with the switchboard still on the line: its lines are stored under its display
    name, and recovery gave the switchboard a summary of its own."""
    from src.characters_manager import Characters
    from src.radio_operator import OPERATOR_NAME
    db = ConversationDB(tmp_path / "conversations.db")
    npc = example_skyrim_npc_character
    cid = db.start_conversation("w1")
    for i in range(4):
        db.save_message(cid, "w1", OPERATOR_NAME, "0", "user", f"put me through {i}", created_at=1000.0 + i)
        db.save_message(cid, "w1", OPERATOR_NAME, "0", "assistant", f"Who to {i}?", created_at=1000.5 + i)
    for i in range(3):
        db.save_message(cid, "w1", npc.name, npc.ref_id, "user", f"hello {i}", created_at=1010.0 + i)
        db.save_message(cid, "w1", npc.name, npc.ref_id, "assistant", f"reply {i}", created_at=1010.5 + i)
    seen = []
    monkeypatch.setattr(default_rememberer, "summarize_conversation",
                        lambda text, prompt, npc_name, player_name="the player": seen.append(npc_name) or "s")
    monkeypatch.setattr(default_rememberer, "_Summaries__db", db)
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(npc)
    default_rememberer.recover_orphaned_conversations(chars, "w1")
    assert OPERATOR_NAME not in seen and npc.name in seen, seen
