"""A name that is not in the room is never read aloud, and the flight
events do not address a pilot who is not there.

With companions present and the pilot not in the conversation, a flight
request raised the event "As the pilot, read the destination back", the
model answered as "Pilot <name>: Confirmed...", and since no such
participant exists the parser handed the whole line to the current
speaker - who read the pilot's label out loud, then his lines.

Rules:
- a line opening with a two-or-three-word capitalised name that matches
  nobody in the conversation loses the name; the words stay with the
  current speaker;
- the request event only says "as the pilot" when a pilot is in the
  conversation; otherwise it is the pilot up front, over the intercom,
  for the passengers to hear.
"""
import inspect

from src.characters_manager import Characters
from src.llm.output.change_character_parser import change_character_parser
from src.llm.output.output_parser import sentence_generation_settings
from src.flight_command import request_event, Destination


def _parser(*npcs):
    chars = Characters()
    for c in npcs:
        chars.add_or_update_character(c)
    return change_character_parser(chars)


class TestUnknownSpeakerPrefix:

    def test_an_absent_pilots_line_is_dropped_whole(self, example_skyrim_npc_character):
        # Dropping only the label left the words with the current speaker,
        # who then greeted himself with the departed pilot's line. Label
        # and words go together.
        p = _parser(example_skyrim_npc_character)
        settings = sentence_generation_settings(example_skyrim_npc_character)
        cut, rest = p.cut_sentence("Pilot Kessler: Yeah, Nate?", settings)
        assert cut is None
        assert rest == ""
        assert settings.drop_absent_speaker
        assert settings.current_speaker is example_skyrim_npc_character

    def test_a_present_speaker_still_switches(self, example_skyrim_npc_character, another_example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character, another_example_skyrim_npc_character)
        settings = sentence_generation_settings(example_skyrim_npc_character)
        cut, rest = p.cut_sentence(f"{another_example_skyrim_npc_character.name}: Hello there.", settings)
        assert settings.current_speaker is another_example_skyrim_npc_character

    def test_an_ordinary_colon_is_untouched(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        settings = sentence_generation_settings(example_skyrim_npc_character)
        for line in ("Here's the thing: no.", "Listen: it is late.", "3 caps: that's all"):
            cut, rest = p.cut_sentence(line, settings)
            assert rest == line, line


class TestTheEventFitsWhoIsThere:

    def test_with_a_pilot_present(self):
        e = request_event(Destination("Goodneighbor", "marker", "Fallout4.esm", 1), pilot_present=True)
        assert "As the pilot" in e

    def test_without_a_pilot_it_is_the_intercom(self):
        e = request_event(Destination("Goodneighbor", "marker", "Fallout4.esm", 1), pilot_present=False)
        assert "As the pilot" not in e
        assert "not in this conversation" in e or "not part of this conversation" in e
        assert "Goodneighbor" in e and "say when" in e.lower()
        assert "do not speak as the pilot" in e.lower() or "do not answer as the pilot" in e.lower()

    def test_game_manager_checks_for_a_pilot(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "pilot_present=" in src
        assert '"My Pilot"' in src
