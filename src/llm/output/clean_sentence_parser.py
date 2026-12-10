import re
import src.utils as utils
from src.llm.output.output_parser import output_parser, sentence_generation_settings
from src.llm.sentence_content import SentenceContent

logger = utils.get_logger()


class clean_sentence_parser(output_parser):
    """Class to track narrations in the current output of the LLM."""
    def __init__(self) -> None:
        super().__init__()

    def cut_sentence(self, output: str, current_settings: sentence_generation_settings) -> tuple[SentenceContent | None, str]:
        return None, self.clean_sentence(output)
        
    def clean_sentence(self, sentence: str) -> str:
        def remove_as_a(sentence: str) -> str:
            """Remove an 'As an AI (language model),' disclaimer from the beginning of a sentence. Only that:
            any 'As a ...,' went ('As a kid, I lived in Diamond City.' lost 'As a kid,'), and only when a
            chunk happened to start there."""
            match = re.match(r"\s*As an? (?:AI|artificial intelligence|language model|large language model|"
                             r"AI language model|virtual assistant|digital assistant)\b[^,]*,\s*", sentence)
            if match:
                logger.log(28, f"Removed '{match.group(0).strip()}' from response")
                sentence = sentence[match.end():]
            return sentence
        
        if ('Well, well, well' in sentence):
            sentence = sentence.replace('Well, well, well', 'Well well well')

        sentence = remove_as_a(sentence)
        sentence = sentence.replace('\r\n', ' ')
        sentence = sentence.replace('\n', ' ')
        sentence = sentence.replace('[', '(')
        sentence = sentence.replace(']', ')')
        sentence = sentence.replace('{', '(')
        sentence = sentence.replace('}', ')')
        # local models sometimes get the idea in their head to use double asterisks **like this** in sentences instead of single
        # this converts double asterisks to single so that they can be filtered out appropriately
        sentence = sentence.replace('**','*')
        return sentence

    def modify_sentence_content(self, cut_content: SentenceContent, last_content: SentenceContent | None, settings: sentence_generation_settings) -> tuple[SentenceContent | None, SentenceContent | None]:
        return cut_content, last_content
