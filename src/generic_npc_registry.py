from __future__ import annotations
import json
import logging
import os
import hashlib
import shutil
import threading
import time
from dataclasses import dataclass, asdict
from datetime import datetime

from src.settler_voices import is_ghoul_race

logger = logging.getLogger(__name__)
REPLACE_TRIES = 5
REPLACE_WAIT_SECONDS = 0.05


@dataclass
class GenericNPCIdentity:
    ref_id: str
    assigned_name: str
    bio: str
    voice_model: str
    gender: int
    race: str
    original_game_name: str
    created_at: str
    voice_accent: str = ""
    # Defaulted so registries written before this field can still be loaded.
    favourite_song: str = ""
    # Roster: where this settler was last seen, doing what. Written by
    # record_sighting whenever a conversation carries a settlement context.
    last_seen_settlement: str = ""
    last_seen_job: str = ""
    last_seen_game_days: float = 0.0
    # The reference as the game's console knows it, load index included (ref_id drops
    # that index). Shown on the roster details page for console commands such as
    # cgf "BodyGen.RegenerateMorphs" <id> 1. Empty until their next conversation.
    console_ref_id: str = ""
    # The playthrough (world id) of that last sighting: an attack call is offered only by a settler of
    # the world being played. Empty for an entry from before this was recorded.
    last_seen_world: str = ""


# Names the game gives to generic NPCs — if an NPC's name matches one of these,
# they get assigned a unique persistent identity.
GENERIC_NPC_NAMES: set[str] = {
    "Settler", "Resident", "Scavenger", "Provisioner",
    "Caravan Guard", "Caravan Carrier", "Trader", "Merchant", "Farmer",
    "Guard", "Minuteman", "Militia", "Refugee",
    "Wastelander", "Drifter", "Traveler",
}

# The caravans' pack brahmin, by the game's names for them. A mod can make them people in power armour who keep
# the animal's name: such a one keeps it as a nickname and gets a profile like any generic NPC.
CARRIER_NICKNAMES: set[str] = {"Idiot", "Spot", "Ol' Girl", "Bandit"}
CARRIER_NOTE = ("The caravan calls you {name} - the name of the pack brahmin whose load you carry now, in power "
                "armour. It began as the caravan's joke, and you answer to it.")


def is_carrier_nickname(name: str) -> bool:
    return (name or "").strip() in CARRIER_NICKNAMES


FEMALE_NAME_POOL: list[str] = [
    "Ada Morgan", "Bess Harlow", "Birdie Sloan", "Bonnie Watts", "Cassie Hale",
    "Clara Finch", "Colleen Pryce", "Daisy Kobb", "Della Voss", "Dixie Marsh",
    "Dot Ramsey", "Edna Creel", "Ellie Vance", "Faye Hollis", "Flora Keene",
    "Gail Munro", "Greta Dorn", "Hazel Briggs", "Ida Croft", "Irene Locke",
    "Jane Dalton", "Josie Trent", "June Wilder", "Kay Ashford", "Lana Phelps",
    "Lena Shore", "Lily Greer", "Loretta Bane", "Louise Hatch", "Lucille Kerr",
    "Mae Hartley", "Maggie Roe", "Maisie Platt", "Martha Vega", "Millie Cross",
    "Mona Steele", "Nora Fisk", "Opal Quinn", "Patience York", "Pearl Gideon",
    "Penny Blake", "Rita Thorne", "Rosie Nye", "Ruby Payne", "Ruth Cavanaugh",
    "Sally Drake", "Sadie Holt", "Stella Crane", "Trudy Lane", "Vera Shelton",
    "Violet Boone", "Wanda Cobb", "Willa Grant", "Winnie Fox", "Zelda Peck",
    "Agnes Whit", "Alma Rudd", "Bea Stark", "Blanche Parr", "Callie Ridge",
    "Cora Jett", "Darlene Moss", "Dottie Nash", "Effie Rowe", "Estelle Barr",
    "Etta Hays", "Fern Oakes", "Gladys Poole", "Harriet Dunn", "Helen Frost",
    "Hilda Brock", "Imogene Slade", "Irma Wolfe", "Jewel Ames", "Kitty Black",
    "Laverne Yates", "Leona Barton", "Lorraine Pugh", "Luella Mead", "Mabel Conn",
    "Marcella Dowd", "Nadine Gibbs", "Nell Rand", "Noreen Flagg", "Olga Stiles",
    "Patsy Blevins", "Peggy Hull", "Prudence Farr", "Reba Cooke", "Regina Sykes",
    "Rhoda Fleet", "Roberta Culp", "Rosalyn Huff", "Rowena Bragg", "Selma Todd",
    "Shirley Kline", "Sybil Hess", "Thelma North", "Tilda Grove", "Verna Polk",
    "Abigail Wren", "Adele Spry", "Althea Hoke", "Annette Judd", "April Cain",
    "Arlene Duvall", "Audrey Gable", "Barbara Fenn", "Beatrix Shaw", "Bernice Lowell",
    "Bessie Cragg", "Betty Roark", "Beverly Smoot", "Billie Nye", "Brenda Shale",
    "Camille Rusk", "Candace Holm", "Carlene Riggs", "Carmen Flint", "Carol Trask",
    "Cathleen Bray", "Cecilia Blunt", "Charlotte Vane", "Claudia Stern", "Constance Hewitt",
    "Corinne Beal", "Darla Graves", "Dawn Kimball", "Deirdre Lockett", "Delilah Thorn",
    "Dolores Quick", "Dorothy Regan", "Earline Spence", "Edith Wynn", "Eleanor Hamm",
    "Eloise Kraft", "Enid Roth", "Ernestine Clay", "Eunice Whitt", "Evelyn Stokes",
    "Fay Trotter", "Felicia Bright", "Francine Tubbs", "Geneva Rush", "Georgia Lund",
    "Gertrude Pace", "Grace Colvin", "Hannah Boles", "Henrietta Crisp", "Hope Rainey",
    "Inez Blackwell", "Ingrid Goff", "Irene Talbot", "Isabel Mace", "Ivy Penn",
    "Jackie Ledford", "Janice Welch", "Jean Pruitt", "Jeanette Darby", "Jolene Sparks",
    "Josephine Sapp", "Joyce Gatlin", "Judith Coyle", "Karen Tripp", "Kathleen Haas",
    "Leila Vick", "Lenora Couch", "Lillian Crosby", "Lorene Saxon", "Lottie Brand",
    "Lucinda Monk", "Lydia Meeks", "Marge Tuggle", "Margot Crowe", "Marion Peak",
    "Marlene Duff", "Maxine Flagler", "Miriam Ledge", "Molly Sutton", "Muriel Teague",
    "Myrtle Hendrix", "Naomi Cates", "Nelda Wheatley", "Norma Pettit", "Olive Coe",
    "Pansy Rigby", "Pauline Bolt", "Ramona Eddy", "Susannah Nall", "Tamara Shook",
]

