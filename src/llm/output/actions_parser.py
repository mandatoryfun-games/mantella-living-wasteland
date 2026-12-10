from src.llm.output.output_parser import output_parser, sentence_generation_settings
from src.llm.sentence_content import SentenceContent
from src.conversation.action import Action
import src.utils as utils

logger = utils.get_logger()

    

_last_pilot_pickup = -1e9          # time.monotonic() of the last pilot pickup sent
PICKUP_REPEAT_SECONDS = 60.0

class actions_parser(output_parser):
    def __init__(self, actions: list[Action]) -> None:
        super().__init__()
        self.__actions = actions
        self.__suppressing = False

    def cut_sentence(self, output: str, current_settings: sentence_generation_settings) -> tuple[SentenceContent|None, str|None]:
        return None, output

    def modify_sentence_content(self, cut_content: SentenceContent, last_content: SentenceContent | None, settings: sentence_generation_settings) -> tuple[SentenceContent | None, SentenceContent | None]:
        if self.__suppressing:
            # A command keyword has already fired. Anything still arriving on this
            # response is the model narrating what it thinks the command produced,
            # so it is dropped rather than spoken.
            cut_content.text = ""
            return cut_content, last_content

        # The model does not always write the colon. "EndConversation." reached
        # TTS as dialogue and was spoken aloud as "End Conversation dot", because
        # only `keyword + ":"` was ever matched.
        #
        # The looser form is deliberately narrow: it fires only when the WHOLE
        # sentence is the keyword. `Vision` and `Listen` are ordinary English
        # words, so matching them before any full stop would swallow a real line
        # such as "The rads have left me with blurry vision."
        bare = cut_content.text.strip().rstrip(".!?:;,").strip()

        if ":" in cut_content.text or bare:
            for action in self.__actions:
                keyword = action.keyword + ":"
                is_colon_form = keyword in cut_content.text
                # Bare form only for compound CamelCase keywords such as
                # EndConversation. Single common words - Listen, Vision,
                # Wait, Attack - are everyday NPC dialogue, and "Listen."
                # as a whole sentence was being swallowed and dispatched.
                is_compound = any(c.isupper() for c in action.keyword[1:])
                is_whole_sentence = (is_compound
                                     and bare.lower() == action.keyword.lower())
                if is_colon_form or is_whole_sentence:
                    if is_colon_form:
                        cut_content.text = cut_content.text.replace(keyword,"").strip()
                    else:
                        cut_content.text = ""
                    identifier = action.identifier
                    speaker = cut_content.speaker
                    if identifier == "mantella_npc_summon" and (
                            getattr(speaker, "game_name", "") == "My Pilot"
                            or str(getattr(speaker, "name", "")).startswith("Pilot ")):
                        # a pilot's "on my way" is the aircraft coming to land by the player,
                        # not the pilot's actor walking over: otherwise a pilot told "land" over
                        # the radio was sent on foot while the aircraft hovered on
                        from src.flight_command import ORDER_ACTION_PREFIX
                        identifier = ORDER_ACTION_PREFIX + "pickup"
                        # once a minute: a closing "See you then." sent a second pickup after
                        # the first - the aircraft is already on its way
                        import time as _time
                        global _last_pilot_pickup
                        if _time.monotonic() - _last_pilot_pickup < PICKUP_REPEAT_SECONDS:
                            logger.log(28, "Pilot pickup already under way - not sent again")
                            continue
                        _last_pilot_pickup = _time.monotonic()
                    cut_content.actions.append({'identifier': identifier})
                    logger.log(28, f'Action triggered: {action.name} ({identifier})')
                    if action.suppress_response:
                        # The keyword is a command, not the opening of a line. Whatever
                        # the model wrote after it is not dialogue.
                        cut_content.text = ""
                        self.__suppressing = True
                        settings.stop_generation = True
                    elif action.is_interrupting:
                        settings.stop_generation = True
        return cut_content, last_content
    
    def get_cut_indicators(self) -> list[str]:
        return [":"]
