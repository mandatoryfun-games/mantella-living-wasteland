"""Mantella speaks a line by putting its own voice type on the speaker for the length
of the line. Until scripts v75 it then cleared the override - which also cleared an
override somebody else had set on purpose. Flyable Personal Vertibird silences its pilot
with the game's DefaultNoTalkingVoice when its "Pilot's Voice" setting is None; after the
pilot's first Mantella line he had his recorded combat barks back, in a voice that is not
the one Mantella gives him. v76: whoever was silenced stays silenced."""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", PSC, re.S)
    assert m, name
    return m.group(0)


class TestTheSpeakersVoiceAfterTheLine:

    def test_the_state_is_read_before_mantellas_own_override(self):
        speak = body("NpcSpeak")
        assert speak.index("StaysSilent(actorSpeaking)") < speak.index("SetOverrideVoiceType(MantellaVoice)")

    def test_a_silenced_speaker_gets_the_silent_voice_back(self):
        speak = body("NpcSpeak")
        after = speak[speak.index("actorSpeaking.Say("):]
        assert re.search(r"if keepSilent\s+(?:;[^\n]*\s+)*actorSpeaking\.SetOverrideVoiceType\(_noTalkingVoice\)\s+else\s+"
                         r"actorSpeaking\.SetOverrideVoiceType\(none\)\s+endif", after)
        # and the override is not cleared anywhere else in the function
        assert speak.count("SetOverrideVoiceType(none)") == 1

    def test_everyone_else_is_handled_as_before(self):
        speak = body("NpcSpeak")
        assert "SetOverrideVoiceType(MantellaVoice)" in speak and "SetOverrideVoiceType(none)" in speak


class TestTheVoiceTheServerHears:
    """The server chooses a generic NPC's speaking voice from the voice type the game
    reports ("My Pilot" -> FemaleEvenToned). The silent voice must never be what it gets."""

    def test_the_voice_under_the_silent_one_is_reported(self):
        f = body("ActorStaticFor")
        m = re.search(r"if StaysSilent\(who\)\s+(?:;[^\n]*\s+)*who\.SetOverrideVoiceType\(none\)\s+voice = who\.GetVoiceType\(\)\s+"
                      r"who\.SetOverrideVoiceType\(_noTalkingVoice\)\s+endif\s+st\.voiceName = voice as String", f)
        assert m


class TestWhoStaysSilent:

    def test_the_games_own_silent_voice_is_the_marker(self):
        f = body("StaysSilent")
        assert 'GetFormFromFile(0x00129A8B, "Fallout4.esm") as VoiceType' in f      # DefaultNoTalkingVoice
        assert "who.GetVoiceType() == _noTalkingVoice" in f

    def test_the_vertibird_pilot_counts_whatever_the_mods_setting_says(self):
        # v76 wanted FPV's "Pilot's Voice" set to None. A save with it on
        # Standard (global FE030943 = 1) left the pilot's combat barks in
        # the stock voice.
        f = body("StaysSilent")
        # (v149) by FPV's own pilot script first: the aircraft links were missing at times
        assert "if IsFpvPilot(who)" in f
        assert 'who.CastAs("FPVertibird:FPVPilotScript")' in body("IsFpvPilot")
        code = "\n".join(l for l in f.splitlines() if not l.strip().startswith(";"))
        assert "0x943" not in code and "pilotVoice" not in code
        # and the game's log says so, once per pilot - v76 and v77 shipped
        # with nothing to show whether the test ever matched
        assert '"[Mantella][Voice] "' in f

    def test_the_pilot_is_found_through_the_links_the_mod_really_sets(self):
        # v77 still let combat barks through in the stock voice. The mod's
        # script properties: LinkVehicle = Fallout4.esm 000F8FDF,
        # PVLinkPilot = FPVLinkPilot 0x80E. The 0x9E1 keyword the scripts
        # asked for is used by no script of the mod.
        f = body("BirdPilotedBy")
        assert "Game.GetForm(0x000F8FDF) as Keyword" in f                          # crew -> aircraft
        assert 'GetFormFromFile(0x80E, "FPVertibird.esp") as Keyword' in f          # aircraft -> pilot
        # both ways: companions riding along carry the vehicle link too
        assert "bird && bird.GetLinkedRef(linkPilot) == who" in f
        code = "\n".join(l for l in PSC.splitlines() if not l.strip().startswith(";"))
        assert "0x9E1" not in code
