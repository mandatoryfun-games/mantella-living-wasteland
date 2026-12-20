"""The player should not have to speak at every turn in a group. In a group, a line that did not ask the player lets another character
pick up the thread after a short beat - capped, reset when the player speaks."""
import inspect

from src.conversation import conversation as conv


def test_the_message_names_the_room_and_keeps_the_player_out():
    msg = conv.group_carry_on_message(["Cait", "Ned Gideon", "Jones"], "Sebastian")
    assert "Cait, Ned Gideon, Jones" in msg
    assert "Someone other than whoever spoke last" in msg
    assert "Do not ask Sebastian anything" in msg


def test_the_beat_is_short_and_capped():
    # near zero - the player cuts in by speaking (the wait never
    # times out once speech is detected), not by beating a timer
    assert 0.0 < conv.GROUP_BEAT_SECONDS <= 1.0
    assert 1 <= conv.GROUP_CHAIN_MAX <= 4


def test_the_beat_is_not_jittered_up_to_the_floor():
    src = inspect.getsource(conv.Conversation)
    assert "if self.__group_beat_now:\n                    # the jitter's 5 s floor would undo the short beat\n                    silence_timeout = GROUP_BEAT_SECONDS" in src


def test_the_wiring():
    src = inspect.getsource(conv.Conversation)
    # chosen only outside an add-on activity, under the cap, and when the floor is not the player's
    i = src.index("self.__group_beat_now = False")
    block = src[i:i + 500]
    assert "not addons.activity_running()" in block
    assert "self.__group_chain < GROUP_CHAIN_MAX" in block
    assert "not self.__last_line_asked_the_player()" in block
    # the player speaking resets the chain; the beat is not counted as idling
    assert "self.__group_chain = 0" in src
    assert "if not self.__group_beat_now:\n                            self.__silence_auto_response_count += 1" in src
    assert "elif self.__group_beat_now:" in src


def test_one_to_one_never_gets_the_beat():
    src = inspect.getsource(conv.Conversation)
    i = src.index("def __last_line_asked_the_player")
    assert "if len(others) < 2:\n                return True" in src[i:i + 900]


def test_the_carry_on_turn_never_says_the_player_is_quiet():
    """A "the player is listening and says nothing" line repeated in the history makes the NPCs talk
    about the player's silence; the carry-on turn must not name silence at all, not even to forbid it."""
    from src.conversation.conversation import group_carry_on_message
    msg = group_carry_on_message(["Deacon", "Piper"], "Sebastian", "Deacon")
    for word in ("says nothing", "silent", "silence", "quiet", "listening"):
        assert word not in msg.lower(), (word, msg)
    assert "Not Deacon - they just spoke. One of Piper" in msg


def test_the_default_silence_message_names_no_silence():
    """The message sent after a stretch with nobody talking: naming the silence, even to forbid
    remarks on it, made the NPCs talk about the silence."""
    from src.config.definitions.stt_definitions import STTDefinitions
    msg = STTDefinitions.get_silence_auto_response_message_config_value().default_value.lower()
    for word in ("silent", "silence", "quiet", "nothing was said"):
        assert word not in msg, (word, msg)
