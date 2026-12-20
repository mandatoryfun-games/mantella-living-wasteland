"""A goodbye ends a conversation when it is said as one - not when its words turn up inside a longer sentence.

"I was just talking to someone on the radio. Never mind that." ended the conversation it was said in: any of
the settings page's words anywhere in a line counted. Now the words must stand on their own: alone, or with
only what people put around a goodbye (an "okay", a "then", the name of someone in the conversation, an "I've
got to go"), in a sentence of their own or set off by a comma. The lines below are ones said in game, as the
speech-to-text wrote them - about half without any punctuation.
"""
import pytest

from src.goodbye import said_goodbye
from src.http.communication_constants import communication_constants as cc
from tests.test_conversation_flows import _collect_npc_responses, _dump, _find_end_action, _make_player_input
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (fixture)
from tests.test_game_manager import setup_conversation
from tests.test_live_link import PIPER, clock, hold, link, live_lines, npc, picture  # noqa: F401  (fixtures)

WORDS = ["goodbye", "bye", "good-bye", "good bye", "good-by", "good by", "good to buy", "cool story", "nevermind",
         "never mind", "see ya", "see you later", "good night", "goodnight", "catch you later"]
HERE = ["Piper", "Curie", "Bob Miller"]

GOODBYES = [
    "See you later", "Bye", "Goodbye", "Good-bye.", "Catch you later.", "See you later then", "See you later!",
    "Alright, see you later", "Okay, bye", "Gotta go, bye", "Bye, Curie", "Bye, Bob", "Bye Curie", "goodbye piper",
    "See you later  Bye", "Never mind, never mind", "Alright, gotta go. See you later.",
    "All right. See you later. Bye.", "Alright, see you later then.", "I'll see you later",
    "Alright, I'll see you here Goodbye", "Thanks for the help, goodbye.", "Well, good night everyone",
    "Have a good night", "Never mind.", "Oh, never mind then", "Bye for now", "Cool story, bro",
    "I have to go now, see you later Piper",
]

NOT_GOODBYES = [
    "I was just talking to someone on the radio. Never mind that.",
    "Never mind that",
    "Never mind about the generator, what about the water?",
    "Say bye or see you later to end it",
    "He said goodbye to his family before the war and never saw them again",
    "I never said goodbye",
    "Did you say goodbye to her?",
    "It's a good night for a walk",
    "That's a cool story, tell me more",
    "Say goodbye to your friends for me",
    "Well, we'll see you at the bar later on. We've got the Elvis dude still singing here",
    "I'll see you at the bar later on",
    "We're going to meet at the bar later",
    "Maybe by the river",
    "I said good day",
    "",
]


class TestTheRule:

    @pytest.mark.parametrize("line", GOODBYES)
    def test_said_as_a_goodbye(self, line):
        assert said_goodbye(line, WORDS, HERE), line

    @pytest.mark.parametrize("line", NOT_GOODBYES)
    def test_its_words_inside_a_sentence(self, line):
        assert not said_goodbye(line, WORDS, HERE), line

    def test_a_name_counts_only_for_someone_in_the_conversation(self):
        assert said_goodbye("bye curie", WORDS, ["Curie"])
        assert not said_goodbye("bye sanctuary", WORDS, ["Curie"])

    def test_no_words_set_end_nothing(self):
        assert not said_goodbye("Goodbye", [], HERE)


@pytest.fixture
def talk(scripted_game_manager, default_config, example_start_conversation_request,
         example_continue_conversation_request):
    """A running conversation with the settings page's words as above; say(text) -> did it end?"""
    default_config.end_conversation_keyword = ", ".join(WORDS)
    cont = _dump(example_continue_conversation_request)
    setup_conversation(scripted_game_manager, _dump(example_start_conversation_request), cont)

    def say(text: str) -> bool:
        first = scripted_game_manager.player_input(_make_player_input(text))
        return bool(_find_end_action([first] + _collect_npc_responses(scripted_game_manager, cont)))
    say.npc = next(c for c in scripted_game_manager._GameStateManager__talk.context.npcs_in_conversation
                   .get_all_characters() if not c.is_player_character)
    return say


class TestInAConversation:

    def test_never_mind_that_carries_on(self, talk):
        assert not talk("I was just talking to someone on the radio. Never mind that.")
        assert not talk("He never said goodbye, you know")
        assert talk("Never mind.")

    def test_a_goodbye_after_other_words_ends_it(self, talk):
        assert talk("Alright, gotta go. See you later.")

    def test_a_goodbye_with_their_name_and_no_comma_ends_it(self, talk):
        assert talk(f"bye {talk.npc.name.lower()}")


class TestOnTheOpenMic:

    def _talking_with_piper(self, link, clock):
        link.set_goodbyes(WORDS)
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))
        link.said("How are things?", end=clock())
        hold(link, clock, picture(npc(PIPER, "Piper"), look=PIPER))

    def test_never_mind_that_ends_nothing(self, link, clock, live_lines):
        self._talking_with_piper(link, clock)
        link.said("Never mind that", end=clock())
        assert not any("END (goodbye)" in l for l in live_lines())

    def test_a_goodbye_with_her_name_and_no_comma_ends_it(self, link, clock, live_lines):
        self._talking_with_piper(link, clock)
        link.said("Bye Piper", end=clock())
        assert any(l.startswith("LIVE open mic: END (goodbye): Piper") for l in live_lines())

    def test_the_open_mic_and_the_conversation_agree(self):
        # one rule for both: a line the open mic takes for a goodbye must end Mantella's conversation too
        from src.open_mic_rules import keyword_goodbye
        ours = keyword_goodbye(WORDS)
        for line in GOODBYES + NOT_GOODBYES:
            assert ours(line, HERE) == said_goodbye(line, WORDS, HERE), line