MALE_NAME_POOL: list[str] = [
    "Abel Marsh", "Amos Whitley", "Barney Croft", "Beau Pryce", "Buck Thorne",
    "Cal Denton", "Cecil Platt", "Chester Doyle", "Clyde Faber", "Dale Hooper",
    "Deacon Nye", "Earl Briggs", "Edgar Keene", "Eli Greer", "Emmett Rowe",
    "Felix Drake", "Floyd Cavanaugh", "Frank Ashby", "Gus Ramsey", "Hank Wilder",
    "Harold Locke", "Harvey Trent", "Homer Finch", "Ira Shelton", "Jasper Hollis",
    "Jed Munro", "Julius Payne", "Karl Hatch", "Lenny Fisk", "Leon Shore",
    "Lester Kerr", "Luther Voss", "Mack Dalton", "Merle Steele", "Milton Bane",
    "Ned Gideon", "Noel Phelps", "Norris Hale", "Oliver Watts", "Orville Quinn",
    "Otis Boone", "Pat Sloan", "Percy Vance", "Pete Harlow", "Phil Crane",
    "Preston Cobb", "Quentin Blake", "Ralph Dorn", "Ray York", "Rex Farley",
    "Roscoe Kobb", "Roy Vega", "Rufus Lane", "Rusty Fox", "Sam Holt",
    "Seth Cross", "Silas Grant", "Slim Peck", "Sterling Flagg", "Stuart Ridge",
    "Teddy Stark", "Tobias Jett", "Vernon Rudd", "Virgil Dunn", "Wade Oakes",
    "Wallace Barr", "Walt Poole", "Ward Frost", "Warren Mead", "Wayne Brock",
    "Webb Slade", "Wesley Ames", "Wilbur Wolfe", "Willis Nash", "Woodrow Hays",
    "Angus Roehl", "Archie Culp", "Bart Gibbs", "Bennett Yates", "Bertram Stiles",
    "Boyd Hull", "Bruno Conn", "Carlton Dowd", "Claude Barton", "Conrad Moss",
    "Daryl Pugh", "Dennis Bragg", "Dwight Cooke", "Earnest Todd", "Elmer Flagg",
    "Everett Sykes", "Fletcher Kline", "Galen Hess", "Gene North", "Gilbert Polk",
    "Glenn Grove", "Gordon Farr", "Grant Huff", "Grover Fleet", "Horace Blevins",
    "Abner Crouch", "Alton Spry", "Arden Judd", "Arnold Cain", "Austin Fenn",
    "Baxter Gable", "Bernard Lowell", "Blaine Cragg", "Boris Roark", "Bradford Smoot",
    "Brant Shale", "Brock Rusk", "Bruce Riggs", "Byron Flint", "Calvin Trask",
    "Carey Bray", "Cassius Blunt", "Charles Vane", "Clement Hewitt", "Clifford Beal",
    "Clinton Graves", "Colby Kimball", "Cornelius Lock", "Curtis Quick", "Dallas Regan",
    "Damon Spence", "Darren Wynn", "Davis Hamm", "Dean Kraft", "Delbert Roth",
    "Dominic Clay", "Donovan Whitt", "Doyle Stokes", "Duncan Bright", "Duane Tubbs",
    "Edmund Rush", "Eldon Lund", "Ellis Pace", "Elroy Colvin", "Ernest Boles",
    "Ervin Crisp", "Eugene Rainey", "Farley Goff", "Fergus Talbot", "Forrest Mace",
    "Garland Penn", "Garrett Welch", "Gerald Pruitt", "Gideon Darby", "Graham Sparks",
    "Hal Sapp", "Hamilton Gatlin", "Harlan Coyle", "Harrison Tripp", "Heath Haas",
    "Herschel Vick", "Howard Couch", "Hudson Crosby", "Hugh Saxon", "Irving Brand",
    "Isaac Monk", "Ivan Meeks", "Jarvis Crowe", "Jefferson Peak", "Jerome Duff",
    "Jonas Sutton", "Kendrick Teague", "Landon Hendrix", "Leland Cates", "Lewis Wheatley",
    "Lloyd Pettit", "Lyle Coe", "Malcolm Flagler", "Marshall Ledge", "Marvin Tuggle",
    "Maxwell Rainey", "Morgan Pratt", "Murray Trimble", "Myron Phipps", "Nathan Whitacre",
    "Niles Akin", "Norman Crabtree", "Otho Siler", "Owen Padgett", "Palmer Rigby",
    "Randolph Bolt", "Roland Eddy", "Ruben Nall", "Sanford Shook", "Sheldon Pratt",
]

# Faction naming conventions. A Gunner introducing herself with a settler's name tells
# the LLM nothing about who she is; the factions in Fallout 4 each name their
# people differently, and the name is the first thing an NPC says about itself.
# Vertibird pilots. Their faction is randomised in the mod's MCM (BoS,
# Minutemen, Railroad, Enclave, neutral) and the game name - "My Pilot" - carries
# no hint of which, so the convention has to read correctly for any of them.
# Role-prefixed like the ranks below, because "My Pilot" is a role and the point
# is to turn it into a person doing that job.
PILOT_PREFIX: str = "Pilot"

GUNNER_RANKS: list[str] = [
    "Private", "Corporal", "Sergeant", "Staff Sergeant", "Lieutenant",
    "Captain", "Major", "Colonel",
]

