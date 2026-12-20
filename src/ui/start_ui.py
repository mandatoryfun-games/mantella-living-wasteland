from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
import webbrowser
import gradio as gr
from src.config.config_loader import ConfigLoader
from src.http.routes.routeable import routeable
from src.ui.settings_ui_constructor import SettingsUIConstructor
from src.ui.settlement_board import create_settlement_board
from src.ui.nav import nav_block, with_nav, NAV_CSS, PAGE_CSS, PAGE_HEAD
import src.utils as utils

logger = utils.get_logger()


class StartUI(routeable):
    BANNER = "docs/_static/img/mantella_banner.png"
    def __init__(self, config: ConfigLoader, start_problems: list[str] | None = None) -> None:
        super().__init__(config, False)
        # what stopped the game being answered at this start; shown on the Setup page
        self.__start_problems = list(start_problems or [])
        self.__constructor = SettingsUIConstructor()

    def create_main_block(self) -> gr.Blocks:
        with gr.Blocks(title="Settings - Mantella", fill_height=True, analytics_enabled=False, theme= self.__get_theme(),
                       css=self.__load_css() + PAGE_CSS + NAV_CSS, head=PAGE_HEAD) as main_block:
            # The companion pages, prominent at the TOP: the same header every page has
            # (src/ui/nav.py), opened in this tab.
            nav_block("/ui")
            gr.Markdown("# Settings\nEvery setting, by tab. A setting is saved as soon as you change it; "
                        "the ? beside it says what it does.")
            # with gr.Tab("Settings") as tabs:
            settings_page = self.__generate_settings_page()
            # The boxes are built once, at server start. A setting changed elsewhere since (the Setup page)
            # was shown at its old value, and opening this page then stored the old value again: every box
            # takes its setting's value as it is now each time the page opens.
            boxes = self.__refreshed_boxes()
            if len(boxes) > 1:
                main_block.load(self.current_setting_values, outputs=list(boxes.values()))
            # with gr.Tab("Chat with NPCs", interactive=False):
            #     self.__generate_chat_page()
            # with gr.Tab("NPC editor", interactive=False):
            #     self.__generate_character_editor_page()

            with gr.Row(elem_classes="custom-footer"):
                gr.HTML("""
                    <div class="custom-footer">
                        <a href="https://art-from-the-machine.github.io/Mantella/" target="_blank">Mantella Installation Guide</a>
                    </div>
                """)
        return main_block

    def current_setting_values(self) -> list:
        """Each setting's value as it is now, in the order of the settings page's boxes."""
        return [setting.value for setting in self.__refreshed_boxes()]

    def __refreshed_boxes(self) -> dict:
        # not the model lists: theirs is a list fetched from the service, with its own Update button
        return {setting: box for setting, box in self.__constructor.config_value_to_ui_element.items()
                if setting.identifier not in ("model", "vision_model", "function_llm")}

    def __generate_settings_page(self) -> gr.Column:
        # On FO4VR, hide the settings that do not apply to this modlist -
        # Skyrim paths, dead TTS/STT backends, narrator plumbing. UI-only:
        # hidden values keep their place in config.ini.
        from src.config.definitions.game_definitions import GameEnum
        if self._config.game == GameEnum.FALLOUT4_VR:
            from src.ui.fo4vr_ui_filter import apply_fo4vr_filter
            apply_fo4vr_filter(self._config.definitions)
        # with gr.Column() as settings:
        for cf in self._config.definitions.base_groups:
            if not cf.is_hidden:
                with gr.Tab(cf.name):
                    cf.accept_visitor(self.__constructor)
        return None #settings
    
    def __generate_chat_page(self):
        return gr.Column()
    
    def __generate_character_editor_page(self):
        return gr.Column() 

    def __get_theme(self):
        # the shared look of every page (src/ui/nav.py)
        from src.ui.nav import page_theme
        return page_theme()

    
    def add_route_to_server(self, app: FastAPI):
        @app.get("/favicon.ico")
        async def favicon():
            return FileResponse("Mantella.ico")

        from src.ui.nav import set_nav_folder
        set_nav_folder(self._config.save_folder)
        # the voices built from the player's game are kept with the settings (src/game_voices.py)
        from src import game_voices
        game_voices.use_folder(self._config.save_folder)

        # Setup: what a new install still needs, and the boxes to supply it. Plain functions, not
        # coroutines: a check waits on the voice server and must not hold up the game's requests.
        @app.get("/setup")
        def setup(message: str = "", fault: str = ""):
            from fastapi.responses import HTMLResponse
            from src import setup_checks
            from src.ui.setup_page import build_setup_html
            checks = setup_checks.run(self._config, start_problems=self.__start_problems)
            return HTMLResponse(with_nav(build_setup_html(
                checks, game_folder=setup_checks.folder_in_use(self._config, setup_checks.GAME_FOLDER)[0],
                mod_folder=setup_checks.folder_in_use(self._config, setup_checks.MOD_FOLDER)[0],
                voice_address=setup_checks.value_of(self._config, setup_checks.VOICE_ADDRESS),
                message=message[:300], fault=fault[:600]), "/setup"))

        def _setup_result(fault: str, done: str):
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            query = f"fault={quote(fault)}" if fault else f"message={quote(done)}"
            return RedirectResponse(f"/setup?{query}", status_code=303)

        @app.post("/setup/game")
        def setup_game(folder: str = Form("")):
            from src import setup_checks
            fault = setup_checks.set_folder(self._config, setup_checks.GAME_FOLDER, folder)
            logger.info(f"setup: game folder {'refused: ' + fault if fault else 'saved'}")
            return _setup_result(fault, "Game folder saved.")

        @app.post("/setup/mod")
        def setup_mod(folder: str = Form("")):
            from src import setup_checks
            fault = setup_checks.set_folder(self._config, setup_checks.MOD_FOLDER, folder)
            logger.info(f"setup: mod folder {'refused: ' + fault if fault else 'saved'}")
            return _setup_result(fault, "Mod folder saved.")

        @app.post("/setup/voice")
        def setup_voice(address: str = Form("")):
            from src import setup_checks
            fault = setup_checks.set_voice_address(self._config, address)
            logger.info(f"setup: voice server address {'refused' if fault else 'saved'}")
            return _setup_result(fault, "Voice server address saved.")

        @app.post("/setup/voices")
        def setup_voices():
            # the voices from the player's own game, built in the background (src/game_voices.py)
            from src import setup_checks
            started = setup_checks.start_voices(self._config)
            fault = started if isinstance(started, str) else ""
            logger.info(f"setup: voices from the game {'not started: ' + fault if fault else 'started'}")
            return _setup_result(fault, "Building the voices from your game: about twenty minutes. The Voices line "
                                        "follows it by itself; you can carry on with the rest meanwhile.")

        @app.post("/setup/key")
        def setup_key(key: str = Form("")):
            # the key goes to its file and nowhere else: not into the log, not back to the page
            from src import setup_checks
            fault = setup_checks.save_key(key, folder=self._config.save_folder)
            logger.info(f"setup: key {'refused' if fault else 'saved'}")
            if not fault:
                # each model's context length comes with OpenRouter's model list: a start without a key
                # left it unfetched, so it is fetched now (in the background: the page does not wait)
                def fetch_model_list():
                    try:
                        from src import model_table
                        if model_table.uses_service("openrouter"):
                            from src.llm.client_base import ClientBase
                            ClientBase.get_model_list("OpenRouter", "GPT_SECRET_KEY.txt")
                    except Exception as e:
                        logger.warning(f"setup: the model list was not fetched: {e}")
                import threading
                threading.Thread(target=fetch_model_list, daemon=True, name="model_list").start()
            return _setup_result(fault, "Key saved. It is used from the next conversation.")

        # Models: the model table, edited on a page instead of by hand (src/ui/models_page.py)
        @app.get("/models")
        def models(saved: int = 0):
            from fastapi.responses import HTMLResponse
            from src import model_table
            from src.ui.models_page import build_models_html
            table = model_table.raw()
            problems = model_table.check() if not saved else []
            return HTMLResponse(with_nav(build_models_html(table, problems=problems, saved=bool(saved)), "/models"))

        @app.post("/models")
        async def models_save(request: Request):
            from fastapi.responses import HTMLResponse, RedirectResponse
            from src import model_table
            from src.ui.models_page import build_models_html, table_from_form
            form = {k: str(v) for k, v in (await request.form()).items()}
            table, shown, faults = table_from_form(form, existing=model_table.raw())
            faults = faults or model_table.save(table)
            if faults:
                # as typed, with what is wrong: nothing was stored
                logger.info(f"models: not saved, {len(faults)} problem(s)")
                return HTMLResponse(with_nav(build_models_html(shown, problems=faults), "/models"), status_code=400)
            logger.info("models: table saved")
            return RedirectResponse("/models?saved=1", status_code=303)

        # Characters: the player's own changes to named characters (src/character_store.py)
        def _characters_game() -> str:
            return "Fallout4" if "fallout" in str(self._config.game).lower() else "Skyrim"

        def _voice_groups():
            """The voices a character can be given, as a page shows them: the player's own by the name they
            gave, then the settler voices, then the rest of what the voice server holds."""
            from src import settler_voices, voice_library
            from src.tts.omnivoice import Omnivoice
            own = [(v["stem"], v["name"]) for v in voice_library.listing(self._config.save_folder)]
            settlers = [(v, v) for g in ("female", "male") for v in settler_voices.SETTLER_VOICES[g]]
            taken = {name for name, _ in own + settlers}
            rest = [(n, n) for n in sorted(Omnivoice._load_manifest()) if n not in taken]
            return [("Voices you made", own), ("Settler voices", settlers), ("Other characters' voices", rest)]

        def _shown_world(sent: str = "") -> str:
            """The playthrough a page shows; sent: the one a form was opened for, which it is saved to."""
            from src import worlds
            from src.ui.viewed_world import viewed
            folder, sent = self._config.save_folder, worlds.clean(sent)
            return sent if sent and sent in dict(worlds.played(folder)) else viewed(folder)

        def _characters_stored(world: str) -> None:
            """The running game uses what was just saved or undone."""
            from src.games.gameable import get_active_game
            game = get_active_game()
            if game:
                try:
                    game.character_changes_stored(world)
                except Exception as e:
                    logger.warning(f"characters: stored, not applied to the running game: {e}")

        def _stored_character(name: str, base_id: str = "", world: str = ""):
            from src import character_store
            wanted = name.strip().lower()
            matches = [e for e in character_store.load(self._config.save_folder, _characters_game(), _shown_world(world))
                       if str(e.get("name", "")).strip().lower() == wanted]
            for entry in matches:
                if str(entry.get("base_id", "")).strip().lower() == base_id.strip().lower():
                    return entry
            return matches[0] if matches and not base_id else None

        def _characters_page(chosen=None, message="", fault="", voice="", status_code=200):
            from fastapi.responses import HTMLResponse
            from src import character_store, worlds
            from src.games.gameable import get_active_game
            from src.ui import character_sheet
            from src.ui.characters_page import build_characters_html
            from src.ui.nav import world_label
            world, game = _shown_world(), get_active_game()
            known = dict(worlds.played(self._config.save_folder))
            entries = character_store.load(self._config.save_folder, _characters_game(), world)
            return HTMLResponse(with_nav(build_characters_html(
                entries, names=character_sheet.names(_characters_game()), chosen=chosen, voices=_voice_groups(),
                message=message, fault=fault, live=game is not None and game.characters_world == world, voice=voice,
                world=world if world in known else "",
                playthrough=world_label(world, known[world]) if world in known else ""), "/characters"),
                status_code=status_code)

        def _chosen_character(name: str, voice: str = ""):
            """The character as the form shows them: the voice and background they have now. None for a name
            nobody has."""
            from src import character_store
            from src.ui import character_sheet
            stored = _stored_character(name)
            found = character_sheet.find(_characters_game(), name)
            if found is None and stored is None:
                return None
            shown_name = found[0] if found else stored["name"]
            stored = stored or {}
            from src.tts.omnivoice import Omnivoice
            own_voice = character_sheet.own_voice(_characters_game(), shown_name, Omnivoice._load_manifest())
            return {"name": shown_name, "base_id": stored.get("base_id", ""),
                    "voice": voice or stored.get(character_store.VOICE, ""),
                    "bio": stored.get("bio") or (found[1] if found else ""),
                    "changed": bool(stored), "own_voice": own_voice}

        @app.get("/characters")
        def characters(name: str = "", saved: str = "", removed: str = "", voice: str = ""):
            message = (f"{saved} saved." if saved else
                       (f"{removed} is as they ship again." if removed else ""))
            name, voice = " ".join(name.split()), voice.strip()
            if not name:
                return _characters_page(message=message[:200], voice=voice)
            chosen = _chosen_character(name, voice)
            if chosen is None:
                return _characters_page(fault=f"There is no character called {name[:80]}. Pick one from the list.",
                                        voice=voice, status_code=404)
            return _characters_page(chosen=chosen, message=message[:200])

        @app.post("/characters/save")
        async def characters_save(request: Request):
            import asyncio
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            from src import character_store
            from src.ui import character_sheet
            from src.ui.characters_page import entry_from_form, is_a_change
            form = {k: str(v) for k, v in (await request.form()).items()}
            world = _shown_world(form.get("world", ""))
            name = " ".join(form.get("name", "").split())
            found = await asyncio.to_thread(character_sheet.find, _characters_game(), name)
            existing = _stored_character(name, form.get("base_id", ""), world)
            if not name or (found is None and existing is None):
                return await asyncio.to_thread(_characters_page, None, "", "Pick a character first.", "", 400)
            entry = entry_from_form(dict(form, name=found[0] if found else name), existing=existing,
                                    shipped_bio=found[1] if found else "")
            if not is_a_change(entry):
                # everything is as they ship: nothing is kept for them
                character_store.remove(self._config.save_folder, _characters_game(), entry["name"],
                                       entry.get("base_id", ""), world=world)
                await asyncio.to_thread(_characters_stored, world)
                return RedirectResponse(f"/characters?removed={quote(entry['name'])}", status_code=303)
            entry = character_store.upsert(self._config.save_folder, _characters_game(), entry, replace=True,
                                           world=world)
            await asyncio.to_thread(_characters_stored, world)
            logger.info(f"characters: saved {entry['name']} in playthrough {world}")
            return RedirectResponse(f"/characters?saved={quote(entry['name'])}", status_code=303)

        @app.post("/characters/remove")
        def characters_remove(name: str = Form(""), base_id: str = Form(""), world: str = Form("")):
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            from src import character_store
            world = _shown_world(world)
            character_store.remove(self._config.save_folder, _characters_game(), name, base_id, world=world)
            _characters_stored(world)
            logger.info(f"characters: removed the change to {name}")
            return RedirectResponse(f"/characters?removed={quote(name)}", status_code=303)

        # Voices: hear any voice, add your own, choose what new settlers are given (src/ui/voices_page.py)
        def _voices_page(message="", fault="", typed=None, status_code=200):
            from fastapi.responses import HTMLResponse
            from src import settler_voices, voice_library
            from src.tts.omnivoice import Omnivoice
            from src.ui.viewed_world import viewed
            from src.ui.settler_roster import world_of_key
            from src.ui.voices_page import build_voices_html
            import json as _json, os as _os
            folder = self._config.save_folder
            own = voice_library.listing(folder)
            off = settler_voices.switched_off()
            pool = {g: [(v, v not in off) for v in settler_voices.SETTLER_VOICES[g]] for g in ("female", "male")}
            taken = {v for g in pool.values() for v, _ in g} | {v["stem"] for v in own}
            others = sorted(n for n in Omnivoice._load_manifest() if n not in taken)
            # how many settlers of the playthrough shown have each voice
            used: dict[str, int] = {}
            try:
                registry = _json.loads(open(_os.path.join(folder, "generic_npc_registry.json"), encoding="utf-8").read())
                shown = viewed(folder)
                for key, entry in registry.items():
                    voice = str((entry or {}).get("voice_model") or "").lower()
                    if voice and world_of_key(key) == shown:
                        used[voice] = used.get(voice, 0) + 1
            except (OSError, ValueError, AttributeError):
                pass
            # and the named characters the player gave each voice to (src/character_store.py)
            from src import character_store
            given: dict[str, list] = {}
            for entry in character_store.load(folder, _characters_game(), viewed(folder)):
                voice = str(entry.get(character_store.VOICE) or "").lower()
                if voice:
                    given.setdefault(voice, []).append(entry.get("name", ""))
            return HTMLResponse(with_nav(build_voices_html(own, pool, others, used=used, message=message, fault=fault,
                                                           typed=typed, given=given,
                                                           server=getattr(self._config, "omnivoice_url", "")),
                                         "/voices"), status_code=status_code)

        @app.get("/voices")
        def voices(added: str = "", removed: str = "", fault: str = ""):
            message = (f"{added} is ready. Press Play beside it under Your voices to hear it." if added
                       else (f"{removed} removed." if removed else ""))
            return _voices_page(message=message[:200], fault=fault[:300])

        @app.post("/voices/add")
        async def voices_add(name: str = Form(""), gender: str = Form(""), new_settlers: str = Form(""),
                             clip: UploadFile | None = File(None)):
            import asyncio
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            from src import voice_library
            from src.tts import omnivoice
            data = await clip.read(voice_library.MAX_UPLOAD_BYTES + 1) if clip is not None else b""
            # decoding a clip takes a moment: off the server's own thread, the game is answered meanwhile
            stem, fault = await asyncio.to_thread(voice_library.add, name, gender, data, bool(new_settlers),
                                                  self._config.save_folder)
            if fault:
                return await asyncio.to_thread(_voices_page, "", fault,
                                               {"name": name, "gender": gender, "new_settlers": bool(new_settlers)}, 400)
            omnivoice.add_sample_dir(voice_library.clips_folder(self._config.save_folder))
            return RedirectResponse(f"/voices?added={quote(' '.join(name.split()))}", status_code=303)

        @app.post("/voices/remove")
        def voices_remove(voice: str = Form("")):
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            from src import voice_library
            names = {v["stem"]: v["name"] for v in voice_library.listing(self._config.save_folder)}
            done = voice_library.remove(voice, self._config.save_folder)
            logger.info(f"voices: {voice} {'removed' if done else 'not removed'}")
            return RedirectResponse(f"/voices?removed={quote(names.get(voice, voice))}" if done else "/voices", status_code=303)

        @app.post("/voices/settlers")
        def voices_settlers(voice: str = Form(""), on: str = Form("1")):
            from fastapi.responses import RedirectResponse
            from src import voice_library
            voice_library.set_new_settlers(voice, on == "1", self._config.save_folder)
            return RedirectResponse("/voices#own", status_code=303)

        @app.post("/voices/pool")
        def voices_pool(voice: str = Form(""), on: str = Form("1")):
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            from src import settler_voices
            fault = settler_voices.set_off(voice, on != "1")
            return RedirectResponse(f"/voices?fault={quote(fault)}" if fault else "/voices#pool", status_code=303)

        @app.get("/voices/say")
        def voices_say(voice: str = "", text: str = ""):
            # one line in one voice, asked of the voice server; a plain function, it waits on that server
            from fastapi.responses import JSONResponse, Response
            from src import voice_library, voice_preview
            from src.tts import omnivoice
            stem = voice.strip().lower()
            sample = None
            if stem.startswith(voice_library.PREFIX):
                clip = voice_library.clips_folder(self._config.save_folder) / f"{stem}.wav"
                if not clip.is_file():
                    return JSONResponse({"fault": "That voice's clip is not on this PC any more."}, status_code=404)
                sample = clip
            wav, fault = voice_preview.speak(getattr(self._config, "omnivoice_url", ""), stem, text, sample)
            if wav is None and sample is None and omnivoice.local_sample(stem) is not None:
                # a voice built on this PC that the server does not hold (a singer's): sent with the line
                wav, fault = voice_preview.speak(getattr(self._config, "omnivoice_url", ""), stem, text,
                                                 omnivoice.local_sample(stem))
            if wav is None:
                return JSONResponse({"fault": fault}, status_code=502)
            return Response(content=wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})

        @app.get("/roster")
        async def roster():
            # Read fresh from disk each request: the registry file is written
            # by the game side whenever a sighting changes, and re-reading it
            # here keeps the UI process decoupled from the game process state.
            from fastapi.responses import HTMLResponse
            from src.ui.settler_roster import build_roster_html
            # identity_from_dict drops unknown fields, so a registry written
            # by a newer branch renders instead of blanking the whole page.
            from src.generic_npc_registry import identity_from_dict
            import json as _json, os as _os
            from src.ui.settler_roster import world_of_key
            from src.ui.viewed_world import viewed
            entries = []
            path = _os.path.join(self._config.save_folder, "generic_npc_registry.json")
            raw = {}
            try:
                raw = _json.loads(open(path, encoding="utf-8").read())
            except FileNotFoundError:
                pass
            except Exception as e:
                logger.warning(f"roster: could not read registry: {e}")
            # the playthrough the pages are showing; each entry is linked by its registry key
            shown = viewed(self._config.save_folder)
            for key, d in raw.items():
                if world_of_key(key) != shown:
                    continue
                try:
                    ident = identity_from_dict(d)
                except Exception:
                    continue
                ident.ref_id = key
                entries.append(ident)
            # Voice dropdowns: the settler voices are the rand_* names of the
            # OmniVoice reference manifest (the same pool the game process
            # assigns from). Edits are queued in an override file for the
            # game process - see GenericNPCRegistry.apply_voice_overrides.
            from src.generic_npc_registry import read_voice_overrides
            voice_pool = None
            try:
                from src.games.fallout4 import Fallout4
                from src.tts.omnivoice import Omnivoice
                # never every named character's voice: the manifest names them all
                pool = Fallout4.build_voice_pool(sorted(Omnivoice._load_manifest()), every_speaker_fallback=False)
                voice_pool = {k: v for k, v in pool.items() if not k.endswith("_child")}
                if not (voice_pool["male"] or voice_pool["female"]):
                    voice_pool = None
            except Exception as e:
                logger.warning(f"roster: no voice pool for the dropdowns: {e}")
            pending = read_voice_overrides(path)
            return HTMLResponse(with_nav(build_roster_html(entries, voice_pool=voice_pool, pending=pending), "/roster"))

        def _settler_entry(ref_id: str):
            from src.generic_npc_registry import identity_from_dict
            import json as _json, os as _os
            path = _os.path.join(self._config.save_folder, "generic_npc_registry.json")
            try:
                raw = _json.loads(open(path, encoding="utf-8").read())
            except Exception:
                return None
            data = raw.get(ref_id)
            return identity_from_dict(data) if isinstance(data, dict) else None

        @app.get("/roster/settler/{ref_id}")
        async def roster_settler(ref_id: str, saved: int = 0):
            # one settler: bio and generated profile, editable - src/settler_texts.py
            from fastapi.responses import HTMLResponse
            from src.ui.settler_roster import build_settler_html
            from src import settler_texts
            entry = _settler_entry(ref_id)
            if entry is None:
                return HTMLResponse("<p>No such settler. <a href='/roster'>Back</a></p>", status_code=404)
            texts = settler_texts.get(settler_texts.db_path_for(self._config.save_folder), ref_id)
            return HTMLResponse(with_nav(build_settler_html(entry, texts, saved=bool(saved)), "/roster"))

        @app.post("/roster/settler/{ref_id}")
        async def roster_settler_save(ref_id: str, bio: str = Form(""), profile: str = Form(""),
                                      reset_bio: str = Form("")):
            from fastapi.responses import HTMLResponse, RedirectResponse
            from src import settler_texts
            entry = _settler_entry(ref_id)
            if entry is None:
                return HTMLResponse("<p>No such settler. <a href='/roster'>Back</a></p>", status_code=404)
            db = settler_texts.db_path_for(self._config.save_folder)
            # the box holds the bio as it is now: unchanged (or reset) = the original template bio
            same = " ".join(bio.split()) == " ".join((entry.bio or "").split())
            settler_texts.set_bio(db, ref_id, "" if (reset_bio or same) else bio, by="ui")
            settler_texts.set_profile(db, ref_id, profile, by="ui")
            logger.info(f"roster: saved bio/profile for {ref_id}")
            return RedirectResponse(f"/roster/settler/{ref_id}?saved=1", status_code=303)

        @app.post("/roster/voice")
        async def roster_voice(request: Request, ref_id: str = Form(...), voice: str = Form(...)):
            from fastapi.responses import JSONResponse, RedirectResponse
            from src.generic_npc_registry import write_voice_override
            import os as _os
            path = _os.path.join(self._config.save_folder, "generic_npc_registry.json")
            ref_id, voice = ref_id.strip(), voice.strip()
            write_voice_override(path, ref_id, voice)
            logger.info(f"roster: queued voice {voice} for {ref_id}")
            # The page saves in the background (fetch, Accept: json) and
            # updates its own row; a plain form submit gets the redirect.
            if "application/json" in request.headers.get("accept", ""):
                return JSONResponse({"ok": True, "ref_id": ref_id, "voice": voice})
            return RedirectResponse("/roster", status_code=303)

        def _singers_root():
            from src.singer_packs import default_root
            import pathlib as _pathlib
            return _pathlib.Path(default_root())

        def _singers_page(message="", fault="", typed=None, status_code=200):
            # Read fresh from disk each request: the packs are files the builder and the game read,
            # singers_state.json is written by the game side.
            from fastapi.responses import HTMLResponse
            from src import singer_builds, singer_maker, singer_tools
            from src.ui.singers_page import build_singers_html
            from src.bar_singers import describe_stage
            from src.ui.viewed_world import viewed
            import pathlib as _pathlib
            root = _singers_root()
            state = _pathlib.Path(self._config.save_folder) / "singers_state.json"
            return HTMLResponse(with_nav(build_singers_html(
                root, state, describe_stage(), world=viewed(self._config.save_folder),
                builds=singer_builds.builds_for(root).status(),
                tools=singer_tools.installer_for(self._config.save_folder, root).status(),
                removed=singer_maker.removed(root), message=message, fault=fault, typed=typed), "/singers"),
                status_code=status_code)

        def _singers_done(message="", fault="", at=""):
            from fastapi.responses import RedirectResponse
            from urllib.parse import quote
            query = f"fault={quote(fault[:500])}" if fault else f"message={quote(message[:300])}"
            return RedirectResponse(f"/singers?{query}{'#singer-' + at if at else ''}", status_code=303)

        async def _uploads(files) -> list:
            """(file name, bytes) of each file sent; a browser sends one empty part when none was picked."""
            from src import singer_maker
            out = []
            for f in files or []:
                name = getattr(f, "filename", "") or ""
                if name:
                    out.append((name, await f.read(singer_maker.MAX_UPLOAD_BYTES + 1)))
            return out

        @app.get("/singers")
        def singers(message: str = "", fault: str = ""):
            return _singers_page(message=message[:300], fault=fault[:500])

        @app.get("/singers/status")
        def singers_status():
            # what the page asks every few seconds while something is being built or installed
            from fastapi.responses import JSONResponse
            from src import singer_builds, singer_tools
            root = _singers_root()
            return JSONResponse({"builds": singer_builds.builds_for(root).status(),
                                 "tools": singer_tools.installer_for(self._config.save_folder, root).status()})

        @app.post("/singers/new")
        async def singers_new(stage_name: str = Form(""), gender: str = Form(""), voice: UploadFile | None = File(None),
                              songs: list[UploadFile] = File(default=[])):
            import asyncio
            from src import singer_builds, singer_maker, singer_tools
            root = _singers_root()
            voice_file, song_files = await _uploads([voice] if voice is not None else []), await _uploads(songs)
            typed = {"stage_name": stage_name, "gender": gender}
            if not voice_file:
                return await asyncio.to_thread(_singers_page, "", "Choose a recording of them talking.", typed, 400)
            if not song_files:
                return await asyncio.to_thread(_singers_page, "", "Choose at least one song.", typed, 400)

            def make():
                pid, fault = singer_maker.new_singer(root, stage_name, gender)
                if fault:
                    return "", fault, []
                fault = singer_maker.set_voice(root, pid, voice_file[0][1], voice_file[0][0])
                if fault:
                    singer_maker.remove_singer(root, pid)        # nothing half-made is left as a singer
                    return "", fault, []
                refused = [f for f in (singer_maker.add_song(root, pid, data, name)[1] for name, data in song_files) if f]
                if len(refused) == len(song_files):
                    singer_maker.remove_singer(root, pid)
                    return "", "None of the songs could be used. " + " ".join(refused[:3]), []
                return pid, "", refused
            pid, fault, refused = await asyncio.to_thread(make)
            if fault:
                return await asyncio.to_thread(_singers_page, "", fault, typed, 400)
            name = " ".join(stage_name.split())
            if singer_tools.separator_python(self._config.save_folder, root):
                singer_builds.builds_for(root).request(pid)
                said = f"{name} is made. Their songs are being built now."
            else:
                said = f"{name} is made. Install the singer tools at the top of the page, then build their songs."
            if refused:
                said += " Not used: " + " ".join(refused[:3])
            logger.info(f"singers: made {pid}")
            return _singers_done(said, at=pid)

        @app.post("/singers/songs")
        async def singers_songs(folder: str = Form(""), songs: list[UploadFile] = File(default=[])):
            import asyncio
            from src import singer_maker
            root, files = _singers_root(), await _uploads(songs)
            if not files:
                return _singers_done(fault="Choose at least one song.", at=folder)
            results = await asyncio.to_thread(lambda: [singer_maker.add_song(root, folder, data, name) for name, data in files])
            added, refused = [n for n, f in results if not f], [f for _, f in results if f]
            if not added:
                return _singers_done(fault=" ".join(refused[:3]), at=folder)
            said = f"{len(added)} song{'s' if len(added) != 1 else ''} added. Press Build to make them ready."
            return _singers_done(said + (" Not used: " + " ".join(refused[:3]) if refused else ""), at=folder)

        @app.post("/singers/voice")
        async def singers_voice(folder: str = Form(""), voice: UploadFile | None = File(None)):
            import asyncio
            from src import singer_maker
            files = await _uploads([voice] if voice is not None else [])
            if not files:
                return _singers_done(fault="Choose a recording of them talking.", at=folder)
            fault = await asyncio.to_thread(singer_maker.set_voice, _singers_root(), folder, files[0][1], files[0][0])
            return _singers_done("The new recording is in. Build to use it.", fault, at=folder)

        @app.post("/singers/build")
        def singers_build(folder: str = Form("")):
            from src import singer_builds
            fault = singer_builds.builds_for(_singers_root()).request(folder)
            return _singers_done("The build has started.", fault, at=folder)

        @app.post("/singers/stop")
        def singers_stop(folder: str = Form("")):
            from src import singer_builds
            singer_builds.builds_for(_singers_root()).stop(folder)
            return _singers_done("The build stops after the song it is on. What is built stays built.", at=folder)

        @app.post("/singers/back")
        def singers_back(folder: str = Form("")):
            from src import singer_maker, singer_packs
            root = _singers_root()
            done = singer_maker._pack(root, folder) is not None and singer_packs.go_back(root / folder)
            return _singers_done("The songs are as they were before the last build." if done else "",
                                 "" if done else "There is no earlier list of songs to go back to.", at=folder)

        @app.post("/singers/song/remove")
        def singers_song_remove(folder: str = Form(""), file: str = Form("")):
            from src import singer_maker
            done = singer_maker.remove_song(_singers_root(), folder, file)
            return _singers_done(f"{file} is taken out. It can be put back from Removed." if done else "",
                                 "" if done else "That song is not there.", at=folder)

        @app.post("/singers/remove")
        def singers_remove(folder: str = Form("")):
            from src import singer_builds, singer_maker
            root = _singers_root()
            singer_builds.builds_for(root).stop(folder)
            done = singer_maker.remove_singer(root, folder)
            return _singers_done("The singer is removed. They can be put back from Removed." if done else "",
                                 "" if done else "There is no such singer.")

        @app.post("/singers/putback")
        def singers_putback(kept_as: str = Form("")):
            from src import singer_maker
            return _singers_done("Put back.", singer_maker.put_back(_singers_root(), kept_as))

        @app.post("/singers/tools/install")
        def singers_tools_install():
            from src import singer_tools
            fault = singer_tools.installer_for(self._config.save_folder, _singers_root()).start()
            return _singers_done("The install has started. This page shows how it is going.", fault)

        @app.post("/singers/act")
        async def singers_act(request: Request, folder: str = Form(...), stage_name: str = Form(""),
                              act: str = Form("")):
            # The stage name and act line of one pack, into its singer.json (src/ui/singers_page.py
            # save_act). The game side notices the file changed and rewrites the holder's bio.
            from fastapi.responses import JSONResponse, RedirectResponse
            from src.ui.singers_page import save_act
            from src.singer_packs import default_root
            from src.bar_singers import act_line
            import pathlib as _pathlib, json as _json
            root = _pathlib.Path(default_root())
            ok, message = save_act(root, folder, stage_name, act)
            logger.info(f"singers: {folder}: {message}")
            if "application/json" in request.headers.get("accept", ""):
                reply = {"ok": ok, "message": message}
                if ok:
                    meta = _json.loads((root / folder / "singer.json").read_text(encoding="utf-8"))
                    reply.update(stage_name=meta["stage_name"],
                                 preview=act_line("Colleen Pryce", meta["stage_name"], str(meta.get("gender", "")),
                                                  meta.get("act", "")))
                return JSONResponse(reply, status_code=200 if ok else 400)
            return RedirectResponse("/singers", status_code=303)

        @app.post("/singers/title")
        async def singers_title(request: Request, folder: str = Form(...), source: str = Form(...),
                                title: str = Form("")):
            # One song's title, into the pack's _built/songs.json (src/ui/singers_page.py save_title).
            # The server reads that file each time it picks a song: the new title is used from the next one.
            from fastapi.responses import JSONResponse, RedirectResponse
            from src.ui.singers_page import save_title
            from src.singer_packs import default_root
            import pathlib as _pathlib
            ok, message = save_title(_pathlib.Path(default_root()), folder, source, title)
            logger.info(f"singers: {folder}: title of {source}: {message}")
            if "application/json" in request.headers.get("accept", ""):
                reply = {"ok": ok, "message": message}
                if ok:
                    reply["title"] = " ".join(title.split())
                return JSONResponse(reply, status_code=200 if ok else 400)
            return RedirectResponse("/singers", status_code=303)

        @app.get("/contacts")
        async def contacts():
            # Read fresh from disk each request: the game process rewrites
            # the book whenever a contact is captured or sighted, and this
            # process must never hold a copy of its own. The path is the
            # book's real home beside the save - the same one the game
            # process writes - without triggering the legacy migration,
            # which is the game process's job.
            from fastapi.responses import HTMLResponse
            from src.ui.radio_contacts_page import build_contacts_html
            from src.radio_operator import RadioOperator
            from src import worlds
            from src.ui.viewed_world import viewed
            import json as _json, os as _os
            book = {}
            world = viewed(self._config.save_folder)
            path = worlds.scoped_path(_os.path.join(self._config.save_folder, "radio_contacts.json"), world)
            try:
                book = _json.loads(open(path, encoding="utf-8").read())
            except FileNotFoundError:
                pass
            except Exception as e:
                logger.warning(f"contacts: could not read the contact book: {e}")
            from src.incoming_calls import load_blocked
            return HTMLResponse(with_nav(build_contacts_html(
                book, greeting=RadioOperator.GREETING,
                max_attempts=RadioOperator.MAX_ATTEMPTS,
                blocked=load_blocked(self._config.save_folder, world)), "/contacts"))

        @app.post("/contacts/block")
        async def contacts_block(name: str = Form(...), blocked: str = Form("1")):
            # Its own file beside the book (src/incoming_calls.py BLOCKED_FILE): the game process
            # reads it at every call check, so no restart and no shared in-memory state.
            from fastapi.responses import RedirectResponse
            from src.incoming_calls import set_blocked
            from src.ui.viewed_world import viewed
            on = blocked == "1"
            try:
                set_blocked(self._config.save_folder, name, on, viewed(self._config.save_folder))
                logger.info(f"contacts: {name} {'blocked' if on else 'unblocked'}")
            except OSError as e:
                logger.warning(f"contacts: could not save the block list: {e}")
            return RedirectResponse("/contacts", status_code=303)

        @app.get("/cheatsheet")
        async def cheatsheet():
            # Rendered per request so it always reflects the live config.
            from fastapi.responses import HTMLResponse
            from src.ui.cheatsheet import build_cheatsheet_html
            from src import addons
            return HTMLResponse(with_nav(build_cheatsheet_html(
                end_keywords=getattr(self._config, 'end_conversation_keyword', 'goodbye'),
                quest_phrase=getattr(self._config, 'quest_trigger_phrase', ''),
                npc_greets=bool(getattr(self._config, 'automatic_greeting', False)),
                extra_sections=addons.cheatsheet_sections(self._config)), "/cheatsheet"))

        @app.get("/pilot")
        async def pilot():
            # What to say to the vertibird pilot - the phrase lists src/flight_command.py uses.
            from fastapi.responses import HTMLResponse
            from src.ui.pilot_page import build_pilot_html
            return HTMLResponse(with_nav(build_pilot_html(), "/pilot"))

        @app.get("/memory")
        async def memory(q: str = ""):
            # The memory graph, view only (src/ui/memory_page.py); read-only connections per request.
            from fastapi.responses import HTMLResponse
            from src.ui.memory_page import find_graph, build_memory_index
            from src.ui.viewed_world import viewed
            gpath, _ = find_graph(self._config.save_folder)
            return HTMLResponse(with_nav(build_memory_index(gpath, q=q, save_folder=self._config.save_folder,
                                                            world=viewed(self._config.save_folder)), "/memory"))

        @app.get("/memory/e/{eid}")
        async def memory_entity(eid: int):
            from fastapi.responses import HTMLResponse
            from src.ui.memory_page import find_graph, build_memory_entity
            from src.ui.viewed_world import viewed
            gpath, cpath = find_graph(self._config.save_folder)
            return HTMLResponse(with_nav(build_memory_entity(gpath, cpath, eid, save_folder=self._config.save_folder,
                                                             world=viewed(self._config.save_folder)), "/memory"))

        @app.get("/world/{world}")
        async def show_world(world: str, back: str = "/roster"):
            # the switcher in the top bar: every page shows this playthrough
            from fastapi.responses import RedirectResponse
            from src.ui.viewed_world import choose
            choose(self._config.save_folder, world)
            return RedirectResponse(back if back.startswith("/") and not back.startswith("//") else "/roster",
                                    status_code=303)

        # pages from add-on packs (src/ui/pack_pages.py), before the Gradio pages take their addresses
        from src.ui import pack_pages
        pack_pages.serve(app, self._config)

        gr.mount_gradio_app(app,
                            self.create_main_block(),
                            path="/ui")
        gr.mount_gradio_app(app,
                            create_settlement_board(self._config),
                            path="/diary")

        link = f'http://localhost:{str(self._config.port)}/ui?__theme=dark'
        setup_link = f'http://localhost:{str(self._config.port)}/setup'
        # the page a browser is opened on: Setup while something is still to do, the settings otherwise.
        # Without the checks that wait on another program - the start does not wait for the voice server.
        from src import setup_checks
        try:
            unfinished = not setup_checks.ready(setup_checks.run(self._config, self.__start_problems, network=False))
        except Exception as e:
            unfinished = bool(self.__start_problems)
            logger.warning(f"setup: checks not run at start: {e}")
        logger.log(24, '\nSetup (what is still needed):')
        logger.log(25, setup_link)
        if unfinished:
            logger.warning('Setup is not finished: open the Setup page above.')
        diary_link = f'http://localhost:{str(self._config.port)}/diary?__theme=dark'
        logger.log(24, f'\nMantella settings can be changed via this link:')
        logger.log(25, link)
        logger.log(24, f'Settlement Public Board:')
        logger.log(25, diary_link)
        logger.log(24, f'Cheatsheet (what to say in game):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/cheatsheet')
        logger.log(24, f'Vertibird Pilot (what to say to the pilot):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/pilot')
        logger.log(24, f'Memory Links (who remembers what):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/memory')
        logger.log(24, f'Settler Roster (who is where):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/roster')
        logger.log(24, f'Radio Contacts (who the handset can reach):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/contacts')
        logger.log(24, f'Bar Singers (packs, songs, how to add them):')
        logger.log(25, f'http://localhost:{str(self._config.port)}/singers')
        if unfinished and (self._config.auto_launch_ui == True or self.__start_problems):
            if not webbrowser.open(setup_link, new=2):
                logger.log(25, setup_link)
        elif self._config.auto_launch_ui == True:
            if not webbrowser.open(link, new=2):
                logger.warning('\nFailed to open Mantella settings UI automatically. To edit settings, see here:')
                logger.log(25, link)
    
    def __load_css(self):
        with open('src/ui/style.css', 'r') as file:
            css_content = file.read()
        return css_content
    
    def _setup_route(self):
        pass

    