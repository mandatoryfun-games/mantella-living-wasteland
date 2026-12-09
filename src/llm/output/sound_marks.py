"""A sound the voice performs ("[chuckle]" -> OmniVoice's [laughter]), carried through the reply pipeline.

The sentence accumulator finds the sound in the model's text before anything else reads it and puts a mark in its
place: brackets, parentheses and asterisks are stage directions to every later step, and would cut it. The mark has
none of the characters any step cuts or cleans at. generate_sentence (output_manager) turns it into the voice's
tag for the line it synthesizes, and takes it out of the text the player sees and the conversation keeps.
"""
from __future__ import annotations

import re

OPEN, CLOSE = "⟦", "⟧"          # ⟦ ⟧
MARK = re.compile(OPEN + r"([a-z-]+)" + CLOSE)


def mark(tag: str) -> str:
    return f"{OPEN}{tag}{CLOSE}"


def has_marks(text: str) -> bool:
    return OPEN in (text or "")


def to_voice(text: str, first_only: bool = False) -> str:
    """The line as the voice gets it: each mark as the tag it names - or only the first, the rest left out."""
    if not first_only:
        return MARK.sub(lambda m: f"[{m.group(1)}]", text or "")
    first = MARK.search(text or "")
    if not first:
        return text
    return text[:first.start()] + f"[{first.group(1)}]" + to_shown(text[first.end():])


def to_shown(text: str) -> str:
    """The line as the player reads it and the conversation keeps it: no marks, and no gap where one stood."""
    if not has_marks(text):
        return text
    out = MARK.sub(" ", text)
    out = re.sub(r"[ \t]+([,.;:!?…])", r"\1", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out