# The Brotherhood is addressed by rank and surname, always.
BROTHERHOOD_RANKS: list[str] = [
    "Initiate", "Aspirant", "Squire", "Knight", "Knight-Sergeant",
    "Scribe", "Senior Scribe", "Proctor", "Paladin", "Sentinel", "Star Paladin",
]

# Raiders go by a nickname and a first name - what someone is known for, not
# what they were christened.
RAIDER_NICKNAMES: list[str] = [
    "Crusher", "Bonesaw", "Slag", "Rust", "Grinder", "Ripper", "Scab",
    "Snapper", "Wrench", "Gutter", "Cinder", "Hatchet", "Mange", "Splinter",
    "Grit", "Knuckles", "Torch", "Vermin", "Rattle", "Chains", "Blister",
    "Nails", "Scrap", "Fang", "Smoke", "Grease", "Jagged", "Nine-Toes",
]

def _named_character_names() -> tuple[set[str], set[str]]:
    """The first names, and every word of the names, of the named characters in Mantella's character list
    (lower case). A settler called "Deacon Nye" beside the real Deacon made "Deacon" mean either of them."""
    import csv
    from pathlib import Path
    here = Path(__file__).resolve().parents[1]
    for path in (Path("data/Fallout4/fallout4_characters.csv"), here / "data" / "Fallout4" / "fallout4_characters.csv"):
        try:
            with path.open(encoding="utf-8", newline="") as f:
                names = [(row.get("name") or "").strip() for row in csv.DictReader(f)]
        except OSError:
            continue
        names = [n for n in names if n]
        return {n.split()[0].lower() for n in names}, {w.lower() for n in names for w in n.split()}
    logger.warning("The character list was not found: settlers' names are not kept clear of named characters'")
    return set(), set()


_NAMED_FIRST_NAMES, _NAMED_NAME_WORDS = _named_character_names()

# First names, like surnames, are sliced off the existing pools so the lists
# cannot drift apart. None a named character has: a new settler is never "Deacon", "Preston" or "Nora".
FEMALE_FIRST_NAMES: list[str] = sorted({n.split()[0] for n in FEMALE_NAME_POOL
                                        if n.split()[0].lower() not in _NAMED_FIRST_NAMES})
MALE_FIRST_NAMES: list[str] = sorted({n.split()[0] for n in MALE_NAME_POOL
                                      if n.split()[0].lower() not in _NAMED_FIRST_NAMES})

# Surnames are taken from the existing full-name pools rather than kept as a
# separate list, so the two never drift apart. None that is a word of a named character's name.
SURNAME_POOL: list[str] = sorted({
    n.split()[-1] for n in FEMALE_NAME_POOL + MALE_NAME_POOL
    if " " in n and n.split()[-1].lower() not in _NAMED_NAME_WORDS
})


PERSONALITY_TRAITS: list[str] = [
    "cautious", "hot-headed", "quiet and observant", "friendly but guarded",
    "world-weary", "optimistic despite everything", "deeply suspicious of strangers",
    "fiercely loyal", "pragmatic to a fault", "haunted by past losses",
    "surprisingly cheerful", "gruff but kind-hearted", "nervous and jumpy",
    "stoic and dependable", "cynical but fair", "always looking for an angle",
    "determined and stubborn", "gentle-natured", "wary but curious",
    "hardened by the wasteland",
]

OCCUPATIONS: list[str] = [
    "tending crops", "patrolling the perimeter", "fixing broken equipment",
    "scavenging for supplies", "trading with passing caravans",
    "cooking meals for the settlement", "maintaining the water purifier",
    "building defenses", "caring for the brahmin", "keeping watch at night",
    "repairing weapons and armor", "teaching younger settlers",
    "brewing moonshine on the side", "collecting salvage from nearby ruins",
    "tinkering with old pre-war tech", "hunting radstag and mirelurk",
    "running messages between settlements", "tanning leather and hides",
    "growing mutfruit and tatos", "standing guard at the gate",
    # Appended later. Twenty entries over hundreds of settlers had them all talking
    # about the same handful of jobs. Append only - see the note above.
    "digging out a new well", "sorting scrap into something usable",
    "patching roofs before the next storm", "boiling water for the clinic",
    "counting stores and arguing about rations", "shoring up a wall that keeps sagging",
    "rewiring lights that flicker", "mending everyone's clothes by lamplight",
    "cleaning rust off anything that will hold still",
    "walking the fence line looking for gaps", "butchering and salting meat",
    "keeping the generator running", "hauling water from the pump",
    "sitting with the sick", "sharpening tools nobody else bothers with",
    "burying what the last attack left", "listening to the radio for news",
    "mixing chems for the medkit", "breaking rocks for the new foundation",
    "keeping the bugs off the crops",
]

# Each fragment follows the character's name, so it starts with a third person
# singular verb. Keep them free of pronouns: the bio says She or He, and a
# fragment saying "their" or "themselves" contradicts it in the same paragraph.
# Order is load-bearing — _hash_pick indexes into this list, so an entry may be
# reworded in place but must never be reordered, inserted or removed without
# accepting that every existing NPC's backstory changes.
BACKSTORY_FRAGMENTS: list[str] = [
    "came from a vault that opened years ago",
    "lost a whole family to raiders and started over",
    "used to run with a trading caravan before settling down",
    "survived alone in the ruins for years before finding this place",
    "was rescued by Minutemen and decided to stay",
    "doesn't talk much about the past",
    "grew up in the wasteland and never knew anything else",
    "fled from a settlement that was overrun by super mutants",
    "used to be a farmer before the crops failed",
    "wandered the Commonwealth for months before finding safety here",
    "had a run-in with the Institute and won't discuss it",
    "came from out west looking for a fresh start",
    "was once part of a larger group that scattered after an attack",
    "traded a long road across the Commonwealth to get here",
    "learned the trade from an old wastelander who's gone now",
    "barely survived a radstorm and was nursed back to health here",
    "left Diamond City, priced out and unable to stay",
    "has been here longer than most and remembers when it was just empty ground",
    "arrived half-starved and never left",
    "keeps quiet mostly but always helps when asked",
]

