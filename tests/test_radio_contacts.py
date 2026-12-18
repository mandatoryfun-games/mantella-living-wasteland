"""Radio handset phase 1: the contact book.

The handset must call people who are UNLOADED (the whole point), so their
identity - name, voice, gender - has to be captured while they are around:
every conversation with the pilot or a companion records them. Settlers and
one-off NPCs are not contacts (outgoing calls are scoped to the pilot and
companions).
"""
import json

from src.radio_contacts import RadioContacts


def _make(tmp_path):
    return RadioContacts(path=tmp_path / "radio_contacts.json")


class TestCapture:

    def test_companion_is_recorded(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Piper", is_companion=True, is_pilot=False,
                  voice_model="npcfpiper", gender=1, ref_id="0002F1F")
        assert c.get("Piper")["voice_model"] == "npcfpiper"

    def test_pilot_is_recorded(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m07", gender=0, ref_id="FF001234")
        assert c.get("Pilot Kessler")["is_pilot"] is True

    def test_bystanders_are_not_contacts(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Gunner", is_companion=False, is_pilot=False,
                  voice_model="gunnermale01", gender=0, ref_id="0009999")
        assert c.get("Gunner") is None

    def test_persists_across_instances(self, tmp_path):
        _make(tmp_path).observe(name="Cait", is_companion=True, is_pilot=False,
                                voice_model="npcfcait", gender=1, ref_id="0002F20")
        assert _make(tmp_path).get("Cait")["voice_model"] == "npcfcait"

    def test_location_recorded_and_survives_recapture(self, tmp_path):
        # Follower context: "where are you?" must be answerable. The location
        # is written by the sighting hook and must not be wiped when the same
        # contact is re-observed next conversation.
        c = _make(tmp_path)
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="npcfcait", gender=1, ref_id="0002F20")
        c.record_location("0002F20", "Sanctuary")
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="npcfcait", gender=1, ref_id="0002F20")
        assert c.get("Cait")["last_seen"] == "Sanctuary"
        assert _make(tmp_path).get("Cait")["last_seen"] == "Sanctuary"

    def test_recapture_updates_voice(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m07", gender=0, ref_id="FF001234")
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m09", gender=0, ref_id="FF001234")
        assert c.get("Pilot Kessler")["voice_model"] == "rand_m09"


class TestDialing:

    def test_spoken_name_matches_exactly(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m07", gender=0, ref_id="FF001234")
        assert c.match("pilot kessler")["name"] == "Pilot Kessler"

    def test_partial_name_matches(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m07", gender=0, ref_id="FF001234")
        # STT will hear the bare surname, or "call" plus the surname
        assert c.match("Kessler")["name"] == "Pilot Kessler"
        assert c.match("call kessler please")["name"] == "Pilot Kessler"

    def test_mangled_transcription_still_dials(self, tmp_path):
        # "Call <short name>" can be transcribed as one mangled word and the
        # dial found nobody, so the channel stayed on its pilot default.
        # Short names are exactly what speech recognition mangles, and the
        # contact names were already in whisper's prompt - so matching has
        # to tolerate a near miss.
        c = _make(tmp_path)
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="Cait", gender=1, ref_id="0002F20")
        for heard in ("Colcate", "Call Kate", "calling kate", "call cate"):
            assert c.match(heard) is not None, heard
            assert c.match(heard)["name"] == "Cait", heard

    def test_a_near_miss_picks_the_closest_contact(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="Cait", gender=1, ref_id="1")
        c.observe(name="MacCready", is_companion=True, is_pilot=False,
                  voice_model="MacCready", gender=0, ref_id="2")
        assert c.match("call mccreedy")["name"] == "MacCready"
        assert c.match("colcate")["name"] == "Cait"

    def test_conversational_filler_never_dials(self, tmp_path):
        # Saying "Okay" mid-call used to dial the contact below, because
        # "okay" folds to "okai" against the name's "kait" and scores exactly at
        # the threshold. Filler words are said constantly on an open
        # channel and must never re-dial anyone.
        c = _make(tmp_path)
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="Cait", gender=1, ref_id="1")
        for heard in ("Okay", "okay then", "alright", "right", "yeah okay",
                      "sure", "copy that", "roger", "thanks", "hello"):
            assert c.match(heard) is None, heard

    def test_unrelated_speech_still_matches_nobody(self, tmp_path):
        # Fuzzy must not mean trigger-happy: ordinary conversation on an
        # open channel must not silently re-dial someone else.
        c = _make(tmp_path)
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="Cait", gender=1, ref_id="1")
        for heard in ("All good here.", "See you later.", "What's the plan",
                      "the weather is clearing up", "how are things"):
            assert c.match(heard) is None, heard

    def test_no_match_returns_none(self, tmp_path):
        c = _make(tmp_path)
        assert c.match("Preston") is None

    def test_names_for_stt_hints(self, tmp_path):
        c = _make(tmp_path)
        c.observe(name="Piper", is_companion=True, is_pilot=False,
                  voice_model="npcfpiper", gender=1, ref_id="0002F1F")
        c.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                  voice_model="rand_m07", gender=0, ref_id="FF001234")
        assert set(c.names()) == {"Piper", "Pilot Kessler"}
