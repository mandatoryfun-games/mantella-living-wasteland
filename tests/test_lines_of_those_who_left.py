"""Someone the game takes out of the conversation says nothing more.

Walking off from Curie and Piper, the game took both out of the conversation at once; the server learned of it only
with a full rebuild, minutes away, and lines already made for them went on: Curie's long reply played out, and a line
of Piper's, made before she left, played half a minute later. The live link sees the game's conversation four times
a second: whoever drops out of it is told to the server at once, and their lines not yet played are dropped.
"""
from src.live_link import LiveLink
from src.llm.sentence import Sentence
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
from src.llm.sentence_queue import SentenceQueue
from tests.test_live_link import Clock, npc, picture
from tests.test_the_pilot_knows_where_she_is import flight  # noqa: F401  (fixture)

CAIT, CURIE, PIPER = "00079305", "00102249", "00002F1F"


class TestTheLiveLinkTellsWhoDroppedOut:

    def _link(self):
        clock = Clock()
        link = LiveLink(now=clock)
        out = []
        link.on_dropped_out = out.append
        return link, clock, out

    def test_those_the_game_took_out_are_told(self):
        link, clock, out = self._link()
        people = (npc(CAIT, "Cait"), npc(CURIE, "Curie"), npc(PIPER, "Piper"))
        link.take(picture(*people, ids=(CAIT, CURIE, PIPER), player_in=True))
        clock.tick()
        link.take(picture(*people, ids=(CAIT,), player_in=True))
        assert out == [[CURIE, PIPER]] or sorted(out[0]) == sorted([CURIE, PIPER]), out

    def test_a_conversation_that_ended_is_no_one_dropping_out(self):
        # it ending goes its own way (its parting words still play)
        link, clock, out = self._link()
        people = (npc(CAIT, "Cait"), npc(PIPER, "Piper"))
        link.take(picture(*people, ids=(CAIT, PIPER), player_in=True))
        clock.tick()
        link.take(picture(*people, ids=(), player_in=False))
        assert out == []

    def test_someone_joining_is_no_one_dropping_out(self):
        link, clock, out = self._link()
        people = (npc(CAIT, "Cait"), npc(PIPER, "Piper"))
        link.take(picture(*people, ids=(CAIT,), player_in=True))
        clock.tick()
        link.take(picture(*people, ids=(CAIT, PIPER), player_in=True))
        assert out == []


class TestTheServerDropsThem:

    def test_the_live_link_drops_the_lines_of_one_who_left(self, flight):
        import src.live_link as live
        talk = flight.talk
        queue = talk._Conversation__sentences
        queue.put(_line(flight.pilot, "One more thing before you go."))
        before = queue.qsize()
        live.live_link.on_dropped_out(["000A57DC"])               # the game took the pilot out
        assert queue.qsize() == before - 1


class _Speaker:
    def __init__(self, name, ref):
        self.name, self.ref_id, self.is_player_character = name, ref, False


def _line(speaker, text):
    return Sentence(SentenceContent(speaker, text, SentenceTypeEnum.SPEECH, False), "voice.wav", 2.0)


class TestTheirLinesAreDropped:

    def test_only_theirs(self):
        q = SentenceQueue()
        cait, piper = _Speaker("Cait", CAIT), _Speaker("Piper", PIPER)
        for s in (_line(piper, "I'm sure Curie would help."), _line(cait, "Bloody hell."),
                  _line(piper, "Your call.")):
            q.put(s)
        assert q.drop_spoken_by(lambda speaker: speaker is not None and speaker.ref_id == PIPER) == 2
        assert q.qsize() == 1 and q.get_next_sentence().text == "Bloody hell."
