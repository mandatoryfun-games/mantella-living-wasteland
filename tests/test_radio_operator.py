"""The switchboard operator: a machine voice that connects your calls.

Using the handset reaches an OPERATOR, not a person: it asks who you
want, connects you if that contact exists, and hangs up if it does not.
Before this, an unrecognised hail fell silently through to the pilot - a
call for a companion was answered by the pilot with nothing to indicate
the dial had failed.

Its lines are fixed, so they are spoken WITHOUT an LLM round trip: the
operator answers instantly, and it can never improvise or roleplay.

One deliberate softening of the original design: a mishear gets a second
chance before the line drops, because speech recognition mangles exactly
the short names this feature depends on ("Call Kate" can arrive as "Colcate").
"""
import pytest

from src.radio_contacts import RadioContacts
from src.radio_operator import RadioOperator


@pytest.fixture
def book(tmp_path):
    contacts = RadioContacts(path=tmp_path / "c.json")
    contacts.observe(name="Cait", is_companion=True, is_pilot=False,
                     voice_model="Cait", gender=1, ref_id="0002F20",
                     in_game_voice="NPCFCait", csv_voice="npcfcait")
    contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                     voice_model="rand_m12", gender=0, ref_id="06EBC7")
    return contacts


class TestGreeting:

    def test_opens_by_asking_for_a_name(self):
        # Reworded from a question to an instruction: it also has
        # to say what the tone that follows it is for, and "say the name
        # after the tone" is clearer than asking and then beeping.
        line = RadioOperator().greet()
        assert line
        assert "name" in line.lower()
        assert "tone" in line.lower()

    def test_the_operator_persona_is_a_machine(self, book):
        persona = RadioOperator().persona(book)
        assert persona["voice_model"].startswith("robot")
        assert "operator" in persona["name"].lower()


class TestConnecting:

    def test_a_known_contact_is_put_through(self, book):
        result = RadioOperator().hail("Cait, come in", book)
        assert result.persona["name"] == "Cait"
        assert not result.hang_up

    def test_the_operator_stays_silent_on_connecting(self, book):
        # The contact answering is the connection signal - they pick up the
        # phone. An operator line here would also be spoken in the callee's
        # voice, since the persona swap happens first.
        assert RadioOperator().hail("Cait", book).line == ""

    def test_a_mangled_name_still_connects(self, book):
        result = RadioOperator().hail("Colcate", book)
        assert result.persona["name"] == "Cait"

    def test_connecting_carries_the_full_voice_identity(self, book):
        result = RadioOperator().hail("Cait", book)
        assert result.persona["in_game_voice"] == "NPCFCait"


class TestUnknownContact:

    def test_first_miss_asks_you_to_repeat(self, book):
        result = RadioOperator().hail("Preston", book)
        assert result.persona is None
        assert not result.hang_up
        assert "again" in result.line.lower()

    def test_the_last_miss_hangs_up(self, book):
        # Three attempts, not two: in game the channel was cleared three
        # times in four minutes while the player worked out who was on file.
        operator = RadioOperator()
        for _ in range(RadioOperator.MAX_ATTEMPTS - 1):
            assert not operator.hail("Preston", book).hang_up
        result = operator.hail("Preston", book)
        assert result.persona is None
        assert result.hang_up
        assert "no contact" in result.line.lower()

    def test_a_retry_that_lands_still_connects(self, book):
        operator = RadioOperator()
        operator.hail("Preston", book)
        result = operator.hail("Cait", book)
        assert result.persona["name"] == "Cait"
        assert not result.hang_up

    def test_the_miss_line_names_who_is_reachable(self, book):
        line = RadioOperator().hail("Preston", book).line
        assert "Cait" in line and "Kessler" in line


class TestOnceConnectedItStopsListening:

    def test_after_connecting_further_speech_is_not_dialled(self, book):
        operator = RadioOperator()
        operator.hail("Cait", book)
        # Ordinary conversation must not re-dial or hang up.
        assert operator.hail("Okay, thanks", book) is None
        assert operator.hail("Kessler", book) is None

    def test_connected_state_is_reported(self, book):
        operator = RadioOperator()
        assert not operator.is_connected
        operator.hail("Cait", book)
        assert operator.is_connected


class TestEmptyBook:

    def test_with_no_contacts_it_says_so_and_hangs_up(self, tmp_path):
        empty = RadioContacts(path=tmp_path / "empty.json")
        result = RadioOperator().hail("Cait", empty)
        assert result.hang_up
        assert result.persona is None
