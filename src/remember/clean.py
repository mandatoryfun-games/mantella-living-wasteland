"""Strip what a model wraps around a memory before it is stored.

A summary, diary entry or arc is written back into every later prompt as the
character's own words, so a preamble ("Here's my attempt at writing a diary
entry as <name> from Fallout 4, based on the provided conversation summaries:")
or a markdown heading ("**Diary Entry**") is read aloud as part of who they
are. Both have been seen in real memory databases.
"""
import re

# A line that talks ABOUT the text rather than being it. Matched only at the
# very top, and only whole lines: "here's" mid-paragraph is ordinary speech.
_PREAMBLE = re.compile(
    r"^\s*(?:here(?:'s| is| are)\b.*?(?:attempt|entry|summary|diary|version|rewrite|take)\b.*?:?"
    r"|(?:sure|certainly|okay|of course)[!,.]?.*?(?:entry|summary|diary)\b.*?:?"
    r"|\*{0,2}\s*\[?\s*diary entry\s*\]?\s*\*{0,2}\s*:?"
    r"|\*{0,2}\s*(?:summary|character arc|arc)\s*\*{0,2}\s*:?)\s*$",
    re.IGNORECASE)

# A line that is nothing but bold text: a heading ("**Personal Log, Jun
# Long**", "**Day 509**"). The words stay, on their own line; the stars go.
_BOLD_LINE = re.compile(r"^\s*\*\*(.+?)\*\*\s*$")


def clean_memory_text(text: str | None) -> str:
    """Drop leading preamble lines and the markdown stars around headings."""
    if not text:
        return ""
    lines = text.strip().splitlines()
    while lines and (_PREAMBLE.match(lines[0]) or not lines[0].strip()):
        lines.pop(0)
    lines = [_BOLD_LINE.sub(r"\1", line) for line in lines]
    # A heading may itself be a preamble once its stars are gone.
    while lines and (_PREAMBLE.match(lines[0]) or not lines[0].strip()):
        lines.pop(0)
    return "\n".join(lines).strip()
