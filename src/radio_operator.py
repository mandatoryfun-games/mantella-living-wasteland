"""The switchboard operator that answers the radio handset.

Using the handset reaches a MACHINE, not a person: it asks who you want,
puts you through if that contact exists, and drops the line if it does not.
Before this, an unmatched hail fell through to the pilot with nothing to
signal the dial had failed - a hail for a companion was answered by the
pilot.

Its lines are fixed on purpose. They are spoken without an LLM round trip,
so the operator replies instantly and can never improvise, roleplay, or be
mistaken for one of the people you actually call. The voice is a robot
reference for the same reason: you should never have to wonder whether you
are talking to the system or to somebody real.
"""
from dataclasses import dataclass

import src.utils as utils

logger = utils.get_logger()

# The switchboard's voice: a robot, so it is never mistaken for a contact.
OPERATOR_VOICE = "robotmolly"
OPERATOR_NAME = "Radio Operator"


@dataclass
class HailResult:
    """What the operator does with one spoken hail."""
    line: str
    persona: dict | None      # the contact to connect, when there is one
    hang_up: bool


class RadioOperator:
    """One call's worth of switchboard state."""

    # Says what the tone is for. A beep with no explanation reads as a
    # glitch - the player has to be told it means "speak now, say a name".
    GREETING = "Operator. Say the name you want after the tone."
    RETRY = "Didn't catch that. Say the name again after the tone."
    NO_CONTACT = "No contact by that name. Clearing the channel."
    NO_CONTACTS_AT_ALL = "No contacts on file. Clearing the channel."
    # Said in the OPERATOR's voice, before the persona swap. Without it a
    # successful dial was pure silence until the contact happened to speak,
    # which reads exactly like a failed one.
    CONNECTING = "Connecting."
    # The player hung up (said the end phrase) before anyone answered, or
    # never said a name at all. Fixed lines, like everything else here: the
    # end phrase used to reach the LLM's goodbye generator with the relay
    # still wearing the operator persona, so the switchboard improvised a
    # farewell.
    CLEARING = "Clearing the channel."
    NO_ANSWER = "No name given. Clearing the channel."
    # The game reported the dialled contact dead or hostile (see
    # callee_context.callee_unreachable), or the book already says so. A
    # fixed line: the alternative was a dead contact chatting warmly.
    NO_ANSWER_ON_CHANNEL = "No answer on that channel. Clearing the channel."
    # Quiet moments before the switchboard gives up. Each one re-asks; a
    # channel nobody speaks on must still close, or the microphone stays
    # open on a dead line once the conversation's own silence cap trips.
    MAX_SILENCES = 3

    # A mishear gets two more goes: speech recognition mangles precisely the
    # short names this depends on ("call" + a short name can arrive as one
    # mangled word), and dropping the line would mean digging the handset
    # out again. Two was too few - the channel kept clearing while the
    # player worked out who was even on file.
    MAX_ATTEMPTS = 3

    def __init__(self, max_attempts: int = MAX_ATTEMPTS):
        self.__max_attempts = max_attempts
        self.__attempts = 0
        self.__silences = 0
        self.__connected = False
        self.__hung_up = False

    @property
    def is_connected(self) -> bool:
        return self.__connected

    @property
    def is_hung_up(self) -> bool:
        """Whether this operator has already cleared the channel.

        A dropped call left the object live and willing to connect: an
        utterance arriving between the hang-up directive and the end
        sequence actually running would put the player through on a channel
        that had just been closed.
        """
        return self.__hung_up

    def greet(self, contacts=None) -> str:
        """The line that opens the channel.

        It names who can be reached. Without that the player had to guess,
        spend an attempt finding out, and only then heard the list - which
        is exactly how three calls in a row got cleared in game.
        """
        # Deliberately does NOT read the book out. It grows, and a
        # switchboard that recites twenty names before every call is worse
        # than one that simply asks. The list is for the retry, where the
        # player has shown they need it.
        return self.GREETING

    def persona(self, contacts) -> dict:
        """The operator's own identity, worn by the relay until a contact is
        connected."""
        return {
            "name": OPERATOR_NAME,
            "voice_model": OPERATOR_VOICE,
            "in_game_voice": OPERATOR_VOICE,
            "csv_voice": OPERATOR_VOICE,
            "advanced_voice": "",
            "gender": 0,
            "ref_id": "",
            "bio": ("An automated radio switchboard. It states who it can "
                    "reach, connects the caller, and says nothing else."),
            "last_seen": "",
        }

    def hail(self, spoken: str, contacts) -> HailResult | None:
        """Handle one player utterance while the channel is open.

        Returns None once somebody is connected - from then on the player is
        talking to a person, and ordinary conversation must never re-dial or
        drop the line.
        """
        if self.__connected:
            return None
        if self.__hung_up:
            # The channel is already cleared; the end sequence just has not
            # caught up yet. Nothing more is going to happen on this line.
            return None

        if not (spoken or "").strip():
            # Silence, not a mishear. Ask again without spending an attempt,
            # or two quiet moments would clear a channel nobody had used -
            # but not forever: a line nobody speaks on closes after a few.
            self.__silences += 1
            if self.__silences >= self.MAX_SILENCES:
                logger.info("Operator heard nothing three times - clearing the channel")
                self.__hung_up = True
                return HailResult(self.NO_ANSWER, None, True)
            return HailResult(self.GREETING, None, False)

        names = contacts.names()
        if not names:
            self.__attempts = self.__max_attempts
            self.__hung_up = True
            return HailResult(self.NO_CONTACTS_AT_ALL, None, True)

        from src.radio_contacts import dial_persona
        persona = dial_persona(contacts, spoken)
        if persona and getattr(contacts, "unreachable", lambda n: None)(persona["name"]):
            # Known to be dead or hostile from an earlier call: not dialled,
            # and the retry list above never offered the name.
            logger.info(f"Operator refusing '{persona['name']}': marked "
                        f"{contacts.unreachable(persona['name'])}")
            self.__hung_up = True
            return HailResult(self.NO_ANSWER_ON_CHANNEL, None, True)
        if persona:
            self.__connected = True
            logger.info(f"Operator connecting the caller to '{persona['name']}'")
            # No "connecting you to..." line: the contact answering IS the
            # connection, the way picking up a phone works. Announcing it
            # would also have to be spoken BEFORE the persona swap, or it
            # comes out in the callee's voice.
            return HailResult("", persona, False)

        self.__attempts += 1
        if self.__attempts < self.__max_attempts:
            return HailResult(f"{self.RETRY} I can reach {self._listed(names)}.",
                              None, False)
        logger.info(f"Operator found no contact in '{spoken}' - clearing the channel")
        self.__hung_up = True
        return HailResult(self.NO_CONTACT, None, True)

    def hang_up(self) -> None:
        """The caller put the handset down before anyone answered."""
        self.__hung_up = True

    def mark_connected(self) -> None:
        """An incoming call (src/incoming_calls.py): the player answered someone who rang -
        nobody to ask for, so the switchboard stays out of it."""
        self.__connected = True

    # As many names as are useful to hear read aloud in one breath.
    MAX_NAMES_SPOKEN = 5

    @classmethod
    def _listed(cls, names: list[str]) -> str:
        names = list(names)
        extra = len(names) - cls.MAX_NAMES_SPOKEN
        if extra > 0:
            names = names[:cls.MAX_NAMES_SPOKEN]
            return ", ".join(names) + f" and {extra} others"
        if len(names) == 1:
            return names[0]
        return ", ".join(names[:-1]) + f" or {names[-1]}"
