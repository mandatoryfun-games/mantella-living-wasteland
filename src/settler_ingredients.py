"""Ingredients for settler profiles.

The first ten profiles came back as one person: 8 of 10 "gruff but with a soft spot for children",
6 "lies awake at night worrying", "a small garden", "that's just the way it is". The prompt's own
examples were copied. Each settler now gets their own draw from these lists - seeded by their ref
id, so the same settler always gets the same draw - and the model only writes them into a paragraph.
"""
from __future__ import annotations

import random

TRAITS = [
    "nosy", "vain about their hair", "superstitious", "a terrible liar", "fussy about cleanliness",
    "quick to laugh", "easily embarrassed", "competitive about everything", "a show-off", "painfully honest",
    "lazy when nobody is watching", "a hopeless romantic", "suspicious of newcomers", "a gossip",
    "a penny-pincher", "generous to a fault", "forgetful", "a know-it-all", "shy with strangers",
    "loud", "moody in the mornings", "a worrier about small things", "proud of their cooking",
    "stubborn about the wrong things", "a flirt", "deeply religious in a quiet way", "a prankster",
    "sentimental about old things", "blunt to the point of rudeness", "restless", "patient", "jealous",
    "bookish", "a homebody", "cheerful in a way that annoys people", "secretly brave", "a sore loser",
    "a hypochondriac", "polite to a fault", "a daydreamer",
]
WANTS = [
    "to learn to read properly", "a proper bed with a real mattress", "to see the ocean up close",
    "to win back a friend they fell out with", "a dog", "to be taken seriously at settlement meetings",
    "to find out what happened to their brother", "to open a little bar", "to get married this year",
    "a pair of boots that fit", "to visit Diamond City once", "to learn to shoot straight",
    "to build a still", "to grow real tomatoes", "to get their old guitar fixed", "a quiet week",
    "to be left alone", "a room of their own", "to trade for a working radio", "to beat someone at cards",
    "to make caravan guard", "to repay a debt", "to name something after themselves",
    "to see a real pre-war film", "to hear from their parents", "to learn to cook something new",
]
WORRIES = [
    "their eyesight is going", "a neighbour is stealing from the stores", "they are getting old",
    "the person they like doesn't like them back", "their cough", "the caravans stop coming",
    "they will be blamed for the last raid", "nobody would miss them", "the water tastes off lately",
    "they owe the wrong person caps", "their past will catch up with them", "they talk too much",
    "they are a coward", "ghouls", "the deathclaw someone swore they saw", "being sent away",
    "the Institute replacing someone they know", "losing their nerve in a fight", "rain on the crops",
    "their teeth", "they will never leave this place", "that this place is all there is",
]
SECRETS = [
    "used to be a raider, briefly", "cannot actually swim", "keeps a stash of Nuka-Cola under the floor",
    "was once in love with a ghoul", "cheats at cards", "is terrified of dogs", "can't read",
    "left a family behind in another settlement", "talks to their dead wife at night",
    "took caps from a dead caravan and never told anyone", "faked an injury to skip watch duty",
    "has never fired a gun", "writes letters they never send", "is older than they say",
    "once ate a mole rat raw on a dare and liked it", "keeps a pre-war photo of strangers",
    "thinks one of the neighbours is a synth", "was thrown out of Diamond City", "hums show tunes",
]
SPEECH = [
    "speaks in short, clipped sentences", "rambles and loses the thread", "swears creatively",
    "never swears and says 'golly'", "asks questions back instead of answering", "mutters to themselves",
    "has a dry, deadpan humour", "calls everyone 'friend'", "exaggerates everything",
    "speaks very softly", "laughs at their own jokes", "uses old pre-war slang", "sighs a lot",
    "is formal and stiff", "talks with their hands", "corrects other people's words",
    "says 'anyway' to change the subject", "starts sentences with 'Look,'", "hums between sentences",
]
INTERESTS = [
    "old baseball cards", "Grognak comics", "cooking with whatever is around", "the stars",
    "pre-war cars", "fishing", "card games", "radio dramas", "carving little figures", "birds",
    "pre-war fashion", "home-made remedies", "ghost stories", "the Silver Shroud", "brewing",
    "maps and old roads", "music from Diamond City Radio", "chess", "knitting", "dogs",
    "betting on anything", "old songs their mother sang", "rebuilding a motorbike", "bugs",
]


def draw(ref_id: str) -> dict:
    """Their ingredients - the same every time for the same settler."""
    rng = random.Random(f"settler:{ref_id}")
    return {
        "traits": rng.sample(TRAITS, 2),
        "want": rng.choice(WANTS),
        "worry": rng.choice(WORRIES),
        "secret": rng.choice(SECRETS),
        "speech": rng.choice(SPEECH),
        "interest": rng.choice(INTERESTS),
    }
