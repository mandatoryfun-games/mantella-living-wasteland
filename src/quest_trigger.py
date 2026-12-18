"""Quest trigger detection and quest list processing.

This module handles the 'what's the plan?' feature — a configurable trigger phrase
that causes the companion to list the player's running quests grouped by faction.
Completely decoupled from the existing NPC-scoped quest context system.
"""
import re

from src.wiki.addon_plugins import hex_for, split_id_field
import logging

logger = logging.getLogger(__name__)

_FACTION_MAP = {
    'rr': 'Railroad', 'bos': 'Brotherhood of Steel', 'BoS': 'Brotherhood of Steel',
    'inst': 'Institute', 'Inst': 'Institute', 'minm': 'Minutemen',
}


def _normalize(text: str) -> str:
    """Strip punctuation and lowercase for fuzzy trigger matching."""
    return re.sub(r"[^\w\s]", "", text).strip().lower()


def trigger_phrases(trigger_phrase: str) -> list[str]:
    """The configured phrases, comma-separated, blanks dropped. One phrase
    was never enough: "what's the plan" is what a player types, "what is the
    plan" is what speech recognition hands back."""
    return [p.strip() for p in (trigger_phrase or "").split(",") if p.strip()]


def is_quest_trigger(player_input: str, trigger_phrase: str) -> bool:
    """Check if player input matches any configured quest trigger phrase.

    Exact match only (after normalizing case/punctuation).
    Does not match if the phrase is embedded in a longer sentence.
    """
    if not player_input or not trigger_phrase:
        return False
    said = _normalize(player_input)
    return any(said == _normalize(p) for p in trigger_phrases(trigger_phrase))


def parse_running_quests(raw: str) -> list[dict]:
    """Parse Papyrus running quest data into structured list.

    Input format: "FormID:QuestName:stage|FormID:QuestName:stage|..."
    Returns list of dicts with formid_decimal, name, stage.
    """
    if not raw or raw == "NONE":
        return []

    quests = []
    seen: set[str] = set()
    for entry in raw.split("|"):
        # The form id is the first field and the stage the LAST: a quest
        # name may itself contain a colon ("Treasure Hunt: Raider hunting
        # for Caps"), which used to leave the stage reading
        # " Raider hunting for Caps:30".
        head, sep, stage = entry.rpartition(":")
        formid, sep2, name = head.partition(":")
        if not sep or not sep2 or not formid:
            continue
        # An add-on quest arrives as "<decimal local id>@<plugin>".
        formid, plugin = split_id_field(formid)
        # The game scans the wiki's id list, which carries the same quest
        # under several pages (Getting Technical three times), so the same
        # running quest came back three times.
        key = f"{formid}@{plugin or ''}"
        if key in seen:
            continue
        seen.add(key)
        quest = {
            'formid_decimal': formid,
            'name': name,
            'stage': stage,
        }
        if plugin:
            quest['plugin'] = plugin
        quests.append(quest)
    return quests


_STAGE_TABLE = re.compile(r"\{\{Quest stage table(.*?)\}\}", re.S)
_STAGE_ROW = re.compile(r"\|\s*stage(\d+)\s*=\s*(\d+)")


def first_displayed_stage(wiki_content: str | None) -> int | None:
    """The lowest stage the wiki's stage table lists for a quest.

    The stage table documents the stages a player sees. A radiant quest
    sits below its first listed stage from the moment the game starts it in
    the background - a quest can idle at stage 10 with its table starting
    at 30 while the player has never spoken to its quest giver. None when there is no table.
    """
    if not wiki_content:
        return None
    m = _STAGE_TABLE.search(wiki_content)
    if not m:
        return None
    stages = [int(s) for _, s in _STAGE_ROW.findall(m.group(1))]
    return min(stages) if stages else None


def _numeric_stage(stage) -> int | None:
    try:
        return int(str(stage).strip())
    except (TypeError, ValueError):
        return None


def enrich_quests_with_metadata(quests: list[dict], db=None) -> list[dict]:
    """Enrich parsed quests with faction/location metadata from wiki DB.

    Modifies quests in-place, adding 'faction' and 'location' keys, and
    'offered' = False for a quest still below the first stage its wiki
    stage table lists (started by the game, not yet given to the player).
    """
    for quest in quests:
        quest.setdefault('faction', '')
        quest.setdefault('location', '')
        quest.setdefault('offered', True)

        if not db or not db.is_available:
            continue

        try:
            plugin = quest.get('plugin') or None
            formid_hex = hex_for(quest['formid_decimal'], plugin)
            if plugin:
                quest_info = db.get_quest_by_formid(formid_hex, plugin)
            else:
                quest_info = db.get_quest_by_formid(formid_hex)
            if quest_info:
                quest['name'] = quest_info.get('title', quest['name'])
                quest_type = quest_info.get('quest_type', '')
                quest['location'] = quest_info.get('location', '')
                for prefix, faction_name in _FACTION_MAP.items():
                    if quest_type.startswith(prefix):
                        quest['faction'] = faction_name
                        break
                if not quest['faction'] and 'main' in quest_type:
                    quest['faction'] = 'Main Quest'
                first = first_displayed_stage(quest_info.get('wiki_content'))
                stage = _numeric_stage(quest.get('stage'))
                if first is not None and stage is not None and stage < first:
                    quest['offered'] = False
        except (ValueError, Exception) as e:
            logger.debug(f"Error enriching quest {quest['formid_decimal']}: {e}")


def offered_quests(quests: list[dict]) -> list[dict]:
    """Only the quests the player has actually been given."""
    return [q for q in quests if q.get('offered', True)]

    return quests


def group_quests_by_faction(quests: list[dict]) -> dict[str, list[dict]]:
    """Group quests by faction. Quests without a faction go to 'Other'."""
    if not quests:
        return {}

    groups: dict[str, list[dict]] = {}
    for quest in quests:
        faction = quest.get('faction', '') or 'Other'
        if faction not in groups:
            groups[faction] = []
        groups[faction].append(quest)
    return groups


def build_quest_context_for_llm(quests: list[dict]) -> str:
    """Build the context string to inject into the LLM conversation.

    No stage numbers or game system info — just quest names, factions, locations.
    Instructs the LLM to summarize factions and let the player drill down.
    """
    groups = group_quests_by_faction(quests)

    # Build faction summary
    summary_parts = []
    for faction, faction_quests in groups.items():
        summary_parts.append(f"{faction}: {len(faction_quests)} mission(s)")
    faction_summary = ", ".join(summary_parts)

    # Build quest list grouped by faction (no stage numbers)
    grouped_list = ""
    for faction, faction_quests in groups.items():
        quest_names = []
        for q in faction_quests:
            desc = f"  - {q['name']}"
            if q.get('location'):
                desc += f" at {q['location']}"
            quest_names.append(desc)
        grouped_list += f"\n{faction}:\n" + "\n".join(quest_names) + "\n"

    return (
        f"[SYSTEM: The player is asking about their missions. They have {len(quests)} running missions "
        f"across these categories: {faction_summary}\n"
        f"\nMission list by category:{grouped_list}\n"
        f"INSTRUCTIONS: Do NOT mention stage numbers, quest IDs, or any game system information — "
        f"speak naturally in character. Say 'mission' or 'job', never 'quest'. "
        f"Summarize the categories and ask which area they want to focus on "
        f"(e.g. 'We've got Railroad business, Brotherhood orders, and some loose ends — what's on your mind?'). "
        f"If they then mention a specific faction or mission name, narrow to those missions from the list. "
        f"Keep it conversational and in-character.]"
    )
