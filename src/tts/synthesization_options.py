class SynthesizationOptions:
    """Options and additional information that can affect the synthesization of a voice line
    """
    def __init__(self, aggro: bool, is_first_line_of_response: bool,
                 radio_comms: bool = False, prefix_audio: str | None = None, hush: bool = False,
                 gender: int | None = None) -> None:
        self.__aggro = aggro
        self.__gender = gender
        self.__is_first_line_of_response = is_first_line_of_response
        self.__radio_comms = radio_comms
        self.__prefix_audio = prefix_audio
        self.__hush = hush

    @property
    def prefix_audio(self) -> str | None:
        """A sound played in front of this line, in the same file (the farter, or an add-on pack)."""
        return self.__prefix_audio

    @property
    def gender(self) -> int | None:
        """The speaker's sex as the game reports it (1 = female): a voice service with no reference
        for the speaker falls back on a voice of the right sex."""
        return self.__gender

    @property
    def hush(self) -> bool:
        """Whisper this line: the player is sneaking (src/hush.py)."""
        return self.__hush

    @property
    def radio_comms(self) -> bool:
        """Render this line as power-armor helmet radio (player AND the
        speaker are both sealed in power armor)."""
        return self.__radio_comms
    
    @property
    def aggro(self) -> bool:
        """Is the NPC saying this angry/in combat right now?
        """
        return self.__aggro
    
    @property
    def is_first_line_of_response(self) -> bool:
        """Is this the first spoken voiceline of the given response?
        """
        return self.__is_first_line_of_response