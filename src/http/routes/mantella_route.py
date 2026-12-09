import asyncio
import json
from typing import Any, Hashable

from fastapi import FastAPI, Request
from src.config.config_loader import ConfigLoader
from src.games.fallout4 import Fallout4
from src.games.gameable import Gameable
from src.games.skyrim import Skyrim
from src.output_manager import ChatManager
from src.llm.llm_client import LLMClient
from src.game_manager import GameStateManager
from src.http.routes.routeable import routeable
from src.http.communication_constants import communication_constants as comm_consts
from src.tts.ttsable import TTSable
from src.tts.xtts import XTTS
from src import utils
from src.config.definitions.game_definitions import GameEnum
from src.config.definitions.tts_definitions import TTSEnum
from src.actions.function_manager import FunctionManager

logger = utils.get_logger()


class mantella_route(routeable):
    """Main route for Mantella conversations

    Args:
        routeable (_type_): _description_
    """
    def __init__(self, config: ConfigLoader, stt_secret_key_file: str, image_secret_key_file: str, function_llm_secret_key_file: str, secret_key_file: str, language_info: dict[Hashable, str], show_debug_messages: bool = False) -> None:
        super().__init__(config, show_debug_messages)
        self.__language_info: dict[Hashable, str] = language_info
        self.__secret_key_file: str = secret_key_file
        self.__function_llm_secret_key_file: str = function_llm_secret_key_file
        self.__stt_secret_key_file: str = stt_secret_key_file
        self.__image_secret_key_file: str = image_secret_key_file
        self.__game: GameStateManager | None = None
        import threading
        self.__setup_lock = threading.Lock()
        # Records every request/response pair for offline replay when
        # MANTELLA_RECORD_WIRE names a file; None otherwise.
        from src.wire_recorder import recorder_from_environment
        self.__wire_recorder = recorder_from_environment()
        # (src/script_watch.py) scripts that have stopped are said to the player from the server's start: a save
        # loaded with them already stopped never sends a request, and the game manager is only built by one
        try:
            from src import script_watch
            script_watch.announce_with(config)
        except Exception as e:
            logger.debug(f"The script watch has no voice: {e}")

        # if not self._can_route_be_used():
        #     error_message = "MantellaSoftware settings faulty. Please check MantellaSoftware's window or log."
        #     logger.error(error_message)

    @utils.time_it
    def _setup_route(self):
        if self.__game:
            self.__game.end_conversation({})

        game: Gameable
        game_enum = self._config.game
        if game_enum.base_game == GameEnum.FALLOUT4:
            game = Fallout4(self._config)
        else:
            game = Skyrim(self._config)

        tts: TTSable
        if self._config.tts_service == TTSEnum.XTTS:
            tts = XTTS(self._config, game)
        elif self._config.tts_service == TTSEnum.CHATTERBOX:
            from src.tts.chatterbox import Chatterbox
            tts = Chatterbox(self._config, game)
        elif self._config.tts_service == TTSEnum.OMNIVOICE:
            from src.tts.omnivoice import Omnivoice
            tts = Omnivoice(self._config, game)
        elif self._config.tts_service == TTSEnum.HIGGS:
            from src.tts.higgs import Higgs
            tts = Higgs(self._config, game)

        # models and their servers are set in data/model_table.json alone (checked at start-up; a save that
        # fails the check since keeps the table as it was), and the clients below are built from it
        from src import model_table
        model_table.apply_to_config(self._config)
        llm_client = LLMClient(self._config, self.__secret_key_file, self.__image_secret_key_file, self.__function_llm_secret_key_file)

        chat_manager = ChatManager(self._config, tts, llm_client)
        self.__game = GameStateManager(game, chat_manager, self._config, self.__language_info, llm_client, self.__stt_secret_key_file, self.__secret_key_file)

    def _can_route_be_used(self) -> bool:
        # the singer channel thread and /mantella can both arrive here on a save load
        # (singer requests and the game's init at once): one setup, never two
        with self.__setup_lock:
            return super()._can_route_be_used()

    def _singer_request(self, request: dict) -> dict:
        """A bar singer message. Mantella is set up on the first request from the game;
        a singer message can come before any conversation (a save loaded with a singer
        on the mic - the requests waited unanswered), so it sets
        Mantella up itself when needed."""
        if not self.__game and not self._can_route_be_used():
            logger.warning(f"Bar singer message dropped - Mantella is not set up (config): {request}")
            return {"ok": False, "error": "Mantella is not set up (config)"}
        if not self.__game:
            logger.warning(f"Bar singer message dropped - Mantella is not set up: {request}")
            return {"ok": False, "error": "Mantella is not set up"}
        return self.__game.singer_event(request)

    @utils.time_it
    def add_route_to_server(self, app: FastAPI):
        @app.post("/subtitle")
        async def subtitle(request: Request):
            """Takes dialogue captured in game, pushed as it is spoken.

            Separate from /mantella deliberately. This is the game's own dialogue
            arriving continuously, not a conversation request, and it must not be
            able to hold up a reply — storing a line can mean a database write, so
            it goes to a worker thread and answers immediately.
            """
            if not self.__game:
                return {"accepted": 0}
            try:
                received = await request.json()
            except Exception:
                return {"accepted": 0}

            records = received.get("lines") if isinstance(received, dict) else received
            if not isinstance(records, list):
                return {"accepted": 0}

            # Anything that is not a record would fault the pipeline on .get(),
            # and one bad element must not cost the rest of the batch.
            records = [r for r in records if isinstance(r, dict)]
            if not records:
                return {"accepted": 0}

            try:
                taken = await asyncio.to_thread(self.__game.ingest_subtitles, records)
            except Exception as e:
                # Capture is never allowed to be the reason the game gets an error.
                logger.warning(f"Could not take in captured dialogue: {e}")
                return {"accepted": 0}
            return {"accepted": taken}

        @app.post("/live")
        async def live(request: Request):
            """(open mic, phase 1) The MantellaGazeVR plugin's picture of the game, four times a second: who is
            near, who can hear the player, who is looked at, the menus open, Mantella's conversation. Only logged
            (src/live_link.py); it answers at once and never holds up a conversation."""
            try:
                # a name saved in an old encoding (an accent, a curly apostrophe) is not clean UTF-8: read
                # strictly, the whole picture was refused for as long as that person stood near
                received = json.loads((await request.body()).decode("utf-8", errors="replace"))
            except Exception:
                return {"ok": False, "error": "malformed body"}
            from src.live_link import live_link
            try:
                answer = {"ok": await asyncio.to_thread(live_link.take, received)}
                order = live_link.take_order() if answer["ok"] else None
                if order:
                    answer["open_mic"] = order          # (phase 3) talk to this one: the plugin tells the game
                return answer
            except Exception as e:
                logger.warning(f"LIVE: a picture from the plugin could not be taken: {e}")
                return {"ok": False}

        @app.post("/live/spoken")
        async def live_spoken(request: Request):
            """A tool on this PC is about to say something through the speakers ({"text": ...}): for half a
            minute the microphone hearing those words is not the player (src/live_link.py)."""
            try:
                received = json.loads(await request.body())
                text = received.get("text") if isinstance(received, dict) else None
            except Exception:
                return {"ok": False, "error": "malformed body"}
            if not isinstance(text, str) or not text.strip():
                return {"ok": False, "error": "no text"}
            from src.live_link import live_link
            live_link.spoken_aloud(text, received.get("seconds"))
            logger.info(f"LIVE: a tool on this PC says aloud: \"{text.strip()[:120]}\" - not the player")
            return {"ok": True}

        @app.post("/mcrelease")
        async def release(request: Request):
            """The game ended a conversation while one of its requests was still open here (the wait for the
            player to speak). The game's connection sends one request at a time, so the end itself waits
            behind that one; this comes on a second connection and closes the conversation now."""
            try:
                received = json.loads(await request.body())
            except Exception:
                return {"ok": False, "error": "malformed body"}
            if not isinstance(received, dict) or not self.__game:
                return {"ok": False}
            return {"ok": await asyncio.to_thread(self.__game.release_conversation, received)}

        # Papyrus keeps one copy of each string whatever its case: the plugin's "singer"
        # arrived as "Singer" (another script's string) and /singer answered 404
        # (VRACollision v7 log) - both spellings are the route
        @app.post("/Singer", include_in_schema=False)
        @app.post("/singer")
        async def singer(request: Request):
            """Bar singer events from the singer plugin (src/bar_singers.py), sent one way
            by VRACollision.PostToMantella. Its own route, like /subtitle: a singer
            message never waits behind a conversation, and can be the first thing the
            game sends after a load, so it sets Mantella up when needed."""
            # every message is logged: they come one way, nobody in game sees a reply
            body = await request.body()
            try:
                received = json.loads(body)
            except Exception:
                # Papyrus cannot escape a string: a settler renamed with a quote or a
                # backslash broke every message about them
                from src.bar_singers import repair_singer_json
                received = repair_singer_json(body)
                if received is None:
                    logger.warning(f"Bar singer message not JSON: {body[:300]!r}")
                    return {"ok": False, "error": "malformed body"}
            if not isinstance(received, dict):
                logger.warning(f"Bar singer message not an object: {body[:300]!r}")
                return {"ok": False, "error": "not an object"}
            logger.log(23, f"Bar singer message: {received}")
            try:
                return await asyncio.to_thread(self._singer_request, received)
            except Exception as e:
                logger.warning(f"Bar singer event failed: {e}")
                return {"ok": False, "error": str(e)}

        @app.post("/mantella")
        async def mantella(request: Request):
            if not await asyncio.to_thread(self._can_route_be_used):
                error_message = "MantellaSoftware settings faulty. Please check MantellaSoftware's window or log."
                logger.error(error_message)
                return self.error_message(error_message)
            if not self.__game:
                error_message = "Game manager setup failed. The Setup page says which setting is missing or wrong."
                logger.error(error_message)
                return self.error_message(error_message)
            reply = {}
            # Both the body parse and the requesttype read used to sit
            # OUTSIDE the try, so a malformed body returned a bare FastAPI
            # 500 instead of the error shape Papyrus knows how to handle -
            # on the one endpoint the mod depends on. The /subtitle handler
            # above always guarded both.
            try:
                received_json: dict[str, Any] | None = await request.json()
            except Exception as e:
                logger.error(f'Malformed request body: {e}')
                return self.error_message('Malformed request body')
            if received_json:
                logger.debug('Processing request...')
                if self._show_debug_messages:
                    logger.log(self._log_level_http_in, json.dumps(received_json, indent=4))
                request_type: str = received_json.get(comm_consts.KEY_REQUESTTYPE, "")
                try:
                    from src import script_watch
                    script_watch.watch.heard()          # the game's scripts run: they have just asked something
                except Exception as e:
                    logger.debug(f"The script watch could not be told of a request: {e}")
                try:
                    match request_type:
                        case comm_consts.KEY_REQUESTTYPE_INIT:
                            # nothing needs to be done for this request aside from self._can_route_be_used() being triggered
                            logger.debug('Mantella settings initialized')
                            reply = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTTYPE_INITCOMPLETED}
                        case comm_consts.KEY_REQUESTTYPE_STARTCONVERSATION:
                            reply = await asyncio.to_thread(self.__game.start_conversation, received_json)
                        case comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION:
                            reply = await asyncio.to_thread(self.__game.continue_conversation, received_json)
                        case comm_consts.KEY_REQUESTTYPE_PLAYERINPUT:
                            reply = await asyncio.to_thread(self.__game.player_input, received_json)
                        case comm_consts.KEY_REQUESTTYPE_ENDCONVERSATION:
                            reply = await asyncio.to_thread(self.__game.end_conversation, received_json)
                        case comm_consts.KEY_REQUESTTYPE_INCOMINGCHECK:
                            reply = await asyncio.to_thread(self.__game.incoming_check, received_json)
                        case comm_consts.KEY_REQUESTTYPE_INCOMINGRINGING:
                            reply = await asyncio.to_thread(self.__game.incoming_ringing, received_json)
                        case comm_consts.KEY_REQUESTTYPE_LOADCHECK:
                            reply = await asyncio.to_thread(self.__game.load_check, received_json)
                        case comm_consts.KEY_REQUESTTYPE_ROLLBACK:
                            reply = await asyncio.to_thread(self.__game.rollback, received_json)
                        case comm_consts.KEY_REQUESTTYPE_ARRIVAL:
                            reply = await asyncio.to_thread(self.__game.arrival, received_json)
                        case _:
                            reply = self.error_message(f"Request type '{request_type}' was not recognized")
                except Exception as e:
                    import traceback
                    logger.error(f"Error handling {request_type}: {e}\n{traceback.format_exc()}")
                    reply = self.error_message(f"Internal error: {e}")
            else:
                # Parsed, but empty or not an object: the game sent "{}" or
                # "null". Seen once right after a reply carrying an equip
                # action; the next request was fine.
                # Logged so the next one can be tied to what preceded it.
                logger.warning(f"Request body parsed to {type(received_json).__name__} "
                               f"{received_json!r} - nothing to route")
                reply = self.error_message(f"Request did not contain properly formatted json!")

            if (isinstance(received_json, dict) and isinstance(reply, dict)
                    and comm_consts.KEY_CONV_SERIAL in received_json):
                reply[comm_consts.KEY_CONV_SERIAL] = received_json[comm_consts.KEY_CONV_SERIAL]
            if self._show_debug_messages:
                logger.log(self._log_level_http_out, json.dumps(reply, indent=4))
            # Every exchange in one place, so a session can be replayed
            # offline later. Off unless MANTELLA_RECORD_WIRE is set, and it
            # swallows its own errors - see src/wire_recorder.py.
            if self.__wire_recorder:
                self.__wire_recorder.record(received_json, reply)
            return reply
