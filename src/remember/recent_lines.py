"""What each NPC in a radiant chat has said lately, so they move on.

Settlers chatting among themselves kept coming back to the same few things - the purifier
"humming along real steady", scavenging the perimeter, the walls - because their prompt is the
settlement's stats and their job, and nothing says what was talked about an hour ago. This
lists each one's own recent lines (any conversation, real time), newest first, for the prompt
to say "already said - talk about something else"."""
from __future__ import annotations

import time

from src.remember.recollect import own_lines

MAX_AGE_SECONDS = 6 * 3600      # real time: a play session
PER_NPC = 5
MAX_CHARS = 160                 # per line, trimmed


def recent_lines(db, world_id: str, names: list[str], now: float | None = None) -> list[tuple[str, str]]:
    """[(name, line)] - each NPC's own recent lines, newest first, at most PER_NPC each."""
    if db is None or not names:
        return []
    now = time.time() if now is None else now
    out: list[tuple[str, str]] = []
    for name in names:
        rows = db.conn.execute(
            "SELECT content FROM messages WHERE world_id = ? AND role = 'assistant' "
            "AND (npc_name = ? OR content LIKE ?) AND created_at > ? "
            "AND COALESCE(is_system_generated, 0) = 0 ORDER BY created_at DESC LIMIT 40",
            (world_id, name, f"%{name}:%", now - MAX_AGE_SECONDS)).fetchall()
        seen, mine = set(), []
        for (content,) in rows:
            text = own_lines(str(content), name).strip()
            if not text or text.lower() in seen:
                continue
            seen.add(text.lower())
            mine.append((name, text if len(text) <= MAX_CHARS else text[:MAX_CHARS].rsplit(" ", 1)[0] + "..."))
            if len(mine) >= PER_NPC:
                break
        out.extend(mine)
    return out


def section(lines: list[tuple[str, str]]) -> str:
    if not lines:
        return ""
    body = "\n".join(f"- {name}: \"{text}\"" for name, text in lines)
    return ("=== ALREADY SAID LATELY ===\n" + body + "\n"
            "These were all said in the last few hours. Do not bring the same things up again - not the "
            "same chores, the same complaint or the same news in other words. Talk about something else: "
            "each other, something small that happened today, a memory, a rumour, a plan, a joke - or let "
            "it drop.")
