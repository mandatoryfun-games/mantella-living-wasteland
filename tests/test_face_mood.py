"""Facial moods: [mood: X] -> one face action per change, never spoken."""
from src.face_mood import extract_mood, mood_id, MoodTracker, MOODS, ACTION_PREFIX, MOOD_RULE
from src.llm.output.sentence_accumulator import sentence_accumulator


def test_tags_are_stripped_and_mapped():
    text, fid = extract_mood("[mood: amused] Ha! You should see your face.")
    assert text == "Ha! You should see your face." and fid == MOODS["amused"]
    assert extract_mood("(mood: Angry) Get out.") == ("Get out.", MOODS["angry"])
    assert mood_id("furious") == MOODS["angry"] and mood_id("In  Pain") == MOODS["in pain"]


def test_unknown_mood_is_stripped_but_sends_nothing():
    text, fid = extract_mood("[mood: transcendent] Well then.")
    assert text == "Well then." and fid is None


def test_plain_text_untouched():
    assert extract_mood("What's your mood today?") == ("What's your mood today?", None)


def test_every_id_is_a_fallout4_esm_keyword():
    assert all(0 < v < 0x01000000 for v in MOODS.values())
    assert len(set(MOODS.values())) == len(MOODS)


def test_one_action_per_change_and_neutral_is_the_own_face():
    t = MoodTracker()
    assert t.action_for("Cait", MOODS["neutral"]) is None                  # nothing to undo yet
    assert t.action_for("Cait", MOODS["amused"]) == {"identifier": f"{ACTION_PREFIX}{MOODS['amused']}"}
    assert t.action_for("Cait", MOODS["amused"]) is None                   # unchanged
    assert t.action_for("Cait", MOODS["neutral"]) == {"identifier": f"{ACTION_PREFIX}0"}   # reset, not Neutral
    assert t.action_for("Piper", MOODS["sad"])["identifier"].endswith(str(MOODS["sad"]))
    assert t.action_for("Cait", None) is None and t.action_for("", MOODS["sad"]) is None


def test_the_stream_lifts_mood_tags():
    assert sentence_accumulator.TOKEN.search("[mood: worried] Are you alright?")


def test_rule_lists_only_known_moods():
    listed = MOOD_RULE.split("X is one of: ")[1].split(".")[0]
    for word in (w.strip() for w in listed.split(",")):
        assert mood_id(word) is not None, word


def test_wear_parser_turns_a_tag_into_a_face_action_and_strips_it():
    from src.llm.output.wear_parser import wear_parser
    content = type("C", (), {})()
    content.text = "[mood: sad] I miss them."
    content.actions = []
    content.speaker = type("S", (), {"name": "Piper", "get_custom_character_value": lambda self, k: ""})()
    wear_parser(mood_tracker=MoodTracker()).modify_sentence_content(content, None, type("St", (), {})())
    assert content.text == "I miss them."
    assert content.actions == [{"identifier": f"{ACTION_PREFIX}{MOODS['sad']}"}]
