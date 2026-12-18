"""Names are not forgotten.

A companion who had done a whole named NPC's job forgot that NPC: her raw lines were all in the
database, but the first diary consolidation squeezed hundreds of days into one entry that never
named them. Two fixes:
- the name lookup hands an NPC its own past lines about whoever the player names;
- consolidation works in chunks of ten summaries and is told to keep names.
"""
import types

import pytest

from src.conversation.conversation_db import ConversationDB
from src.remember import recollect
from src.remember.diary import DiaryConsolidator, CHUNK, KEEP_NAMES

WORLD = "w1"


@pytest.fixture
def db(tmp_path):
    d = ConversationDB(tmp_path / "conversations.db")
    yield d
    d.close()


def talk(db, npc, lines, game_days=600.0, t0=1000.0):
    conv = db.start_conversation(WORLD)
    db.end_conversation(conv, game_days=game_days)
    for i, (role, text) in enumerate(lines):
        db.save_message(conv, WORLD, npc, "000ABC", role, text, created_at=t0 + i)
    return conv


class TestCandidateTerms:

    def test_names_in_a_line(self):
        assert recollect.candidate_terms("Jack Cabot", {"cait"}) == ["Jack Cabot"]
        assert recollect.candidate_terms("what about the Cabot House job, Cait?", {"cait"}) == ["Cabot House"]

    def test_people_present_and_chatter_are_not_terms(self):
        assert recollect.candidate_terms("Hey Cait, what do you think?", {"cait", "sebastian"}) == []
        assert recollect.candidate_terms("Okay. Yes. Thanks", set()) == []

    def test_sentence_starts_and_punctuation(self):
        # a capitalised sentence start is not a name, and a comma separates two names
        assert recollect.candidate_terms("Remember what we did?", {"cait"}) == []
        assert recollect.candidate_terms("Wait, Cabot is weird", {"cait"}) == ["Cabot"]
        assert recollect.candidate_terms("Piper, Nick and me", {"cait"}, {"Piper Wright"}) == ["Piper", "Nick"]
        assert recollect.candidate_terms("Did you see Piper today", {"cait"}) == ["Piper"]

    def test_a_known_name_counts_in_lower_case(self):
        # speech-to-text does not always capitalise
        assert recollect.candidate_terms("remember cabot", {"cait"}, {"Cabot"}) == ["cabot"]


class TestRecollection:

    def test_cait_gets_her_own_cabot_lines(self, db):
        talk(db, "Cait", [("user", "I've got a note here to meet up with some Cabots"),
                          ("assistant", "Meeting up with some Cabots, that's what you've got written down."),
                          ("user", "to Cabot House"),
                          ("assistant", "Let's go find out what Jack Cabot's got to say.")], game_days=610.4)
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Jack Cabot")
        assert "Jack Cabot" in note and "real memories" in note
        assert "day 610" in note and 'Cait: "Let\'s go find out what Jack Cabot' in note

    def test_falls_back_to_the_last_word(self, db):
        talk(db, "Cait", [("assistant", "Those Cabots give me the creeps.")])
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Wilhelmina Cabots")
        assert "Cabots give me the creeps" in note

    def test_once_per_term_per_conversation_and_not_the_current_one(self, db):
        old = talk(db, "Cait", [("assistant", "Jack Cabot is a creepy old man.")])
        now = talk(db, "Cait", [("user", "Jack Cabot")], t0=2000.0)
        already = set()
        first = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Jack Cabot",
                                            exclude_conversation=now, already=already)
        assert "creepy" in first and 'Sebastian: "Jack Cabot"' not in first
        assert recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Jack Cabot",
                                           exclude_conversation=now, already=already) == ""

    def test_system_lines_and_unknown_names_give_nothing(self, db):
        talk(db, "Cait", [("user", "[SYSTEM: quests: Jack Cabot...]")])
        assert recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Jack Cabot") == ""
        assert recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "Elder Maxson") == ""

    def test_a_name_heard_as_it_sounds_finds_the_person(self, db):
        """"Ann" for Anne Hargraves: the lookup matched letters, so Curie was told nothing about her."""
        talk(db, "Curie", [("assistant", "Anne Hargraves asked us to clear the warehouse.")])
        note = recollect.recollection_note(db, WORLD, ["Curie"], "Sebastian", "Did you see Ann today?",
                                           known_names={"Anne Hargraves", "Curie"})
        assert "Anne Hargraves asked us" in note

    def test_a_sound_alike_shared_by_two_people_is_left(self, db):
        talk(db, "Curie", [("assistant", "Anne Hargraves asked us to clear the warehouse.")])
        assert recollect.recollection_note(db, WORLD, ["Curie"], "Sebastian", "Did you see Ann today?",
                                           known_names={"Anne Hargraves", "Anna Bell"}) == ""

    def test_the_note_stays_short(self, db):
        talk(db, "Cait", [("assistant", "Cabot " + "blah " * 200)] * 10)
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Cabot")
        assert 0 < len(note) <= recollect.MAX_NOTE_CHARS


class TestWiring:

    def test_the_players_turn_gets_the_note(self):
        import inspect
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        assert "self.__recollection(player_text, player_character.name)" in src
        assert "recollection_note(self.__conversation_db" in src


