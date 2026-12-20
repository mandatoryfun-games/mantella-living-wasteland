"""Was that meant for them? A sentence said with the eyes on someone is not always said to them.

The open microphone starts a conversation with whoever the player looks at while speaking. In game a remark to
someone outside the game ("that might be why they can hear it"), said with the head turned to an old woman on a
chair, started a conversation with her. A start by look alone is therefore asked after first: a model reads the
words and says whether they could be for the one looked at. A name or a hail needs no asking, and neither does
anything said inside a conversation.

It must never hold the player up: the question has a short limit, and anything but a plain "no" - no answer, a
fault, a model that does not say - counts as meant.
"""
from __future__ import annotations

import re
import threading
from typing import Callable

from src import utils

logger = utils.get_logger()


# What a generic person is called by the game in place of a name. Put into the question as a name ("they turned to
# look straight at Settler") the model refused plain questions to their face; asked about "a settler" it did not.
_WHAT_THEY_ARE = {"settler", "mercenary", "raider", "gunner", "guard", "trader", "merchant", "vendor", "provisioner",
                  "farmer", "scavenger", "drifter", "minuteman", "doctor", "scribe", "knight", "paladin", "soldier",
                  "caravan", "traveler", "traveller", "wastelander", "survivor", "refugee", "resident", "citizen"}


def _person(name: str) -> str:
    """A name that is only what they are, as a person: "Settler" -> "a settler". A name of their own stays."""
    word = (name or "").strip()
    return f"a {word.lower()}" if word.lower() in _WHAT_THEY_ARE else name


def question(said: str, name: str, talking_with=()) -> str:
    """The question put to the model. talking_with: the player is in a conversation with these, and the one
    looked at is not part of it - asked then is whether the line was put to the bystander or to them."""
    name = _person(name)
    others = [str(n) for n in talking_with if n]
    if others:
        them = " and ".join([", ".join(others[:-1]), others[-1]] if len(others) > 1 else others)
        # Worded against recorded answers too. Asked whether it was put "to someone new" or was "the next line of
        # the talk", the model refused every plain question to the one looked at ("Do you have any duct tape?").
        return (f"In a video game the player has just said this aloud: \"{(said or '').strip()}\"\n"
                f"They are talking with {them}. As they said it they turned to look straight at {name}, who stands "
                f"near and is not part of that talk.\n"
                f"Was it said TO {name}? Yes when it is something one would say to {name} - a greeting, a question "
                f"(about them, what they have, sell or do, or this place) or a request they could answer or act "
                f"on: the player turned to them to say it. No when it continues the talk with {them}: a reply, "
                f"agreement or disagreement with them, words about {name} rather than to them, or words that name "
                f"{them}.\n"
                f"Answer with one word: yes or no.")
    # Worded against recorded answers (tools/record_meant_for_them.py, tests/test_meant_for_them.py). Asked only
    # "to start talking with them, or about something else entirely?", the model refused a third of the lines
    # put to someone's face - a request ("Can I get a drink?"), an order, a remark about their place - and the
    # player stood there unanswered. Saying what counts on each side lost none of the refusals that were right.
    return (f"In a video game the player has just said this aloud: \"{(said or '').strip()}\"\n"
            f"They were looking at {name} as they said it and were not in a conversation with anyone.\n"
            f"Was it said TO {name}, to start talking with them? A greeting, a question, a request or an order "
            f"that {name} could answer or act on counts, and so does a remark or a piece of news told to {name} "
            f"about themselves, the place or what is happening around them. Or was the player talking to "
            f"themselves, to someone outside the game, about the game or their equipment, or about where they "
            f"mean to go or what they will do next?\n"
            f"Answer with one word: yes or no.")


# A short question about what just happened around the player: put to whoever they look at, not asked of the model.
# In game "What was that?" after a noise, looking at a Minuteman, was judged not meant for him twice, and nobody
# answered.
_WHAT_JUST_HAPPENED = re.compile(
    r"^(?:(?:hey|oi|whoa|woah|wait|huh|so|okay|ok)[,!. ]+)?"
    r"(?:what was that|what's that|what is that|did you (?:hear|see) that|what's going on|what is going on"
    r"|what happened|what's happening|what is happening|what the hell was that)[?!. ]*$", re.IGNORECASE)


def about_what_just_happened(said: str) -> bool:
    return bool(_WHAT_JUST_HAPPENED.match((said or "").strip().replace("’", "'")))


def verdict(reply: str | None) -> bool:
    """True (meant for them) unless the reply is a plain no."""
    words = "".join(c if c.isalpha() else " " for c in (reply or "").lower()).split()
    return not (words and words[0] == "no")


class SaidToThem:
    TIMEOUT_SECONDS = 1.5

    def __init__(self, ask: Callable[[str], str | None]):
        self._ask = ask             # the question to a model, its reply back (or None)

    def __call__(self, said: str, name: str, talking_with=()) -> bool:
        """talking_with: those the player is already in a conversation with (see question). Asked for a start
        with nothing running, no answer counts as meant - the player must not be left standing; asked whether a
        bystander is brought into a running conversation, it counts as not: a look alone brings nobody."""
        answer: list[str | None] = []
        in_a_talk = bool([n for n in talking_with if n])
        if not in_a_talk and about_what_just_happened(said):
            return True

        def run():
            try:
                answer.append(self._ask(question(said, name, talking_with)))
            except Exception as e:
                logger.debug(f"Open mic: whether it was meant for {name} could not be asked: {e}")
                answer.append(None)

        asking = threading.Thread(target=run, daemon=True, name="said-to-them")
        asking.start()
        asking.join(self.TIMEOUT_SECONDS)
        if not answer:
            logger.info(f"Open mic: no answer in {self.TIMEOUT_SECONDS:.1f} s on whether \"{said.strip()}\" was "
                        f"meant for {name} - taken as {'not ' if in_a_talk else ''}meant")
            return not in_a_talk
        if in_a_talk and not (answer[0] or "").strip():
            return False
        return verdict(answer[0])