# Children. The game marks them by race (HumanChild) and hands them the same
# "Settler" name as everyone else, and the registry gave them an adult's
# full name, an adult's voice and an adult's bio ("... is a humanchild
# wastelander... spends most days tanning leather and hides... survived alone
# in the ruins for years"), spoken in an old woman's voice. A child gets a first name, a
# child's voice when the TTS has one, and a bio that says how old they are.
# Same append-only rule as the lists above.
CHILD_OCCUPATIONS: list[str] = [
    "helping with the crops and getting underfoot", "chasing the brahmin around",
    "collecting bottle caps and anything shiny", "playing in the dirt with a stick",
    "feeding the chickens", "running errands nobody asked for",
    "climbing on things that should not be climbed", "drawing on any flat surface",
    "following the guards around asking questions", "listening to the radio for songs",
    "hunting for radroach shells", "carrying water in a bucket too big",
]

CHILD_BACKSTORIES: list[str] = [
    "was born here and has never been anywhere else",
    "came with the family from another settlement",
    "lost both parents and was taken in by the settlers",
    "arrived with a caravan and stayed when it left",
    "remembers very little from before this place",
    "has an older sibling somewhere out in the Commonwealth",
    "was found alone on the road and brought here",
    "asks every traveller what the rest of the world is like",
]

CHILD_AGES: list[int] = [7, 8, 9, 10, 11, 12]


def is_child_race(race: str | None) -> bool:
    """Whether the game's race string is one of the child races (HumanChild,
    HumanChildRace, GhoulChild...)."""
    return "child" in (race or "").lower()


# ~20% of generic NPCs get a foreign accent; the rest speak with a default English accent.
# 80 empty slots + 20 accent slots = 100 total → each accent is ~2%, total accented ~20%.
# A settler occupation on a Gunner reads as a contradiction, so each faction
# gets its own. Anything without a faction falls back to OCCUPATIONS above.
FACTION_OCCUPATIONS: dict[str, list[str]] = {
    "pilot": [
        "keeping the bird fuelled and airworthy",
        "checking the rotors before every flight",
        "running the pre-flight checks twice over",
        "patching bullet holes in the fuselage",
        "studying the approach into settlements nobody has mapped",
        "listening to the engine for sounds that should not be there",
    ],
    "gunner": [
        "drilling with the squad",
        "cleaning and zeroing weapons",
        "running perimeter patrols for whoever is paying",
        "escorting caravans at contract rates",
        "holding a checkpoint and counting the takings",
        "reading the ground for an ambush",
    ],
    "raider": [
        "shaking down anyone who wanders too close",
        "picking over what the last crew left behind",
        "sharpening whatever comes to hand",
        "watching the road for easy targets",
        "arguing over the split",
        "keeping the chems flowing",
    ],
    "brotherhood": [
        "logging recovered technology",
        "maintaining power armour to standard",
        "standing watch on the perimeter",
        "cataloguing pre-war salvage",
        "drilling recruits until they stop flinching",
        "running diagnostics nobody else understands",
    ],
    "synth": [
        "carrying out assigned tasks without comment",
        "monitoring the perimeter on a fixed rotation",
        "performing maintenance on Institute equipment",
        "following orders precisely as given",
        "observing and reporting",
    ],
}

FACTION_BACKSTORIES: dict[str, list[str]] = {
    "pilot": [
        "learned to fly on a machine that should have been scrapped",
        "has put more hours in the air than most people have on the road",
        "has set down in worse places than this and walked away",
        "does not talk about the flight that ended badly",
        "took the job for the fuel ration and stayed for the view",
    ],
    "gunner": [
        "signed on for the pay and stopped asking what the job was",
        "has buried more of the squad than joined it",
        "was promoted because the last one did not come back",
        "keeps a tally nobody else is allowed to see",
        "left a settlement behind and does not say which",
    ],
    "raider": [
        "took the name after the last owner stopped needing it",
        "has been thrown out of two crews already",
        "does not remember a time before this and does not care to",
        "keeps a trophy from every fight that went their way",
        "would sell out the crew for the right offer",
    ],
    "brotherhood": [
        "came east with the airship and never looked back",
        "believes the technology is safer in Brotherhood hands",
        "was recruited out of a settlement that no longer exists",
        "has read the Codex often enough to quote it",
        "does not question the chain of command out loud",
    ],
    "synth": [
        "does not discuss where they were manufactured",
        "has served the Institute since activation",
        "gives the same answer to the same question every time",
        "shows no interest in questions about the surface",
        "was assigned this duty and has performed no other",
    ],
}

ACCENT_POOL: list[str] = (
    [""] * 80 +  # 80% — no accent (default English)
    ["it", "zh", "ru", "fr", "de", "es", "ja", "pt", "ko", "pl"] * 2  # 20% — two slots each
)


# Bio hints so the LLM reflects the character's foreign origin in dialogue.
# {pronoun} is She/He and {possessive} her/his, so the note agrees with the rest
# of the bio. Both are always third person singular, so the verbs never change.
_ACCENT_BIO_NOTES: dict[str, str] = {
    "it": "{pronoun} originally came from an Italian pre-war community and still carries the accent.",
    "zh": "{pronoun} descended from a Chinese pre-war family and occasionally slips into Mandarin phrases.",
    "ru": "{pronoun} comes from a Russian pre-war community and still carries the accent.",
    "fr": "{pronoun} has French roots and {possessive} accent is noticeable.",
    "de": "{pronoun} comes from a German pre-war family and still speaks with the accent.",
    "es": "{pronoun} grew up in a Spanish-speaking community and the accent never left.",
    "ja": "{pronoun} descended from a Japanese pre-war family and sometimes uses Japanese words.",
    "pt": "{pronoun} comes from a Portuguese-speaking settlement further south.",
    "ko": "{pronoun} has Korean heritage from a pre-war family enclave.",
    "pl": "{pronoun} comes from a Polish pre-war community and carries the accent.",
}


def _hash_pick(ref_id: str, salt: str, pool: list) -> int:
    """Deterministic index selection via SHA-256."""
    digest = hashlib.sha256((ref_id + salt).encode()).hexdigest()
    return int(digest, 16) % len(pool)