class TestSmallerReviewFixes:
    """Smaller name-lookup edge cases."""

    def test_a_name_inside_another_word_is_not_a_match(self, db):
        talk(db, "Cait", [("assistant", "The sky's gone all gray again.")])
        assert recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Ray") == ""
        talk(db, "Cait", [("assistant", "Those Cabots give me the creeps.")], t0=3000.0)
        assert "Cabots" in recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Cabot")

    def test_group_lines_are_found_for_each_speaker_and_quoted_as_their_own(self, db):
        conv = db.start_conversation(WORLD)
        db.end_conversation(conv, game_days=600.0)
        db.save_message(conv, WORLD, "Inez Mead", "000AAA", "assistant",
                        "Inez Mead: The Provisioner is late. Piper: Jack Cabot owes me a story.", created_at=1.0)
        note = recollect.recollection_note(db, WORLD, ["Piper"], "Sebastian", "Jack Cabot")
        assert "Jack Cabot owes me a story" in note and "Provisioner" not in note
        assert recollect.recollection_note(db, WORLD, ["Inez Mead"], "Sebastian", "Jack Cabot") == ""

    def test_own_lines(self):
        assert recollect.own_lines("Jack Cabot is creepy. Note: stuff", "Cait") == "Jack Cabot is creepy. Note: stuff"
        assert recollect.own_lines("Piper: hi. Nick Valentine: hello.", "Nick Valentine") == "hello."

    def test_an_arc_built_on_the_last_one_leaves_it_out_of_the_prompt(self):
        from src.remember.summaries import Summaries
        arcs = [{"content": "old 1", "game_days_from": 0.0, "game_days_to": 300.0},
                {"content": "old 2", "game_days_from": 300.0, "game_days_to": 500.0},
                {"content": "new", "game_days_from": 300.0, "game_days_to": 700.0}]
        assert [a["content"] for a in Summaries._without_covered_arcs(arcs)] == ["old 1", "new"]

    def test_a_middle_chunk_without_days_keeps_the_previous_end_day(self, db, monkeypatch):
        from src.remember import diary as diary_mod
        monkeypatch.setattr(diary_mod, "message_thread", lambda cfg, prompt: _Thread(prompt))
        monkeypatch.setattr(diary_mod, "UserMessage", lambda cfg, text: text)
        for i in range(25):
            db.save_summary(WORLD, "Cait", "000ABC", f"summary {i}", 100.0 + i, 101.0 + i,
                            game_days=(None if 10 <= i < 20 else 600.0 + i))
        DiaryConsolidator(db, FakeClient(), config(), "English", "Fallout4").maybe_consolidate(
            WORLD, "Cait", "000ABC", current_game_days=700.0)
        days = [(e["game_days_from"], e["game_days_to"]) for e in db.get_all_diary_entries(WORLD, "Cait", "000ABC")]
        assert days == [(0.0, 609.0), (609.0, 609.0), (609.0, 700.0)]

    def test_one_consolidation_per_companion_at_a_time(self):
        import inspect
        from src.remember import summaries
        src = inspect.getsource(summaries)
        assert "if key in _consolidating:" in src and "_consolidating.discard(key)" in src


class TestTurnNotesSkipTheEventFilter:

    def test_notes_are_added_after_the_filter(self):
        import inspect
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        assert src.count("self.__turn_notes.append(note)") == 5      # clothes, name lookup, chart places (v155), memory graph, farter
        assert "message.add_event(list(turn_notes))" in src


class FakeClient:
    def __init__(self):
        self.prompts, self.inputs = [], []

    def override_params(self, **kwargs):
        import contextlib
        return contextlib.nullcontext()

    def request_call(self, thread, model_override=None, timeout=None):
        msgs = thread.get_openai_messages()
        self.prompts.append(msgs[0]["content"])
        self.inputs.append(msgs[-1]["content"])
        return f"Dear Diary, entry {len(self.prompts)}."


def config():
    c = types.SimpleNamespace(diary_interval_days=1, diary_min_summaries=3, summary_model=None,
                              diary_prompt="Write {name}'s diary in {language} for {game}, about {player_name}.")
    # message_thread needs a few config fields
    for k, v in dict(system_message_prompt="", max_count_events=5, game="Fallout4",
                     image_llm_api="", remove_mei_folders=False).items():
        setattr(c, k, v)
    return c


