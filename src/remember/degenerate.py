"""Model output that is not language: a provider fault, not a memory.

A provider endpoint can return token salad for a while: summaries of hundreds
of backslashes, a whole character arc of thousands of backslashes with tokens
from several scripts, and some spoken lines. A saved arc like that is then read
into every prompt of that character. Nothing written to memory should be
saved without a look: a summary is retried, an arc or diary waits for the
next attempt, and the material it was made from is kept.
"""
import re

# The commonest English words: real prose of any length is a fifth to a
# third of these; the salad is under a twentieth.
_STOP = {"the", "a", "an", "and", "i", "to", "of", "was", "we", "in", "it", "that", "he", "she", "my",
         "with", "for", "on", "is", "me", "you", "but", "at", "his", "her", "had", "as", "be", "have"}
_WORD = re.compile(r"[A-Za-z']+")


def looks_degenerate(text: str | None, min_words: int = 30) -> bool:
    """True when a text is not language: too few common words for its length,
    backslash or bracket runs, or a large share of non-ASCII characters (a
    line in one language never mixes six scripts). Short texts are judged
    on the punctuation and the scripts only."""
    text = text or ""
    if not text.strip():
        return False
    words = _WORD.findall(text)
    if len(text) > 20:
        non_ascii = sum(1 for c in text if ord(c) > 127) / len(text)
        if non_ascii > 0.15:
            return True
    if text.count("\\") >= 10 or re.search(r"[\\{}|\[\]]{6,}", text):
        return True
    if len(words) >= min_words:
        stop = sum(1 for w in words if w.lower() in _STOP)
        if stop / len(words) < 0.06:
            return True
    return False