def identity_from_dict(data: dict) -> GenericNPCIdentity:
    """Build an identity from a stored dict, DROPPING unknown fields.

    The strict `GenericNPCIdentity(**data)` was a landmine: a registry
    written by a NEWER branch (any extra field - exactly how last_seen_*
    were added) raised TypeError, was treated as corruption, and silently
    re-rolled every settler's name, voice and bio. Forward compatibility
    means ignoring what we do not understand, never destroying it.
    """
    from dataclasses import fields
    known = {f.name for f in fields(GenericNPCIdentity)}
    return GenericNPCIdentity(**{k: v for k, v in data.items() if k in known})


VOICE_OVERRIDES_FILENAME = "generic_npc_voice_overrides.json"


def voice_overrides_path(registry_path: str) -> str:
    """The roster page's voice edits live next to the registry file."""
    return os.path.join(os.path.dirname(registry_path), VOICE_OVERRIDES_FILENAME)


def read_voice_overrides(registry_path: str) -> dict[str, str]:
    """{ref_id: voice} still waiting for the game process. {} if none/corrupt."""
    path = voice_overrides_path(registry_path)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    except (OSError, ValueError) as e:
        logger.warning(f"voice overrides unreadable ({path}): {e}")
        return {}


def _write_voice_overrides(registry_path: str, overrides: dict[str, str]) -> None:
    path = voice_overrides_path(registry_path)
    if not overrides:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(overrides, f, indent=2)
    os.replace(tmp, path)


def write_voice_override(registry_path: str, ref_id: str, voice: str) -> None:
    """Queue a voice change for one settler (called by the UI process)."""
    overrides = read_voice_overrides(registry_path)
    overrides[ref_id] = voice
    _write_voice_overrides(registry_path, overrides)


