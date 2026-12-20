"""Milestone world facts.

A curated map of pivotal vanilla quests to one-sentence world-state facts.
When one of these quests is completed, its fact is injected into every
conversation's system prompt so all NPCs — settlers included — reflect the
state of the game world.

FormIDs are hex strings as stored in wiki.db; Papyrus communication uses
decimal ints (see get_milestone_formids_decimal).
"""
from __future__ import annotations

# Insertion order defines the order facts appear in the prompt:
# roughly chronological — arrivals first, endings last.
MILESTONE_FACTS: dict[str, str] = {
    # Minutemen rise
    "001A001C": "Preston Garvey, the last of the Minutemen, and the people he was protecting have settled in Sanctuary.",  # When Freedom Calls
    # the rank is offered when this one ends, not before
    "0011B36E": "The Minutemen have been revived, and the player is their General.",  # The First Step
    "0003A457": "The Minutemen retook the Castle and use it as their headquarters.",  # Taking Independence
    "000AA778": "The Castle's artillery is operational; the Minutemen can bombard targets across the Commonwealth.",  # Old Guns
    # Brotherhood arrival
    "0002BF21": "The Brotherhood of Steel has arrived in the Commonwealth in force — their airship, the Prydwen, is stationed over Boston Airport.",  # Shadow of Steel
    # Main story beats
    "000229E7": "The player tracked down and killed Kellogg, the mercenary who kidnapped their son.",  # Reunions
    "000229EB": "The player hunted down and killed an Institute Courser.",  # Hunter Hunted
    "000229EC": "The player has been inside the Institute itself — almost no one in the Commonwealth can say that.",  # Institutionalized
    "000A8258": "A pitched battle was fought at Bunker Hill between the Institute, the Brotherhood, and the Railroad.",  # The Battle of Bunker Hill
    "000B9F9D": "Paladin Danse of the Brotherhood of Steel was exposed as a synth.",  # Blind Betrayal
    "0015BD39": "The Institute seized the beryllium agitator from Mass Fusion, openly declaring war on the Brotherhood.",  # Mass Fusion
    # Faction eliminations
    "00107A1C": "The Brotherhood of Steel destroyed the Railroad; the synth-freeing network is gone.",  # Tactical Thinking
    "000AC7B3": "The Institute wiped out the Railroad.",  # End of the Line
    "000BACFF": "The Prydwen was destroyed; the Brotherhood of Steel is broken in the Commonwealth.",  # Airship Down
    "00043275": "The Prydwen was destroyed; the Brotherhood of Steel is broken in the Commonwealth.",  # Rockets' Red Glare
    "000DFB3C": "The Prydwen was destroyed; the Brotherhood of Steel is broken in the Commonwealth.",  # With Our Powers Combined
    # Endings
    "0010C64A": "The Institute has been destroyed — the Minutemen led the final assault. The Institute's grip on the Commonwealth is over.",  # The Nuclear Option (Minutemen)
    "0010C64B": "The Institute has been destroyed — the Brotherhood of Steel led the final assault. The Institute's grip on the Commonwealth is over.",  # The Nuclear Option (BoS)
    "0010C64C": "The Institute has been destroyed — the Railroad brought it down from within. The Institute's grip on the Commonwealth is over.",  # The Nuclear Option (Railroad)
    "000BAD00": "The Institute reigns unchallenged beneath the Commonwealth, and the player is its Director.",  # Nuclear Family
}


# Second facts for quests that settle more than one thing. The main facts say
# the player entered the Institute and that it fell, but never that the son
# was found or that he died: a companion called on the radio after the
# Nuclear Option still talked about the missing son. Both are about the player, so radiant chatter
# leaves them out like the other player facts.
_SHAUN_DEAD = "Shaun, the player's son and the Institute's Father, is dead."
EXTRA_FACTS: dict[str, list[str]] = {
    "000229EC": ["The player found their son Shaun inside the Institute. He is Father, an old man, and the Institute's leader."],  # Institutionalized
    "0010C64A": [_SHAUN_DEAD],  # The Nuclear Option (Minutemen)
    "0010C64B": [_SHAUN_DEAD],  # The Nuclear Option (BoS)
    "0010C64C": [_SHAUN_DEAD],  # The Nuclear Option (Railroad)
    "000BAD00": [_SHAUN_DEAD],  # Nuclear Family (Father dies of his illness)
}


