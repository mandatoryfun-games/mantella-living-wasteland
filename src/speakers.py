"""Who can be a Mantella speaker: people, synths, super mutants and the robots that talk - a list of who CAN.

The game decides it for each actor from the actor's own keywords (MantellaConversation.IsMantellaSpeaker, scripts
v171): a humanoid NPC, a synth, a super mutant or a robot, but not an eyebot or the alien. That covers a mod's
humanoid race, which no list here could. When the game does not say (scripts from before v171), the races known to
talk answer it. Some actors have no voice whatever their race says: they stay out by name.
"""
from __future__ import annotations

# The races of Fallout4.esm and its DLC whose actors talk (editor ids, lower case). From the race records'
# keywords: ActorTypeNPC (humans, ghouls, Gen-2 synths), ActorTypeSynth (Gen-1), ActorTypeSuperMutant,
# ActorTypeRobot - without the eyebot, and without the super mutant keyword's odd one out, the alien.
TALKING_RACES = frozenset({
    "humanrace", "humanracesubgraphdata", "humanchildrace", "ghoulrace", "ghoulchildrace",
    "synthgen1race", "synthgen2race", "synthgen2racevalentine", "dlc03_synthgen2racedima",
    "supermutantrace",
    "handyrace", "dlc01handycreateabotrace", "protectronrace", "assaultronrace", "sentrybotrace",
    "dlc01robobrainrace", "dlc03robobrainrace",
    "dlc03humanraceadditivesubgraphdata",
})

# No voice to give them, whatever race a mod puts them in: the companion dog ("Dog" until the player learns his
# name), and the workshop objects the game reports as actors.
NOT_SPEAKERS_BY_NAME = frozenset({"dog", "dogmeat", "armor rack", "power armor station", "weapon rack", "oar"})


def race_editor_id(race: str) -> str:
    """'[Race <HumanRace (00013746)>]' -> 'humanrace'; a bare name as it is."""
    text = str(race or "")
    if "<" in text:
        text = text.split("<", 1)[1].split(">", 1)[0].split("(", 1)[0]
    return text.strip().lower()


# Another game (Skyrim) has no list of who talks here: there only these are left out, as before.
_OTHER_GAME_NOT_SPEAKERS =frozenset({"turrettripodrace", "turretbubblerace", "turretrace", "turretworkshoprace",
                                  "vertibirdrace", "viciousdograce", "dogmeatrace"})


def can_speak(name: str, race: str, game_says: bool | None = None, fallout: bool = True) -> bool:
    if str(name or "").strip().lower() in NOT_SPEAKERS_BY_NAME:
        return False
    if game_says is not None:
        return bool(game_says)
    if not fallout:
        return race_editor_id(race) not in _OTHER_GAME_NOT_SPEAKERS
    return race_editor_id(race) in TALKING_RACES