class GenericNPCRegistry:
    def __init__(self, registry_path: str):
        self._path = registry_path
        self._entries: dict[str, GenericNPCIdentity] = {}
        self._lock = threading.Lock()
        # The playthrough being played: "" is the first one ("default"), whose entries are stored
        # under the bare ref id as they always were. Any other world's entries are stored as
        # "<ref id>@<world>", so a new game never meets the people of another save - the game's own
        # placed settlers have the same ref id in every playthrough, and a mod's ref id changes
        # owner when the load order changes.
        self._world = ""
        self._load()

    def set_world(self, world_id: str | None) -> None:
        w = (world_id or "").strip().lower()
        self._world = "" if w in ("", "default") else w

    def key(self, ref_id: str) -> str:
        """Where this ref id's entry is kept in the world being played (also the key of its texts)."""
        return f"{ref_id}@{self._world}" if self._world else ref_id

    def in_world(self, key: str) -> bool:
        """Whether a registry key (or anything keyed like one) belongs to the world being played."""
        return self._in_world(key)

    def _in_world(self, key: str) -> bool:
        return key.endswith("@" + self._world) if self._world else "@" not in key

    def _world_items(self):
        return [(k, e) for k, e in self._entries.items() if self._in_world(k)]

    def _load(self):
        if os.path.exists(self._path):
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                bad = []
                for ref_id, data in raw.items():
                    # one entry at a time: a single bad one used to discard every settler's name and voice
                    try:
                        self._entries[ref_id] = identity_from_dict(data)
                    except (KeyError, TypeError, ValueError, AttributeError) as e:
                        bad.append(f"{ref_id} ({e})")
                if bad:
                    backup = f"{self._path}.bad-entries.{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                    shutil.copy2(self._path, backup)
                    logger.error(f"Registry {self._path}: {len(bad)} unreadable entr{'y' if len(bad) == 1 else 'ies'} "
                                 f"left out ({'; '.join(bad[:5])}); the file as it was is kept as {backup}")
            except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as e:
                # Backed up under a unique name: a fixed ".corrupt" kept only
                # the LAST corruption, destroying earlier evidence.
                logger.error(f"Corrupted registry file {self._path}: {e}. Backing up and starting fresh.")
                backup = f"{self._path}.corrupt.{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                shutil.copy2(self._path, backup)
                self._entries = {}

    def lookup(self, ref_id: str) -> GenericNPCIdentity | None:
        return self._entries.get(self.key(ref_id))

    def lookup_key(self, key: str) -> GenericNPCIdentity | None:
        return self._entries.get(key)

    def repair_voice(self, ref_id: str, voice_pool: dict[str, list[str]]) -> str:
        """Give a voiceless entry the voice it should have had.

        A settler registered while the TTS speaker list was unavailable got
        voice_model "" and kept it for good - registration happens once - so
        every conversation hit the TTS's random per-call fallback: a
        different, often bad, voice each time, and a blank Voice column on
        the roster. Same deterministic hash as
        registration, so a late repair yields exactly the voice registration
        would have given. An existing voice is never touched. Returns the
        entry's voice afterwards, "" if nothing could be done.
        """
        key = self.key(ref_id)
        entry = self._entries.get(key)
        if not entry:
            return ""
        if entry.voice_model:
            return entry.voice_model
        voice = self._assign_voice(key, entry.gender, voice_pool, entry.race)
        if not voice:
            return ""
        with self._lock:
            entry.voice_model = voice
            try:
                self._save_locked()
            except OSError as e:
                logger.warning(f"registry voice repair not saved (will retry on next lookup): {e}")
        return voice

    def apply_voice_overrides(self) -> int:
        """Apply voice edits made on the /roster page, then clear them.

        The page runs in the UI process and cannot edit this registry - the
        game process holds it in memory and rewrites the file on every
        change, so a direct edit would be undone by the next sighting. The
        page therefore writes generic_npc_voice_overrides.json next to the
        registry, and the game process calls this before each lookup.
        Unlike repair_voice this REPLACES a voice: it is an explicit edit.
        Overrides for refs not registered yet are kept for later. Returns
        the number applied.
        """
        pending = read_voice_overrides(self._path)
        if not pending:
            return 0
        applied = 0
        with self._lock:
            for ref_id, voice in list(pending.items()):
                entry = self._entries.get(ref_id)
                if not entry or not voice:
                    continue
                entry.voice_model = voice
                del pending[ref_id]
                applied += 1
                logger.info(f"registry: voice of {entry.assigned_name} ({ref_id}) set to {voice} from the roster")
            if applied:
                try:
                    self._save_locked()
                except OSError as e:
                    logger.warning(f"registry voice override not saved (will retry on next lookup): {e}")
                    return 0          # keep the override file so the next lookup retries
        _write_voice_overrides(self._path, pending)
        return applied

    def swap_persona(self, ref_id: str, voice_model: str, assigned_name: str, bio: str) -> dict | None:
        """Give a registered settler another voice, name and bio (a bar singer's
        pack) and return what they had, so it can be given back. None if the
        ref is not registered."""
        with self._lock:
            entry = self._entries.get(self.key(ref_id))
            if not entry:
                return None
            before = {"voice_model": entry.voice_model, "assigned_name": entry.assigned_name, "bio": entry.bio}
            entry.voice_model, entry.assigned_name, entry.bio = voice_model, assigned_name, bio
            self._save_locked()
            return before

    def all_entries(self) -> list[GenericNPCIdentity]:
        """The settlers of the world being played."""
        with self._lock:
            return [e for _, e in self._world_items()]

    def record_console_ref(self, ref_id: str, console_ref_id: str) -> None:
        """Keep the full in-game reference for the details page; saved only when it changes."""
        entry = self._entries.get(self.key(ref_id))
        if not entry or not console_ref_id or console_ref_id == entry.console_ref_id:
            return
        with self._lock:
            entry.console_ref_id = console_ref_id
            try:
                self._save_locked()
            except OSError as e:
                logger.warning(f"registry console ref not saved (will retry next conversation): {e}")
                entry.console_ref_id = ""

    def record_sighting(self, ref_id: str, settlement: str, job: str,
                        game_days: float, world_id: str = "") -> None:
        """Note where a registered settler was just seen and their job.

        Persisted only when something meaningful changed - a move, a new
        job, or a day passing - so per-batch calls do not write the file
        several times per conversation exchange.
        """
        entry = self._entries.get(self.key(ref_id))
        if not entry or not settlement:
            return
        with self._lock:
            changed = (settlement != entry.last_seen_settlement
                       or (world_id and world_id != entry.last_seen_world)
                       or (job and job != entry.last_seen_job)
                       or game_days - entry.last_seen_game_days >= 1.0)
            if not changed:
                # Deliberately no in-memory update either: mutating without
                # saving made the >=1.0-day threshold compare against a value
                # that was never on disk, so sub-day drift was never written
                # and a crash lost it all.
                return
            entry.last_seen_settlement = settlement
            if world_id:
                entry.last_seen_world = world_id
            if job:
                entry.last_seen_job = job
            entry.last_seen_game_days = float(game_days)
            try:
                self._save_locked()
            except OSError as e:
                # On Windows os.replace can collide with a concurrent /roster
                # page read of the same file. The sighting stays in memory and
                # the next changed sighting retries - never fail the game
                # request that carried it.
                logger.warning(f"registry sighting not saved (will retry on next change): {e}")

    def register(self, ref_id: str, gender: int, race: str, original_name: str,
                 voice_pool: dict[str, list[str]], keep_name: bool = False) -> GenericNPCIdentity:
        """keep_name: the game's name stays (a carrier's nickname); only the profile is made up."""
        # drawn from the key, not the bare ref id: the same placed settler in a new game is a new person
        key = self.key(ref_id)
        voice = self._assign_voice(key, gender, voice_pool, race)
        accent = ACCENT_POOL[_hash_pick(key, "accent", ACCENT_POOL)]
        favourite = _pick_favourite_song(key)

        identity = GenericNPCIdentity(
            ref_id=ref_id,
            assigned_name="",
            bio="",
            voice_model=voice,
            gender=gender,
            race=race,
            original_game_name=original_name,
            created_at=datetime.now().isoformat(timespec="seconds"),
            voice_accent=accent,
            favourite_song=favourite,
        )
        with self._lock:
            # Name chosen inside the same critical section as the insert.
            # Chosen outside it, two threads registering at once could both
            # read the same taken-set and settle on the same name - the exact
            # duplicate problem _unique_name exists to prevent.
            identity.assigned_name = original_name if keep_name else self._unique_name_locked(
                key, gender, original_name, race)
            identity.bio = self._generate_bio(
                key, identity.assigned_name, gender, race, accent,
                faction_of(original_name), favourite)
            if keep_name:
                identity.bio = (identity.bio + " " + CARRIER_NOTE.format(name=original_name)).strip()
            self._entries[key] = identity
            self._save_locked()
        return identity

    def save(self):
        with self._lock:
            self._save_locked()

    def _save_locked(self):
        """Write entries to disk. Caller must hold self._lock."""
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: asdict(v) for k, v in self._entries.items()}, f, indent=2)
        # On Windows the replace fails while anyone has the file open for reading - the /roster page, the radio
        # news reading the bar singers' names - for the moment that read lasts: a few short tries first
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, self._path)
                return
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(REPLACE_WAIT_SECONDS)

    def _unique_name_locked(self, ref_id: str, gender: int, original_name: str,
                            race: str = "") -> str:
        """A name nobody else in this registry already holds. Caller holds _lock.

        Rare collisions still happened once names were combinatorial, and the
        registries still ended up with shared names - one name on six different
        settlers. Existing holders are never disturbed; only the new arrival is
        re-drawn, so a settler you already know keeps the name you know them by.
        """
        taken = {e.assigned_name for k, e in self._world_items() if k != ref_id}
        name = self._assign_name(ref_id, gender, original_name, race=race)
        attempt = 0
        while name in taken and attempt < 200:
            attempt += 1
            name = self._assign_name(ref_id, gender, original_name, salt=f"#{attempt}", race=race)
        return name

    def _assign_name(self, ref_id: str, gender: int, original_name: str = "",
                     salt: str = "", race: str = "") -> str:
        if is_child_race(race):
            # A kid goes by a first name.
            firsts = FEMALE_FIRST_NAMES if gender == 1 else MALE_FIRST_NAMES
            return firsts[_hash_pick(ref_id, "given" + salt, firsts)]
        faction = self._faction_of(original_name)
        if faction == "pilot":
            surname = SURNAME_POOL[_hash_pick(ref_id, "surname" + salt, SURNAME_POOL)]
            return f"{PILOT_PREFIX} {surname}"

        if faction == "synth":
            # Institute synths are designated, not named - a letter and a serial.
            # Derived from ref_id like everything else here, so the same synth
            # keeps the same designation across sessions.
            letter = chr(ord("A") + _hash_pick(ref_id, "synthletter" + salt, [0] * 26))
            series = _hash_pick(ref_id, "synthseries" + salt, [0] * 9) + 1
            serial = _hash_pick(ref_id, "synthserial" + salt, [0] * 90) + 10
            return f"{letter}{series}-{serial}"

        if faction == "brotherhood":
            rank = (_stated_rank(original_name, BROTHERHOOD_RANKS)
                    or BROTHERHOOD_RANKS[_hash_pick(ref_id, "bosrank" + salt, BROTHERHOOD_RANKS)])
            surname = SURNAME_POOL[_hash_pick(ref_id, "surname" + salt, SURNAME_POOL)]
            return f"{rank} {surname}"

        if faction == "raider":
            nick = RAIDER_NICKNAMES[_hash_pick(ref_id, "nick" + salt, RAIDER_NICKNAMES)]
            firsts = FEMALE_FIRST_NAMES if gender == 1 else MALE_FIRST_NAMES
            given = firsts[_hash_pick(ref_id, "given" + salt, firsts)]
            return f"{nick} {given}"

        if faction == "gunner":
            rank = (_stated_rank(original_name, GUNNER_RANKS)
                    or GUNNER_RANKS[_hash_pick(ref_id, "rank" + salt, GUNNER_RANKS)])
            surname = SURNAME_POOL[_hash_pick(ref_id, "surname" + salt, SURNAME_POOL)]
            return f"{rank} {surname}"

        # First name and surname are picked INDEPENDENTLY. Treating the pools as
        # fixed pairs gave ~100 options per gender, and with 466 settlers
        # registered that produced 129 shared names - "Felicia Bright" landed on
        # six different people. Combining the two lists gives thousands.
        #
        # Names already in the registry are untouched: lookup() returns the
        # stored identity, so only NEW arrivals use this. Nobody gets renamed.
        firsts = FEMALE_FIRST_NAMES if gender == 1 else MALE_FIRST_NAMES
        given = firsts[_hash_pick(ref_id, "given" + salt, firsts)]
        surname = SURNAME_POOL[_hash_pick(ref_id, "surname" + salt, SURNAME_POOL)]
        return f"{given} {surname}"

    @staticmethod
    def _faction_of(original_name: str) -> str:
        return faction_of(original_name)

    def _assign_voice(self, ref_id: str, gender: int,
                      voice_pool: dict[str, list[str]], race: str = "") -> str:
        key = "female" if gender == 1 else "male"
        if is_child_race(race):
            # The game's own child voices when the TTS has references for them
            # (femalechild / malechild and the named child voice types); an
            # adult voice on a child is the thing this exists to avoid, so
            # with none there is no voice at all.
            pool = voice_pool.get(key + "_child", [])
        elif is_ghoul_race(race):
            # A ghoul in an ordinary human voice sounds wrong. With no ghoul voice
            # there is none at all: the game's own voice type (a ghoul one) is used.
            pool = voice_pool.get(key + "_ghoul", [])
        else:
            pool = voice_pool.get(key, [])
        if not pool:
            return ""
        # The least-used voices first. A hash straight into the pool put
        # the same voice on neighbours - two settlers in one settlement both
        # spoke as the same rand_ voice - while other
        # voices sat unused. Among the voices with the fewest holders the
        # pick is still by hash, so it is stable for a given registry.
        counts = {v: 0 for v in pool}
        for k, e in self._world_items():
            if k != ref_id and e.voice_model in counts:
                counts[e.voice_model] += 1
        least = min(counts.values())
        candidates = [v for v in pool if counts[v] == least]
        return candidates[_hash_pick(ref_id, "voice", candidates)]

    def repair_child(self, ref_id: str, voice_pool: dict[str, list[str]]) -> bool:
        """Give a child registered with an adult identity a child's.

        Registration used to know nothing about race: children carried full
        adult names, old men's and women's voices and bios about tanning
        leather and surviving the ruins alone. Identities are otherwise never rewritten, so this is
        the one deliberate exception, and only for entries a child race
        marks. Returns True when anything changed.
        """
        return self._repair_child_key(self.key(ref_id), voice_pool)

    def _repair_child_key(self, ref_id: str, voice_pool: dict[str, list[str]]) -> bool:
        entry = self._entries.get(ref_id)
        if not entry or not is_child_race(entry.race):
            return False
        wants_name = " " in entry.assigned_name.strip()
        wants_bio = " is a child" not in entry.bio
        child_pool = voice_pool.get(("female" if entry.gender == 1 else "male") + "_child", [])
        wants_voice = bool(child_pool) and entry.voice_model not in child_pool
        if not (wants_name or wants_bio or wants_voice):
            return False
        with self._lock:
            if wants_name:
                entry.assigned_name = self._child_name_from_existing_locked(ref_id, entry)
            if wants_voice:
                entry.voice_model = self._assign_voice(ref_id, entry.gender, voice_pool, entry.race)
            entry.bio = self._generate_bio(
                ref_id, entry.assigned_name, entry.gender, entry.race, entry.voice_accent,
                faction_of(entry.original_game_name), entry.favourite_song)
            try:
                self._save_locked()
            except OSError as e:
                logger.warning(f"registry child repair not saved (will retry on next lookup): {e}")
        logger.info(f"registry: {ref_id} is a child - now {entry.assigned_name} (voice={entry.voice_model or 'none'})")
        return True

    def _child_name_from_existing_locked(self, ref_id: str, entry) -> str:
        """The child's first name, keeping the one they already answer to.

        Re-rolling from the hash would rename them: "Pat Sloan" came out as
        "Davis", because the adult name was drawn when first names and
        surnames were still picked as fixed pairs. The player knows them as
        Pat. Caller holds _lock.
        """
        titles = {PILOT_PREFIX, *BROTHERHOOD_RANKS, *GUNNER_RANKS, *RAIDER_NICKNAMES}
        first = entry.assigned_name.strip().split()[0] if entry.assigned_name.strip() else ""
        taken = {e.assigned_name for k, e in self._world_items() if k != ref_id}
        if first and first.isalpha() and first not in titles and first not in taken:
            return first
        return self._unique_name_locked(ref_id, entry.gender, entry.original_game_name, entry.race)

    def repair_children(self, voice_pool: dict[str, list[str]]) -> int:
        """Repair every child entry, not only the ones met again.

        repair_child runs on lookup, so a child in a settlement the player
        does not return to keeps an adult identity indefinitely. This sweeps the whole registry once the voice pool is
        known. Returns how many were changed.
        """
        refs = [k for k, e in self._world_items() if is_child_race(e.race)]
        changed = sum(1 for ref in refs if self._repair_child_key(ref, voice_pool))
        if changed:
            logger.info(f"registry: {changed} child identit{'y' if changed == 1 else 'ies'} repaired")
        return changed

    def _generate_bio(self, ref_id: str, name: str, gender: int, race: str, accent: str = "",
                      faction: str = "", favourite_song: str = "") -> str:
        trait = PERSONALITY_TRAITS[_hash_pick(ref_id, "trait", PERSONALITY_TRAITS)]
        pronoun = "She" if gender == 1 else "He"
        if is_child_race(race):
            age = CHILD_AGES[_hash_pick(ref_id, "age", CHILD_AGES)]
            occupation = CHILD_OCCUPATIONS[_hash_pick(ref_id, "occupation", CHILD_OCCUPATIONS)]
            backstory = CHILD_BACKSTORIES[_hash_pick(ref_id, "backstory", CHILD_BACKSTORIES)]
            return (
                f"{name} is a child of about {age}, {trait}. "
                f"{pronoun} spends most days {occupation}. "
                f"{name} {backstory}. "
                f"{pronoun} talks like a kid that age - short, direct, curious, and not about grown-up work or the past."
                + (f" {pronoun} loves it when "
                   f'"{favourite_song.split(" - ")[-1]}" comes on the radio.'
                   if favourite_song else "")
            )
        # Faction NPCs draw from their own pools; everyone else keeps the settler
        # ones. A Gunner who "spends most days tending crops" contradicts the rank
        # in his own name.
        occ_pool = FACTION_OCCUPATIONS.get(faction, OCCUPATIONS)
        back_pool = FACTION_BACKSTORIES.get(faction, BACKSTORY_FRAGMENTS)
        occupation = occ_pool[_hash_pick(ref_id, "occupation", occ_pool)]
        backstory = back_pool[_hash_pick(ref_id, "backstory", back_pool)]
        possessive = "her" if gender == 1 else "his"
        # The trait trails the noun phrase rather than sitting inside it. Traits
        # are multi-word phrases as often as they are adjectives, and
        # "a pragmatic to a fault human wastelander" was the result of treating
        # them as adjectives — as was "a optimistic despite everything" before
        # a vowel. Appended after a comma, every trait in the pool reads.
        accent_note = _ACCENT_BIO_NOTES.get(accent, "")
        return (
            f"{name} is a {race.lower()} wastelander, {trait}. "
            f"{pronoun} spends most days {occupation}. "
            f"{name} {backstory}."
            + (f" {accent_note.format(pronoun=pronoun, possessive=possessive)}" if accent_note else "")
            # Title only, no artist: an NPC would say "they're playing Civilization",
            # not recite a credit.
            + (f" {pronoun} has a soft spot for "
               f'"{favourite_song.split(" - ")[-1]}" when it comes on the radio.'
               if favourite_song else "")
        )


