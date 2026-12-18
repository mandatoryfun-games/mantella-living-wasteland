"""Character arc consolidation for hierarchical NPC memory (Tier 4).

Periodically consolidates diary entries into character arc summaries,
giving NPCs coherent long-term personality development over very long playthroughs.
Diary entries (weekly narratives) compress into arc summaries (monthly+ character development).
"""
import logging

from src.conversation.conversation_db import ConversationDB
from src.llm.message_thread import message_thread
from src.llm.messages import UserMessage

logger = logging.getLogger(__name__)


# A few days spent at one place turned into "I'm now based there, securing it is my priority" in the
# arc - each rewrite builds on the last and hardens such a claim.
VISITS_ARE_NOT_HOMES = ("\n\nWhere you have been lately is a visit, not a home or a cause: call a place your home or "
                        "base, or something your priority, only when you yourself said so in these notes.")


class ArcConsolidator:
    """Consolidates diary entries into character arc summaries when thresholds are met."""

    def __init__(self, db: ConversationDB, client, config, language_name: str, game_name: str):
        self.__db = db
        self.__client = client
        self.__config = config
        self.__summary_model: str | None = config.summary_model
        self.__language_name = language_name
        self.__game_name = game_name

    def maybe_consolidate(self, world_id: str, npc_name: str, npc_ref_id: str,
                          current_game_days: float, player_name: str = "the player") -> bool:
        """Check if arc consolidation is due and perform it if so.

        Requires BOTH thresholds to be met:
        - At least arc_interval_days since last arc
        - At least arc_min_diaries unconsolidated diary entries

        Returns True if a character arc was created.
        """
        interval = self.__config.arc_interval_days
        min_diaries = self.__config.arc_min_diaries

        # Check time threshold
        last_arc_days = self.__db.get_latest_arc_game_days(world_id, npc_name, npc_ref_id)
        days_since = current_game_days - (last_arc_days or 0.0)
        logger.debug(f"Arc check for {npc_name}: days_since={days_since:.1f} (need {interval}), last_arc_days={last_arc_days}")
        if days_since < interval:
            return False

        # Check diary count threshold. Only diaries written since the last arc
        # count, and they are no longer deleted afterwards: the arc deleted every diary it read,
        # so detail (names, jobs) survived only as far as one identity paragraph and companions
        # forgot people they had met. The diaries stay for the relevance pick; the arc is a rewrite of the last
        # arc plus what happened since.
        arcs = self.__db.get_all_character_arcs(world_id, npc_name, npc_ref_id)
        last_arc_ts = max((a.get("diary_to_ts") or 0.0) for a in arcs) if arcs else 0.0
        all_diaries = [d for d in self.__db.get_all_diary_entries(world_id, npc_name, npc_ref_id)
                       if (d.get("summaries_to_ts") or 0.0) > last_arc_ts]
        logger.debug(f"Arc check for {npc_name}: {len(all_diaries)} diary entries (need {min_diaries})")
        if len(all_diaries) < min_diaries:
            return False

        # Build input text from diary entries
        diary_texts = [d["content"].strip() for d in all_diaries if d["content"].strip()]
        if not diary_texts:
            return False

        combined_text = "\n\n".join(diary_texts)
        if arcs and (arcs[-1].get("content") or "").strip():
            combined_text = ("Your story so far:\n" + arcs[-1]["content"].strip()
                             + "\n\nWhat happened since:\n" + combined_text)

        # Call LLM to generate character arc
        prompt = self.__config.arc_prompt.format(
            name=npc_name,
            language=self.__language_name,
            game=self.__game_name,
            player_name=player_name,
        )
        from src.remember.diary import KEEP_NAMES
        prompt += KEEP_NAMES                # names survive the arc rewrite too
        prompt += VISITS_ARE_NOT_HOMES
        thread = message_thread(self.__config, prompt)
        thread.add_message(UserMessage(self.__config, combined_text))
        with self.__client.override_params(max_tokens=4000, stop=[]):
            from src import model_table as _model_table
            _model, _params = _model_table.for_task("summary", self.__summary_model, client=self.__client)
            with _model_table.with_params(self.__client, _params, without=("max_tokens", "stop")):
                arc_content = self.__client.request_call(thread, model_override=_model)

        if not arc_content:
            logger.warning(f"Arc consolidation failed for {npc_name} — LLM returned empty response")
            return False
        from src.remember.degenerate import looks_degenerate
        if looks_degenerate(arc_content):
            # A degenerate arc (thousands of backslashes of token salad) would go
            # into every prompt until the next arc. The diaries stay; the next
            # check tries again.
            logger.warning(f"Arc consolidation for {npc_name} came back as token salad, not saved: {arc_content[:120]!r}")
            return False

        # Clean up LLM artifacts
        arc_content = arc_content.replace('The assistant', npc_name)
        arc_content = arc_content.replace('the assistant', npc_name)
        arc_content = arc_content.replace('The user', player_name)
        arc_content = arc_content.replace('the user', player_name)

        # Save character arc. Built on the last arc, it covers that arc's
        # days too, so its range starts where that one did; the prompt then leaves the older
        # arc out instead of sending two near-identical paragraphs.
        game_days_from = last_arc_days or 0.0
        if arcs and (arcs[-1].get("content") or "").strip() and arcs[-1].get("game_days_from") is not None:
            game_days_from = min(game_days_from, arcs[-1]["game_days_from"])
        diary_from_ts = all_diaries[0]["summaries_from_ts"]
        diary_to_ts = max((d.get("summaries_to_ts") or 0.0) for d in all_diaries)

        self.__db.save_character_arc(
            world_id, npc_name, npc_ref_id, arc_content,
            game_days_from=game_days_from, game_days_to=current_game_days,
            diary_from_ts=diary_from_ts, diary_to_ts=diary_to_ts,
        )

        # the diaries are kept - see the threshold check above

        logger.info(f"Created character arc for {npc_name} (consolidated {len(all_diaries)} diary entries, "
                     f"days {game_days_from:.0f}-{current_game_days:.0f})")
        return True