# A completed quest on the right makes the fact on the left obsolete
# (present-tense facts that a later event contradicts).
SUPERSEDED_BY: dict[str, set[str]] = {
    # Prydwen "is stationed over Boston Airport" — until it gets shot down
    "0002BF21": {"000BACFF", "00043275", "000DFB3C"},
}


def get_milestone_formids_decimal() -> list[int]:
    """Milestone FormIDs as decimal ints, for sending to Papyrus."""
    return [int(formid, 16) for formid in MILESTONE_FACTS]


_finish_stages: dict[str, int] | None = None


def finish_stage(stage_table: str) -> int:
    """The quest's success stage from a wiki "Quest stage table FO4" (the lowest stage marked
    status = finish), 0 when none is marked."""
    import re
    finish = []
    for n, status in re.findall(r"\|\s*status(\d+)\s*=\s*(\w+)", stage_table or ""):
        if status.lower() == "finish":
            m = re.search(r"\|\s*stage" + n + r"\s*=\s*(\d+)", stage_table)
            if m:
                finish.append(int(m.group(1)))
    return min(finish) if finish else 0


def get_milestone_finish_stages() -> list[int]:
    """Each milestone's success stage, in get_milestone_formids_decimal()'s order (0 = none known:
    the game falls back to "completed"). A failed quest counts as completed in Papyrus: the
    Minutemen ending fails Tactical Thinking, and every NPC was told "the Brotherhood destroyed
    the Railroad" though the player kept all factions friendly."""
    global _finish_stages
    if _finish_stages is None:
        _finish_stages = {}
        try:
            from src.wiki.wiki_db import WikiDB
            db = WikiDB()
            if db.is_available:
                for formid in MILESTONE_FACTS:
                    row = db.conn.execute("SELECT wiki_content FROM quests WHERE upper(formid)=?",
                                          (formid.upper(),)).fetchone()
                    _finish_stages[formid] = finish_stage(row[0]) if row else 0
        except Exception:
            pass
    return [_finish_stages.get(formid, 0) for formid in MILESTONE_FACTS]


def _is_formid(value) -> bool:
    """Whether this is a FormID and not Papyrus's idea of nothing.

    A new save reported its completed milestones as the string "None"
    and int() on it ended every turn in an internal error.
    """
    text = str(value).strip()
    return bool(text) and text.isdigit()


def build_world_facts(completed_decimal_ids, exclude_player: bool = False) -> str:
    """Turn completed milestone FormIDs (decimal strings or ints, as reported
    by Papyrus) into a newline-joined facts block. Unknown ids are ignored.

    exclude_player drops the facts phrased around the player's own deeds. Used
    for radiant conversations, where the NPCs are talking to each other with
    the player standing right there: handing them a list of the player's
    exploits is an invitation to discuss the player in the third person."""
    completed = {int(i) for i in completed_decimal_ids if _is_formid(i)}
    facts = []
    for formid, fact in MILESTONE_FACTS.items():
        if int(formid, 16) not in completed or fact in facts:
            continue
        if exclude_player and "the player" in fact.lower():
            continue
        superseders = SUPERSEDED_BY.get(formid, set())
        if any(int(s, 16) in completed for s in superseders):
            continue
        facts.append(fact)
        for extra in EXTRA_FACTS.get(formid, []):
            if extra in facts or (exclude_player and "the player" in extra.lower()):
                continue
            facts.append(extra)
    return "\n".join(facts)
