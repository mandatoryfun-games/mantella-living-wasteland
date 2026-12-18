"""[wear: item] / [remove: item] in an NPC's line become equip actions.

The keyword actions ("Inventory:", "Follow:") carry no argument; an outfit
change needs the item's name, so it rides in a bracketed token anywhere in
the sentence, is stripped before TTS, and reaches the game as
`mantella_npc_equip:<name>` on the sentence's actions (Papyrus matches the
prefix and the name against the speaker's inventory).
"""
from src.inventory_context import extract_wear_tokens
from src.llm.output.output_parser import output_parser, sentence_generation_settings
from src.llm.sentence_content import SentenceContent
import src.utils as utils

logger = utils.get_logger()


class wear_parser(output_parser):

    def __init__(self, blocked_reason: str | None = None, blocked_for=None, mood_tracker=None) -> None:
        super().__init__()
        # (scripts v88) "[mood: X]" -> one face action per change of mood (src/face_mood.py)
        self.__moods = mood_tracker
        # Set for the whole reply when no outfit change may be acted on
        # (aboard the vertibird: an EquipItem on a seated actor pops them
        # out of the seat). Tokens are still stripped from the speech.
        self.__blocked_reason = blocked_reason
        # Or decided per speaker: only the seated are refused.
        self.__blocked_for = blocked_for

    @staticmethod
    def _sealed_in(speaker) -> bool:
        """By the worn gear, never the game's flag (it can be true for a
        companion wearing nothing). A speaker with no worn data is not sealed in."""
        from src.http.communication_constants import communication_constants as cc
        from src.inventory_context import in_power_armour_frame
        get = getattr(speaker, "get_custom_character_value", None)
        if not callable(get):
            return False
        try:
            worn = get(cc.KEY_ACTOR_WORN)
        except Exception:
            return False
        return in_power_armour_frame(worn if isinstance(worn, str) else None)

    def cut_sentence(self, output: str, current_settings: sentence_generation_settings) -> tuple[SentenceContent | None, str | None]:
        return None, output

    def modify_sentence_content(self, cut_content: SentenceContent, last_content: SentenceContent | None,
                                settings: sentence_generation_settings) -> tuple[SentenceContent | None, SentenceContent | None]:
        from src.face_mood import extract_mood
        cleaned, actions = extract_wear_tokens(cut_content.text)
        cleaned, mood = extract_mood(cleaned)
        # Tokens the accumulator lifted out of the stream ahead of the cut
        # (see sentence_accumulator.TOKEN) wait in the settings for the
        # next sentence through - the one they were written in or beside.
        lifted = getattr(settings, "wear_tokens", None)
        writers = getattr(settings, "wear_token_speakers", None)
        lifted_by: dict[int, str] = {}       # id(action) -> the label it was written under
        if lifted:
            for i, token in enumerate(lifted):
                found = extract_wear_tokens(token)[1]
                label = writers[i] if writers is not None and i < len(writers) else None
                for a in found:
                    if label:
                        lifted_by[id(a)] = label
                actions.extend(found)
                lifted_mood = extract_mood(token)[1]
                if lifted_mood is not None:
                    mood = lifted_mood
            lifted.clear()
            if writers is not None:
                writers.clear()
        if cleaned != cut_content.text:
            cut_content.text = cleaned          # a mood tag alone is never spoken, actions or not
        if mood is not None and self.__moods is not None:
            face = self.__moods.action_for(getattr(cut_content.speaker, "name", "") or "", mood)
            if face is not None:
                logger.log(28, f"Face mood for {getattr(cut_content.speaker, 'name', '?')}: {face['identifier']}")
                cut_content.actions.append(face)
        if actions:
            cut_content.text = cleaned
            speaker = cut_content.speaker
            # (scripts v86) [use: ...] / [give: ...] are not outfit changes: they ride on this
            # line to the speaker and skip the outfit planner and the power-armour lock. Using
            # an item is an EquipItem too, so a seated speaker is still refused (it pops them
            # out of the seat); handing one over is not.
            from src.inventory_context import is_item_action
            items = [a for a in actions if is_item_action(a["identifier"])]
            actions = [a for a in actions if not is_item_action(a["identifier"])]
            from src.inventory_context import send_item_action
            resolve = getattr(settings, "resolve_speaker", None)
            for action in items:
                owner = speaker
                if id(action) in lifted_by and resolve is not None:
                    owner = resolve(lifted_by[id(action)]) or speaker
                from src.inventory_context import needs_their_feet
                seated = (needs_their_feet(action["identifier"])
                          and (self.__blocked_reason or (self.__blocked_for(owner) if self.__blocked_for else None)))
                if seated:
                    logger.log(28, f"Item use ignored: {seated}")
                    continue
                how = send_item_action(action, owner, cut_content if owner is speaker else None)
                logger.log(28, f"Item action by {getattr(owner, 'name', '?')}: {action['identifier']} ({how})")
            if not actions:
                return cut_content, last_content
            # a lifted token belongs to its writer, as items do: "A: Fine,
            # I'll suit up. [wear: armour]\nB: Hm." planned the armour for B
            by_owner: dict[int, tuple] = {}
            for action in actions:
                owner = speaker
                if id(action) in lifted_by and resolve is not None:
                    owner = resolve(lifted_by[id(action)]) or speaker
                by_owner.setdefault(id(owner), (owner, []))[1].append(action)
            from src.outfit_orders import plan_and_send
            for owner, own_actions in by_owner.values():
                who = getattr(owner, 'name', '?')
                if self._sealed_in(owner):
                    # The frame locks the outfit. The token is
                    # still stripped from what is said; nothing is sent.
                    logger.log(28, f"Outfit change ignored: {who} is in power armour")
                    continue
                blocked = self.__blocked_reason or (self.__blocked_for(owner) if self.__blocked_for else None)
                if blocked:
                    logger.log(28, f"Outfit change ignored: {blocked}")
                    continue
                # Made safe (armour over a proper layer, armour off ending in an
                # outfit) and, with scripts v77, sent as orders addressed to the
                # writer: a change on a sentence the player talked over was lost
                # with it. What comes back still needs a sentence of theirs.
                for action in own_actions:
                    logger.log(28, f"Outfit change requested by {who}: {action['identifier']}")
                for action in plan_and_send(owner, own_actions):
                    if owner is speaker:
                        cut_content.actions.append(action)
                    else:
                        logger.log(28, f"Outfit change dropped: no line of {who}'s to carry it")
        return cut_content, last_content

    def get_cut_indicators(self) -> list[str]:
        return []