class TestChunkedDiaries:

    def test_a_long_backlog_becomes_one_entry_per_ten_summaries_with_names_kept(self, db, monkeypatch):
        from src.remember import diary as diary_mod
        monkeypatch.setattr(diary_mod, "message_thread", lambda cfg, prompt: _Thread(prompt))
        monkeypatch.setattr(diary_mod, "UserMessage", lambda cfg, text: text)
        for i in range(25):
            db.save_summary(WORLD, "Cait", "000ABC", f"summary {i} about Cabot House", 100.0 + i, 101.0 + i,
                            game_days=600.0 + i)
        client = FakeClient()
        cons = DiaryConsolidator(db, client, config(), "English", "Fallout4")
        assert cons.maybe_consolidate(WORLD, "Cait", "000ABC", current_game_days=700.0)
        entries = db.get_all_diary_entries(WORLD, "Cait", "000ABC")
        assert len(entries) == 3 == len(client.prompts)               # 10 + 10 + 5
        assert all(p.endswith(KEEP_NAMES) for p in client.prompts)
        assert "summary 0 " in client.inputs[0] and "summary 9 " in client.inputs[0] and "summary 10 " not in client.inputs[0]
        days = [(e["game_days_from"], e["game_days_to"]) for e in entries]
        assert days == [(0.0, 609.0), (609.0, 619.0), (619.0, 700.0)]
        assert db.get_all_summaries(WORLD, "Cait", "000ABC") == []

    def test_a_failed_chunk_keeps_the_rest_as_summaries(self, db, monkeypatch):
        from src.remember import diary as diary_mod
        monkeypatch.setattr(diary_mod, "message_thread", lambda cfg, prompt: _Thread(prompt))
        monkeypatch.setattr(diary_mod, "UserMessage", lambda cfg, text: text)
        for i in range(15):
            db.save_summary(WORLD, "Cait", "000ABC", f"summary {i}", 100.0 + i, 101.0 + i, game_days=600.0 + i)
        client = FakeClient()
        calls = {"n": 0}

        def flaky(thread, model_override=None, timeout=None):
            calls["n"] += 1
            return "Dear Diary." if calls["n"] == 1 else ""
        client.request_call = flaky
        cons = DiaryConsolidator(db, client, config(), "English", "Fallout4")
        assert cons.maybe_consolidate(WORLD, "Cait", "000ABC", current_game_days=700.0)
        assert len(db.get_all_diary_entries(WORLD, "Cait", "000ABC")) == 1
        assert len(db.get_all_summaries(WORLD, "Cait", "000ABC")) == 5     # the second chunk stays

    def test_chunk_size(self):
        assert CHUNK == 10


class _Thread:
    def __init__(self, prompt):
        self.msgs = [{"role": "system", "content": prompt}]

    def add_message(self, text):
        self.msgs.append({"role": "user", "content": text})

    def get_openai_messages(self):
        return self.msgs


class TestArcKeepsNames:

    def test_the_arc_prompt_gets_the_names_rule(self):
        import inspect
        from src.remember import arc
        assert "prompt += KEEP_NAMES" in inspect.getsource(arc)


class TestArcsKeepTheDiaries:

    def test_an_arc_reads_only_new_diaries_builds_on_the_last_arc_and_deletes_nothing(self, db, monkeypatch):
        from src.remember import arc as arc_mod
        from src.remember.arc import ArcConsolidator
        monkeypatch.setattr(arc_mod, "message_thread", lambda cfg, prompt: _Thread(prompt))
        monkeypatch.setattr(arc_mod, "UserMessage", lambda cfg, text: text)
        db.save_character_arc(WORLD, "Cait", "000ABC", "I came from Combat Zone.", game_days_from=0.0,
                              game_days_to=500.0, diary_from_ts=1.0, diary_to_ts=50.0)
        for i, ts in enumerate((40.0, 60.0, 70.0, 80.0)):
            db.save_diary_entry(WORLD, "Cait", "000ABC", f"diary {i} Jack Cabot", game_days_from=400.0 + i,
                                game_days_to=401.0 + i, summaries_from_ts=ts - 1, summaries_to_ts=ts)
        cfg = types.SimpleNamespace(arc_interval_days=1, arc_min_diaries=3, summary_model=None,
                                    arc_prompt="Write {name}'s arc in {language} for {game}, about {player_name}.")
        client = FakeClient()
        assert ArcConsolidator(db, client, cfg, "English", "Fallout4").maybe_consolidate(WORLD, "Cait", "000ABC", 700.0)
        sent = client.inputs[0]
        assert sent.startswith("Your story so far:\nI came from Combat Zone.")
        assert "diary 0" not in sent and all(f"diary {i}" in sent for i in (1, 2, 3))
        assert len(db.get_all_diary_entries(WORLD, "Cait", "000ABC")) == 4        # nothing deleted
        assert KEEP_NAMES in client.prompts[0]

    def test_old_diaries_alone_do_not_trigger_a_new_arc(self, db, monkeypatch):
        from src.remember.arc import ArcConsolidator
        db.save_character_arc(WORLD, "Cait", "000ABC", "arc", game_days_from=0.0, game_days_to=500.0,
                              diary_from_ts=1.0, diary_to_ts=100.0)
        for ts in (10.0, 20.0, 30.0):           # e.g. rebuilt history, all before the arc
            db.save_diary_entry(WORLD, "Cait", "000ABC", "old", game_days_from=1.0, game_days_to=2.0,
                                summaries_from_ts=ts - 1, summaries_to_ts=ts)
        cfg = types.SimpleNamespace(arc_interval_days=1, arc_min_diaries=3, summary_model=None, arc_prompt="x")
        assert not ArcConsolidator(db, FakeClient(), cfg, "English", "Fallout4").maybe_consolidate(WORLD, "Cait", "000ABC", 700.0)
