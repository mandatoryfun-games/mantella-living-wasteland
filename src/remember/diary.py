"""Diary consolidation for hierarchical NPC memory.

Periodically consolidates conversation summaries into first-person diary entries,
giving NPCs more natural long-term memory. Inspired by human memory consolidation:
recent memories stay detailed (summaries), older ones become compressed narratives (diary).
"""
import logging

from src.conversation.conversation_db import ConversationDB
from src.llm.message_thread import message_thread
from src.llm.messages import UserMessage

logger = logging.getLogger(__name__)

# Summaries are consolidated in chronological chunks of this many, one diary entry each.
# All at once, hundreds of game days were squeezed into one short entry that named none of the
# people or jobs involved, and the companion forgot them.
CHUNK = 10

# Appended to the configured diary/arc prompt (config.ini's own text stays as the user set it).
KEEP_NAMES = ("\n\nAlways keep, by name, every person, place and job or mission that appears in these "
              "notes - who you met, where you went, what you did for or with whom. A memory without "
              "the names in it is useless later.")


class DiaryConsolidator:
    """Consolidates conversation summaries into diary entries when thresholds are met."""

    def __init__(self, db: ConversationDB, client, config, language_name: str, game_name: str):
        self.__db = db
        self.__client = client
        self.__config = config
        self.__summary_model: str | None = config.summary_model
        self.__language_name = language_name
        self.__game_name = game_name

    def maybe_consolidate(self, world_id: str, npc_name: str, npc_ref_id: str,
                          current_game_days: float, player_name: str = "the player",
                          location: str = "") -> bool:
        """Check if diary consolidation is due and perform it if so.

        Requires BOTH thresholds to be met:
        - At least diary_interval_days since last diary entry
        - At least diary_min_summaries unconsolidated summaries

        Returns True if a diary entry was created.
        """
        interval = self.__config.diary_interval_days
        min_summaries = self.__config.diary_min_summaries

        # Check time threshold
        last_diary_days = self.__db.get_latest_diary_game_days(world_id, npc_name, npc_ref_id)
        days_since = current_game_days - (last_diary_days or 0.0)
        if days_since < interval:
            return False

        # Check summary count threshold
        all_summaries = self.__db.get_all_summaries(world_id, npc_name, npc_ref_id)
        if len(all_summaries) < min_summaries:
            return False

        created = 0
        game_days_from = last_diary_days or 0.0
        for start in range(0, len(all_summaries), CHUNK):
            chunk = all_summaries[start:start + CHUNK]
            last_chunk = start + CHUNK >= len(all_summaries)
            days = [s.get("game_days") for s in chunk
                    if isinstance(s.get("game_days"), (int, float)) and s.get("game_days") > 1]
            # a middle chunk without days (orphan / replaced summaries carry none) keeps the
            # previous end day: current_game_days made the next chunks run backwards
            game_days_to = current_game_days if last_chunk else (max(days) if days else game_days_from)
            if not self.__write_entry(world_id, npc_name, npc_ref_id, chunk, game_days_from, game_days_to,
                                      player_name, location):
                break                       # the rest stay summaries; the next check tries again
            game_days_from = game_days_to
            created += 1
        if created:
            logger.info(f"Created {created} diary entr{'y' if created == 1 else 'ies'} for {npc_name} "
                        f"(from {len(all_summaries)} summaries, up to day {game_days_from:.0f})")
        return created > 0

    def __write_entry(self, world_id: str, npc_name: str, npc_ref_id: str, chunk: list[dict],
                      game_days_from: float, game_days_to: float, player_name: str, location: str) -> bool:
        summary_texts = [s["content"].strip() for s in chunk if s["content"].strip()]
        if not summary_texts:
            return False
        combined_text = "\n\n".join(summary_texts)
        prompt = self.__config.diary_prompt.format(
            name=npc_name,
            language=self.__language_name,
            game=self.__game_name,
            player_name=player_name,
        ) + KEEP_NAMES
        thread = message_thread(self.__config, prompt)
        thread.add_message(UserMessage(self.__config, combined_text))
        with self.__client.override_params(max_tokens=3000, stop=[]):
            from src import model_table as _model_table
            _model, _params = _model_table.for_task("summary", self.__summary_model, client=self.__client)
            with _model_table.with_params(self.__client, _params, without=("max_tokens", "stop")):
                diary_content = self.__client.request_call(thread, model_override=_model)

        if not diary_content:
            logger.warning(f"Diary consolidation failed for {npc_name} — LLM returned empty response")
            return False
        from src.remember.degenerate import looks_degenerate
        if looks_degenerate(diary_content):
            # token salad from the model: the summaries stay, the next check tries again
            logger.warning(f"Diary for {npc_name} came back as token salad, not saved: {diary_content[:120]!r}")
            return False

        # Clean up LLM artifacts
        diary_content = diary_content.replace('The assistant', npc_name)
        diary_content = diary_content.replace('the assistant', npc_name)
        diary_content = diary_content.replace('The user', player_name)
        diary_content = diary_content.replace('the user', player_name)

        summaries_from_ts = chunk[0]["from_ts"]
        summaries_to_ts = chunk[-1]["to_ts"]
        self.__db.save_diary_entry(
            world_id, npc_name, npc_ref_id, diary_content,
            game_days_from=game_days_from, game_days_to=game_days_to,
            summaries_from_ts=summaries_from_ts, summaries_to_ts=summaries_to_ts,
            location=location,
        )
        # only this chunk's summaries go
        self.__db.delete_summaries_before_ts(world_id, npc_name, npc_ref_id, summaries_to_ts)
        return True
