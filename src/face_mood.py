"""Facial moods: the face an NPC makes follows what they say.

The model starts a reply with "[mood: amused]" (MOOD_RULE, in the prompt). The tag is
stripped before speech like the wear tokens and becomes an action on that line,
"mantella_npc_face:<keyword form id>", only when the speaker's mood changes. The game
(scripts v88, MantellaConversation.SetFaceMood) calls the engine's own
Actor.ChangeAnimFaceArchetype with that AnimFaceArchetype keyword - what Bethesda's
quests do mid-scene (Danny InPain, the Mayor Irritated) - and resets everyone touched
with ChangeAnimFaceArchetype(None) at the end of the conversation and on every load, the
way the game's own scripts reset the actors they change.
Never the player (it breaks the camera); humans and ghouls only, loaded and alive.

All AnimFaceArchetype keywords are in Fallout4.esm (form ids below), so
the id is small and safe for Papyrus "as int".
"""
from __future__ import annotations

import re

from src.http.communication_constants import communication_constants as cc

ACTION_PREFIX = cc.PREFIX + "npc_face:"

# mood word the model may write -> AnimFaceArchetype keyword form id (Fallout4.esm)
MOODS: dict[str, int] = {
    "neutral": 0x0D755D, "happy": 0x0FA847, "amused": 0x0FA84D, "friendly": 0x0C866F, "grateful": 0x0FA84F,
    "relieved": 0x18E863, "impressed": 0x18E865, "awed": 0x18E866, "confident": 0x0C866C, "flirting": 0x112004,
    "angry": 0x0FA84A, "irritated": 0x0C8670, "stern": 0x0FA849, "defiant": 0x114CC3, "disgust": 0x0C8674,
    "sad": 0x0FA848, "somber": 0x17B499, "depressed": 0x0C866D, "tired": 0x0FA850, "in pain": 0x100286,
    "afraid": 0x0FA84B, "nervous": 0x0C8671, "worried": 0x0FA852, "concerned": 0x0FA84C, "pleading": 0x111073,
    "surprised": 0x0C8672, "disbelief": 0x0FA853, "puzzled": 0x0C8673, "thinking": 0x18E864, "question": 0x154F0E,
    "suspicious": 0x0FA854, "sarcastic": 0x0FA84E, "conspiratorial": 0x0FA851, "apologetic": 0x118A4D,
    "sinister": 0x0FDC77,
}
# words a model reaches for that are not on the list
ALIASES = {"angry": "angry", "mad": "angry", "furious": "angry", "annoyed": "irritated", "joyful": "happy",
           "cheerful": "happy", "glad": "happy", "smiling": "happy", "laughing": "amused", "playful": "amused",
           "scared": "afraid", "fearful": "afraid", "anxious": "nervous", "upset": "sad", "grim": "somber",
           "serious": "stern", "calm": "neutral", "curious": "puzzled", "confused": "puzzled", "shocked": "surprised",
           "skeptical": "suspicious", "sceptical": "suspicious", "wary": "suspicious", "flirty": "flirting",
           "seductive": "flirting", "proud": "confident", "smug": "confident", "hurt": "in pain", "pain": "in pain",
           "sorry": "apologetic", "disgusted": "disgust", "warm": "friendly", "kind": "friendly", "exhausted": "tired"}

MOOD_TOKEN = re.compile(r"[\[(]\s*mood\s*:\s*([a-zA-Z ]{2,24}?)\s*[\])]", re.IGNORECASE)
# the tag written wrong at the start of a line: "[neutral: Yeah, we're airborne" was spoken "neutral: Yeah, ..."
LEADING_MOOD = re.compile(r"^\s*(?:\[\s*|\(\s*)?([a-zA-Z]{3,14}(?: [a-zA-Z]{2,8})?)\s*(?::|\]|\))\s*")

MOOD_RULE = ("Start every reply with the face you make while saying it, as [mood: X] - it is not spoken. "
             "X is one of: neutral, happy, amused, friendly, grateful, relieved, impressed, confident, flirting, "
             "angry, irritated, stern, defiant, disgust, sad, somber, tired, in pain, afraid, nervous, worried, "
             "concerned, pleading, surprised, puzzled, thinking, suspicious, sarcastic, apologetic. Most of the "
             "time it is neutral or friendly; match the words, not the situation around them.")


def mood_id(word: str) -> int | None:
    w = " ".join((word or "").lower().split())
    w = ALIASES.get(w, w)
    return MOODS.get(w)


def extract_mood(text: str) -> tuple[str, int | None]:
    """Strip every [mood: X] from a line; the keyword id of the last recognised one, or None. A known mood word
    written as a tag the wrong way at the very start ("[neutral:", "amused:", "[sad]") goes too."""
    if text:
        lead = LEADING_MOOD.match(text)
        if lead and mood_id(lead.group(1)) is not None:
            rest, found = extract_mood(text[lead.end():])
            return rest, found if found is not None else mood_id(lead.group(1))
    if not text or "mood" not in text.lower():
        return text, None
    found = None
    for m in MOOD_TOKEN.finditer(text):
        fid = mood_id(m.group(1))
        if fid is not None:
            found = fid
    cleaned = MOOD_TOKEN.sub("", text)
    if cleaned == text:
        return text, None
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip(), found


class MoodTracker:
    """The last mood sent per speaker in this conversation: an action only on a change."""

    def __init__(self) -> None:
        self._last: dict[str, int] = {}

    def action_for(self, speaker_name: str, fid: int | None) -> dict | None:
        if fid is None or not speaker_name:
            return None
        # neutral is THEIR OWN face, not the generic Neutral archetype: many named characters
        # have faces of their own. It is sent as 0 = ChangeAnimFaceArchetype(None), the game's reset.
        if fid == MOODS["neutral"]:
            fid = 0
        if self._last.get(speaker_name, 0) == fid:
            return None              # unchanged - and a first "neutral" has nothing to undo
        self._last[speaker_name] = fid
        return {"identifier": f"{ACTION_PREFIX}{fid}"}
