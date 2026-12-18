import src.utils as utils
from openai.types.chat import ChatCompletionMessageParam
import unicodedata
from src.config.config_loader import ConfigLoader
from src.image.image_manager import ImageManager
from src.llm.client_base import ClientBase
from src.llm.messages import ImageMessage

logger = utils.get_logger()


class ImageClient(ClientBase):
    '''Image class to handle LLM vision
    '''
    @utils.time_it
    def __init__(self, config: ConfigLoader, secret_key_file: str, image_secret_key_file: str) -> None:
        self.__config = config    
        self.__custom_vision_model: bool = config.custom_vision_model

        if self.__custom_vision_model: # if using a custom model for vision, load these custom config values
            setup_values = {'api_url': config.vision_llm_api, 'llm': config.vision_llm, 'llm_params': config.vision_llm_params, 'custom_token_count': config.vision_custom_token_count}
        else: # default to base LLM config values, with the model table's dialogue model
            from src import model_table
            setup_values = {'api_url': config.llm_api, 'llm': model_table.model_for("dialogue", config.llm), 'llm_params': config.llm_params, 'custom_token_count': config.custom_token_count}
        
        super().__init__(**setup_values, secret_key_files=[image_secret_key_file, secret_key_file])

        if self.__custom_vision_model:
            if self._is_local:
                logger.info(f"Running local vision model")
            else:
                logger.log(23, f"Running Mantella with custom vision model '{config.vision_llm}'")

        self.__end_of_sentence_chars = ['.', '?', '!', ';', '。', '？', '！', '；', '：']
        self.__end_of_sentence_chars = [unicodedata.normalize('NFKC', char) for char in self.__end_of_sentence_chars]

        self.__vision_prompt: str = config.vision_prompt.format(game=config.game.display_name)
        self.__detail: str = "low" if config.low_resolution_mode else "high"
        self.__image_manager: ImageManager | None = ImageManager(config.game, 
                                                config.save_folder, 
                                                config.save_screenshot, 
                                                config.image_quality, 
                                                config.low_resolution_mode, 
                                                config.resize_method, 
                                                config.capture_offset,
                                                config.use_game_screenshots,
                                                config.game_path)
        self._resize_target = None
        self.last_image_attached = False

    # The game's Vision > Resize figure (pixels on the short side), and whether
    # the last add_image_to_messages actually attached an image.
    _resize_target: int | None = None
    last_image_attached: bool = False

    @property
    def describes_separately(self) -> bool:
        """True when a separate vision model turns the image into text and
        the main model never sees a picture - so the main model's own
        image support is irrelevant."""
        return self.__custom_vision_model

    def capture_ready(self) -> bool:
        """A game capture is on disk for the next call to attach."""
        manager = self.__image_manager
        return bool(manager is not None and getattr(manager, "has_game_capture", lambda: False)())

    CAPTURE_WAIT_SECONDS = 3.0
    # the description went in bare, the action prompt says "reply with exactly 'Vision:'",
    # and the model did - with the picture already in front of it
    SEEING_NOW = ("(You are looking right now - this is what you see. Answer from it in your own words; "
                  "do not reply 'Vision:'.)\n")

    def _wait_for_game_capture(self) -> None:
        """A look asked for this turn: the game is writing its capture while the model is
        called. Without a short wait the answer went out blind ("no capture on disk yet") and the look
        only landed on the player's NEXT line - the NPC invented what it saw meanwhile.
        Waits, at most CAPTURE_WAIT_SECONDS, for the file to appear and stop growing (the original
        raw capture is ~80 MB). Only when the game takes the pictures."""
        import os
        import time
        manager = self.__image_manager
        if manager is None or not getattr(manager, "_ImageManager__use_game_screenshots", False):
            return
        # the .jpg of scripts v102+ or the .png of older ones - watching the .jpg alone
        # stalled every look of an older script the full wait
        on_disk = getattr(manager, "_capture_on_disk", None)
        jpg = getattr(manager, "_ImageManager__game_image_file_path", None)
        if not on_disk and not jpg:
            return
        deadline = time.monotonic() + self.CAPTURE_WAIT_SECONDS
        last_size = -1
        while time.monotonic() < deadline:
            path = on_disk() if on_disk else jpg
            try:
                size = os.path.getsize(path) if path else -1
            except OSError:
                size = -1
            if size > 0 and size == last_size:
                return                      # written and settled
            last_size = size
            time.sleep(0.15)

    def set_resize_target(self, short_side: int | None) -> None:
        self._resize_target = short_side if short_side and short_side > 0 else None
    
    @utils.time_it
    def add_image_to_messages(self, openai_messages: list[ChatCompletionMessageParam], vision_hints: str) -> list[ChatCompletionMessageParam]:
        '''Adds a captured image to the latest user message

        Args:
            openai_messages (list[ChatCompletionMessageParam]): The existing list of messages in the OpenAI format

        Returns:
            list[ChatCompletionMessageParam]: The updated list of messages with the image added
        '''
        self.last_image_attached = False
        self._wait_for_game_capture()
        target = self._resize_target
        image = self.__image_manager.get_image(target) if target else self.__image_manager.get_image()
        if image is None:
            # Not an error any more: the game captures on request, and the
            # file is simply not there until it has.
            logger.log(23, "No vision capture available for this call")
            return openai_messages
        self.last_image_attached = True
        
        # Find the last user message by walking backwards, skipping assistant/tool messages
        last_user_message_idx = None
        for i in range(len(openai_messages) - 1, -1, -1):
            if openai_messages[i]['role'] == 'user':
                last_user_message_idx = i
                break
        
        if not self.__custom_vision_model:
            # Add the image to the last user message or create a new message if needed
            logger.debug(f"Adding image to messages: {len(openai_messages)} messages")
            if last_user_message_idx is not None:
                openai_messages[last_user_message_idx]['content'] = [
                    {"type": "text", "text": openai_messages[last_user_message_idx]['content']},
                    {"type": "image_url", "image_url": {"url":  f"data:image/jpeg;base64,{image}", "detail": self.__detail}}
                ]
            else:
                openai_messages.append({
                    "role": "user",
                    "content": [
                        {"type": "text", "text": vision_hints},
                        {"type": "image_url", "image_url": {"url":  f"data:image/jpeg;base64,{image}", "detail": self.__detail}}
                    ]
                })
        else:
            if len(vision_hints) > 0:
                vision_prompt = f"{self.__vision_prompt}\n{vision_hints}"
            else:
                vision_prompt = self.__vision_prompt
            image_msg_instance = ImageMessage(self.__config, image, vision_prompt, self.__detail, True)
            image_transcription = (self.request_call(image_msg_instance) or "").strip()
            # The vision model intermittently returns whitespace (even on a
            # perfectly legible screenshot). An empty
            # transcription used to fall through silently, the main LLM then
            # replied a bare suppressed 'Vision:' and the player got dead air.
            # Retry once; failing that, inject an explicit could-not-see line
            # so the NPC SAYS something.
            if not image_transcription:
                logger.warning("Vision model returned an empty transcription; retrying once")
                image_transcription = (self.request_call(image_msg_instance) or "").strip()
            if not image_transcription:
                logger.warning("Vision model returned nothing twice - injecting fallback line")
                image_transcription = ("You looked where the player pointed but could not "
                                       "make anything out clearly. Say so.")
            if image_transcription:
                last_punctuation = max(image_transcription.rfind(p) for p in self.__end_of_sentence_chars)
                # filter transcription to full sentences
                filtered = image_transcription if last_punctuation == -1 else image_transcription[:last_punctuation + 1]
                if filtered.strip():
                    image_transcription = filtered

                logger.log(23, f"Image transcription: {image_transcription}")

                # Add the image to the last user message or create a new message if needed
                if last_user_message_idx is not None:
                    openai_messages[last_user_message_idx]['content'] = [
                        {"type": "text", "text": f"{self.SEEING_NOW}*{image_transcription}*\n{openai_messages[last_user_message_idx]['content']}"}
                    ]
                else:
                    openai_messages.append({
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"{self.SEEING_NOW}*{image_transcription}*"}
                        ]
                    })

        return openai_messages
