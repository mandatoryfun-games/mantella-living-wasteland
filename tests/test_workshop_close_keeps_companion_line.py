"""Closing the workshop cut the companion's Mantella line short (5 of 5 for a follower, never a settler).

Measured with the gaze plugin's write watch on the line timer: the line was ended by Scene.Stop ->
BGSScene::EndAllSceneDialogue, from the game's own WorkshopScript.OnWorkshopMode - the workshop starts
WorkshopCompanionWhileBuildingScene (Fallout4.esm 1D907A) for the companion when it opens and stops it when it
closes, and stopping a scene ends the dialogue of everyone in it. Scripts v177 stop that scene themselves just
before a line starts - when no line plays - while the companion is in the conversation; the close then has no
scene to stop. The game's scripts are not run here: what they say is read."""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", PSC, re.S)
    assert m, name
    return m.group(0)


def code(text: str) -> str:
    """the lines without their comments"""
    return "\n".join(line.split(";")[0] for line in text.splitlines())


class TestTheWorkshopSceneEndsBetweenLines:

    def test_the_scene_is_ended_before_a_line_is_said(self):
        speak = code(body("NpcSpeak"))
        assert "EndWorkshopCompanionScene()" in speak
        assert speak.index("EndWorkshopCompanionScene()") < speak.index("actorSpeaking.Say(")

    def test_it_is_the_workshops_companion_scene_and_only_while_it_plays(self):
        f = code(body("EndWorkshopCompanionScene"))
        assert re.search(r"GetFormFromFile\(0x1D907A,\s*\"Fallout4\.esm\"\)\s+as\s+Scene", f)
        assert re.search(r"if\s+!\w+\s+\|\|\s+!\w+\.IsPlaying\(\)\s+return", f)

    def test_only_when_the_companion_is_in_this_conversation(self):
        f = code(body("EndWorkshopCompanionScene"))
        assert re.search(r"GetFormFromFile\(0x2058E,\s*\"Fallout4\.esm\"\)\s+as\s+WorkshopParentScript", f)
        assert "CompanionAlias.GetActorRef()" in f
        stop = f.index(".Stop()")
        guard = f.rfind("if ", 0, stop)
        assert "IsActorInConversation(" in f[guard:stop]


class TestTheReplyIsPickedUpSooner:
    """In VR the scripts look for the server's answer on a timer. Every 0.3 s left a ready answer waiting
    0.3-0.5 s (median pick-up 510 ms once the server answered in 12 ms); every 0.1 s. The wait before giving up
    on a silent server is counted in polls and stays as long in seconds."""

    def test_vr_polls_every_tenth_of_a_second_and_gives_up_as_late_as_before(self):
        f = code(PSC)
        m = re.search(r"if\s+HttpPolling(?:\s*\|\|\s*repository\.isFO4VR)?\s+HttpTimeout\s*=\s*\(repository\.HTTPTimeOutHolotapeValue\s*\*\s*([\d.]+)\)\s+as\s+int\s+"
                      r"HttpPeriod\s*=\s*([\d.]+)", f)
        assert m, "the VR polling settings"
        factor, period = float(m.group(1)), float(m.group(2))
        assert period <= 0.1
        assert abs(factor * period - 1.6 * 0.3) < 1e-6      # the same seconds before a silent server is given up