def faction_of(original_name: str) -> str:
    """Map the game's own name for an NPC onto a naming convention.

    Matched on a substring because the game supplies variants - "Gunner
    Conscript", "Raider Scum" - and all of them want the same treatment.
    Returns "" when the name carries no faction, meaning use the default pool.
    """
    lowered = (original_name or "").lower()
    # Checked before the others: the game calls these "Brotherhood Knight",
    # "BoS Scribe" and so on, and a rank word alone is too weak a signal.
    if "brotherhood" in lowered or lowered.startswith("bos "):
        return "brotherhood"
    # "Synth" also appears in "Synth Survivor" and courser variants; all of
    # them are Institute units and take a designation.
    if "synth" in lowered or "courser" in lowered:
        return "synth"
    if "pilot" in lowered:
        return "pilot"
    if "gunner" in lowered:
        return "gunner"
    if "raider" in lowered or "scavver" in lowered:
        return "raider"
    return ""


def is_generic_name(name: str) -> bool:
    """True when the game's name for an NPC is a role rather than a person.

    Exact match for the civilian roles, plus anything carrying a faction, so
    "Gunner Conscript" is caught as well as a bare "Gunner".
    """
    return name in GENERIC_NPC_NAMES or faction_of(name) != ""


def _stated_rank(original_name: str, ranks: list[str]) -> str:
    """Return the rank the game's own name already states, or "".

    Longest match first, so "Knight-Sergeant" is not mistaken for "Knight" and
    "Staff Sergeant" not for "Sergeant".
    """
    lowered = (original_name or "").lower()
    for rank in sorted(ranks, key=len, reverse=True):
        if rank.lower() in lowered:
            return rank
    return ""


def _pick_favourite_song(ref_id: str) -> str:
    """A track from the real Diamond City list, stable for this ref_id.

    Imported lazily: radio_songs is generated data and the registry is imported
    by tests that have no interest in it.
    """
    try:
        from src.radio_songs import DIAMOND_CITY_SONGS
    except Exception:
        return ""
    songs = sorted(DIAMOND_CITY_SONGS.values())
    if not songs:
        return ""
    return songs[_hash_pick(ref_id, "favsong", songs)]
