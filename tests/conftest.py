import pathlib
import os

# Before anything imports gradio: it starts a background thread that calls
# out to its analytics endpoint, which the network guard below then blocks
# noisily on every test that builds a UI.
os.environ['GRADIO_ANALYTICS_ENABLED'] = 'False'

import pytest

# No error tone, ever, from a test run: the suite walks the error paths on
# purpose, and the tone would play through every background run.
import src.utils as _mantella_utils
_mantella_utils.ERROR_TONE_ENABLED = False

# Without a model table the server does not start and no model is set (src/model_table.apply_to_config). Tests run
# without the player's table, on the model they always ran on - set here, for tests only, before any config is
# built. The real function stays reachable as apply_to_config.__wrapped__.
from src import model_table as _model_table
_TEST_MODEL = "mistralai/mistral-small-3.1-24b-instruct:free"
_real_apply_to_config = _model_table.apply_to_config


def _apply_to_config_with_the_test_model(config, path=None):
    _real_apply_to_config(config, path)
    for attr in ("llm", "vision_llm", "function_llm"):        # the last two default to the first
        if getattr(config, attr, None) is None:
            setattr(config, attr, _TEST_MODEL)


_apply_to_config_with_the_test_model.__wrapped__ = _real_apply_to_config
_model_table.apply_to_config = _apply_to_config_with_the_test_model

# ---------------------------------------------------------------------------
# Guards on the suite itself. See tests/test_suite_integrity.py for why.
# ---------------------------------------------------------------------------
import socket as _socket

_real_connect = _socket.socket.connect
_real_connect_ex = _socket.socket.connect_ex
_LOOPBACK = ("127.0.0.1", "::1", "localhost", "")

# Every blocked attempt, so it can be reported against the test that made
# it. Raising is not enough on its own: a lot of this code catches broad
# exceptions and carries on - summary generation swallows everything, sleeps
# five seconds and retries three times - so a test that used to make a live
# call now silently tests nothing AND runs ten seconds slower. The autouse
# fixture below turns that back into a visible failure.
blocked_attempts: list[str] = []
# who made each attempt: the thread and the last frames of src/ code. A thread a test started can outlive it and
# connect during a later test, which the guard then blames: this names the real caller.
blocked_callers: list[str] = []


def _caller() -> str:
    import threading, traceback
    frames = [f for f in traceback.extract_stack()[:-2] if "Mantella" in f.filename and "site-packages" not in f.filename
              and "conftest" not in f.filename]
    where = " <- ".join(f"{pathlib.Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(frames[-4:]))
    return f"thread {threading.current_thread().name}: {where or 'no Mantella frame'}"


def _is_local(address) -> bool:
    if not isinstance(address, tuple) or not address:
        return True                      # AF_UNIX and friends: not the internet
    return str(address[0]) in _LOOPBACK


def _blocked_connect(self, address, *args, **kwargs):
    if _is_local(address):
        return _real_connect(self, address, *args, **kwargs)
    blocked_attempts.append(str(address))
    blocked_callers.append(_caller())
    raise RuntimeError(
        f"Outbound network access is blocked in tests (tried {address}). "
        f"Route tests once ran against live OpenRouter on the user's own key. "
        f"Fake the client instead - see the FakeTTS/stream fakes in conftest.")


def _blocked_connect_ex(self, address, *args, **kwargs):
    if _is_local(address):
        return _real_connect_ex(self, address, *args, **kwargs)
    blocked_attempts.append(str(address))
    blocked_callers.append(_caller())
    raise RuntimeError(
        f"Outbound network access is blocked in tests (tried {address}).")


_socket.socket.connect = _blocked_connect
_socket.socket.connect_ex = _blocked_connect_ex


# Canned answer for every SYNCHRONOUS LLM call in the suite. The streaming
# path (NPC dialogue) is already faked per-fixture; this is the other one -
# summaries, the generated goodbye, function checks. Ending a conversation
# triggers a summary, so every test that said goodbye was making a live
# call against the user's own API key and sending them the fixture
# conversation (about 35 such calls per full run).
FAKE_SYNC_REPLY = "They spoke briefly. Nothing of consequence was decided."


@pytest.fixture(autouse=True)
def _no_settler_profile_outlives_its_test():
    """The settler profile writer is one object for the whole server, with a background thread that waits
    between calls. A test that asked for a profile left that thread holding a client whose fakes ended with
    the test: it then called the model for real during a later one (the network guard named it). After each
    test its client goes, so a leftover thread finds none and stops, and the next test gets a new writer."""
    yield
    from src import settler_profiles
    old = settler_profiles._writer
    old._client = None
    settler_profiles._writer = settler_profiles.ProfileWriter()


@pytest.fixture(autouse=True, scope="session")
def _own_temp_voice_folder(tmp_path_factory):
    """The voice engine writes every line as %TMP%/voicelines/out.wav - one name, one folder, shared with a
    Mantella server running on the same machine. A test synthesising a line while the user played deleted the
    live line's wav under the fuz tool ("VOICE FILE VANISHED", lines lost in their conversation). Tests get a
    folder of their own for the whole session."""
    own = tmp_path_factory.mktemp("voice_tmp")
    old = os.environ.get("TMP")
    os.environ["TMP"] = str(own)
    yield
    if old is None:
        os.environ.pop("TMP", None)
    else:
        os.environ["TMP"] = old


@pytest.fixture(autouse=True)
def _no_model_table(tmp_path_factory, monkeypatch):
    """The real data/model_table.json is the player's choice of models: tests run without it unless a test
    points src.model_table.PATH at a table of its own. A path of its own per test: a test that writes its
    table must not hand it to every later test. (Without a table, the model tests run on: _TEST_MODEL.)"""
    from src import model_table
    monkeypatch.setattr(model_table, "PATH", tmp_path_factory.mktemp("no_model_table") / "model_table.json")
    model_table.reset_for_tests()
    yield
    model_table.reset_for_tests()


@pytest.fixture(autouse=True)
def _no_live_llm_calls(request):
    """Fake the synchronous LLM path unless a test asks for the real one."""
    if request.node.get_closest_marker("real_llm_client"):
        yield
        return
    from unittest.mock import patch
    from src.llm.client_base import ClientBase
    from src.llm.llm_model_list import LLMModelList

    fake_models = LLMModelList(
        [("vendor/fake-model", "vendor/fake-model")], "vendor/fake-model",
        allows_manual_model_input=True)
    # get_model_list is the OTHER live call: building the settings UI or
    # setting up the route fetches OpenRouter's catalogue over the network.
    # _request_call_full is the bottom of the synchronous path: request_call
    # goes through it, and so does the function client's tool-calling route,
    # which does not go through request_call at all.
    with patch.object(ClientBase, "request_call",
                      autospec=True, return_value=FAKE_SYNC_REPLY),          patch.object(ClientBase, "_request_call_full",
                      autospec=True, return_value=None),          patch.object(ClientBase, "get_model_list",
                      return_value=fake_models):
        yield


@pytest.fixture(autouse=True)
def _no_outbound_network(request):
    """Fail the test that reached for the internet, not some later one.

    Marked `expects_blocked_network` to opt out - the guard's own tests need
    to trigger it deliberately.
    """
    before = len(blocked_attempts)
    yield
    new_attempts = blocked_attempts[before:]
    if new_attempts and not request.node.get_closest_marker("expects_blocked_network"):
        raise AssertionError(
            f"this test tried to reach the internet: {sorted(set(new_attempts))} "
            f"({'; '.join(sorted(set(blocked_callers[before:])))}). "
            f"Fake the client instead - live calls spend the user's API credits, "
            f"and the result here is silently swallowed so the test proves nothing.")


@pytest.fixture
def an_addon_task():
    """An add-on pack bringing a model-table task of its own, "activity" (the core has none)."""
    from types import SimpleNamespace
    from src import addons
    addons.use(SimpleNamespace(__name__="fake_pack", model_tasks=lambda: {"activity": "An add-on activity is running."}))
    yield
    addons.use(addons.UNSET)



def pytest_collection_modifyitems(config, items):
    """The public copy of the repository has no tools folder, nor this machine's local data: the tests that need
    them are skipped there. Here, with the tools beside the tests, every one of them runs."""
    if (pathlib.Path(__file__).resolve().parents[1] / "tools").is_dir():
        return
    skip = pytest.mark.skip(reason="needs files that are not in the public copy")
    for item in items:
        if item.get_closest_marker("private_files"):
            item.add_marker(skip)

def pytest_sessionfinish(session, exitstatus):
    """Report skipped tests loudly.

    The standing rule is that the suite runs offline with zero skips. In a
    summary line a skip looks exactly like a pass, which is how 28 async
    tests went unnoticed for weeks.
    """
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if not reporter:
        return
    skipped = reporter.stats.get("skipped", [])
    if not skipped:
        return
    reporter.write_sep("=", "SKIPPED TESTS (the suite is meant to have none)",
                       yellow=True)
    for report in skipped[:25]:
        reporter.write_line(f"  {report.nodeid}")
    if len(skipped) > 25:
        reporter.write_line(f"  ... and {len(skipped) - 25} more")

from src.game_manager import GameStateManager
from src.conversation.conversation import Conversation
from src.output_manager import ChatManager
from src.conversation.context import Context
from src.remember.summaries import Summaries
from src.llm.llm_client import LLMClient
from src.llm.function_client import FunctionClient
from src.characters_manager import Characters
from src.config.config_loader import ConfigLoader
from src.http.http_server import http_server
from src.http.routes.mantella_route import mantella_route
from src.ui.start_ui import StartUI
from src.http.routes.routeable import routeable
from fastapi.testclient import TestClient
from pathlib import Path
from src import utils
from src.config.definitions.game_definitions import GameEnum
from src.http.communication_constants import communication_constants as comm_consts
from src.http import models
from src.character_manager import Character
from src.games.skyrim import Skyrim
from src.tts.ttsable import TTSable
from src.games.equipment import Equipment, EquipmentItem
from src.llm.message_thread import message_thread
from src.llm.messages import SystemMessage, UserMessage
from src.actions.function_manager import FunctionManager

@pytest.fixture
def default_config(tmp_path: Path) -> ConfigLoader:
    # Set up default config by passing path without a config.ini file already present
    default_config = ConfigLoader(mygame_folder_path=str(tmp_path), game_override=GameEnum.SKYRIM)

    # Load actions (simulating what setup.py does after logging is configured)
    FunctionManager.load_all_actions()
    default_config.actions = FunctionManager.get_legacy_actions()

    # Load the actual config file
    # NOTE: This does not work with user-defined save folder paths
    my_games_folder = utils.get_my_games_directory(custom_user_folder='')
    # a look only: the suite never makes, changes or renames anything in the player's own folder
    actual_config = ConfigLoader(mygame_folder_path=my_games_folder, read_only=True)

    # Not all default values workout of the box
    # Override default config values with known paths from actual config
    default_ish_config = override_default_config_values(default_config, actual_config)

    return default_ish_config

def override_default_config_values(default_config: ConfigLoader, actual_config: ConfigLoader) -> ConfigLoader:
    """Override default config values with values from actual config for user-dependent values (eg folder paths)"""
    default_config.game = GameEnum.SKYRIM # default to Skyrim for testing
    default_config.xtts_server_path = actual_config.xtts_server_path

    return default_config

@pytest.fixture
def english_language_info() -> dict:
    return {'alpha2': 'en', 'language': 'English', 'hello': 'Hello'}

class FakeTTS:
    """Stands in for a real TTS backend so the ChatManager/route stacks are
    testable without any synthesizer installed, so no test is skipped on a
    machine without a TTS backend. Writes a real (tiny, silent) wav so audio-duration
    lookups on the result work."""

    def __init__(self, tmp_dir: Path):
        self._dir = tmp_dir
        self.voice_changes: list[str] = []
        self.synthesized: list[str] = []

    def _write_wav(self) -> str:
        import wave
        p = self._dir / f"fake_{len(self.synthesized)}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 2205)   # 0.1s of silence
        return str(p)

    def synthesize(self, voice, voiceline, in_game_voice, csv_in_game_voice,
                   voice_accent, synth_options, advanced_voice_model=None,
                   voice_language=None):
        self.synthesized.append(voiceline)
        return self._write_wav()

    def change_voice(self, voice, in_game_voice=None, csv_in_game_voice=None,
                     advanced_voice_model=None, voice_accent=None,
                     voice_gender=None, voice_race=None, voice_language=None):
        self.voice_changes.append(voice)


@pytest.fixture
def fake_tts(tmp_path: Path) -> FakeTTS:
    return FakeTTS(tmp_path)

@pytest.fixture
def llm_client(default_config: ConfigLoader) -> LLMClient:
    return LLMClient(default_config, "GPT_SECRET_KEY.txt", "IMAGE_SECRET_KEY.txt")

@pytest.fixture
def default_function_client(default_config: ConfigLoader) -> FunctionClient:
    """Provides a FunctionClient instance for testing"""
    FunctionManager.load_all_actions() # This is called on server startup, but not when creating the client standalone
    return FunctionClient(default_config, "GPT_SECRET_KEY.txt", "FUNCTION_SECRET_KEY.txt")

@pytest.fixture
def default_rememberer(skyrim: Skyrim, default_config: ConfigLoader, llm_client: LLMClient, english_language_info: dict) -> Summaries:
    """Fixture to create a Rememberer instance"""
    return Summaries(skyrim, default_config, llm_client, english_language_info['language'])

@pytest.fixture
def default_context(default_config: ConfigLoader, llm_client: LLMClient, default_rememberer: Summaries, english_language_info: dict, example_characters_pc_to_npc: Characters) -> Context:
    """Fixture to create a Context instance"""
    context = Context('1', default_config, llm_client, default_rememberer, english_language_info)
    context.add_or_update_characters(example_characters_pc_to_npc.get_all_characters())
    return context

@pytest.fixture
def default_chat_manager(default_config: ConfigLoader, fake_tts: FakeTTS, llm_client: LLMClient) -> ChatManager:
    """Fixture to create a ChatManager instance"""
    return ChatManager(default_config, fake_tts, llm_client)

@pytest.fixture
def default_conversation(default_context: Context, default_chat_manager: ChatManager, default_rememberer: Summaries, llm_client: LLMClient) -> Conversation:
    """Fixture to create a Conversation instance"""
    return Conversation(default_context, default_chat_manager, default_rememberer, llm_client, None,False, False)

@pytest.fixture
def default_game_manager(skyrim: Skyrim, default_chat_manager: ChatManager, default_config: ConfigLoader, english_language_info: dict, llm_client: LLMClient) -> GameStateManager:
    return GameStateManager(skyrim, default_chat_manager, default_config, english_language_info, llm_client, "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")

@pytest.fixture
def server() -> http_server:
    """Create a test instance of http_server"""
    return http_server()

@pytest.fixture
def default_mantella_route(default_config: ConfigLoader, english_language_info: dict, monkeypatch) -> mantella_route:
    # Default TTS is OmniVoice; its constructor probes the local server and
    # degrades gracefully when it is down, so no backend install is needed.
    #
    # The route builds a REAL LLMClient internally. Unpatched, these tests
    # made live OpenRouter calls with the user's key (5-retry stalls when
    # unreachable, real spend when not) - the route tests exercise the HTTP
    # conversation flow, not the provider, so the stream is canned.
    async def _fake_stream(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
        yield ("content", "Hello there.")
    monkeypatch.setattr(LLMClient, "streaming_call", _fake_stream)
    # Same reasoning for TTS: with the OmniVoice server down, every line came
    # back as a TTS error reply. The flow under test is the HTTP conversation
    # protocol, so synthesis is faked too.
    import tempfile
    fake_dir = Path(tempfile.mkdtemp(prefix="mantella_fake_tts_"))
    monkeypatch.setattr("src.tts.omnivoice.Omnivoice",
                        lambda config, game: FakeTTS(fake_dir))
    return mantella_route(
        config=default_config, 
        stt_secret_key_file='STT_SECRET_KEY.txt', 
        image_secret_key_file='IMAGE_SECRET_KEY.txt',
        function_llm_secret_key_file='FUNCTION_GPT_SECRET_KEY.txt',
        secret_key_file='GPT_SECRET_KEY.txt', 
        language_info=english_language_info, 
        show_debug_messages=False
    )

@pytest.fixture
def real_routes(default_config: ConfigLoader, default_mantella_route: mantella_route) -> list[routeable]:
    """Create the actual routes that would be used in production"""
    default_config.auto_launch_ui=False
    ui = StartUI(default_config)

    return [default_mantella_route, ui]

@pytest.fixture
def production_like_client(server: http_server, real_routes: list[routeable]) -> TestClient:
    """Create a TestClient configured like production"""
    server._setup_routes(real_routes)
    return TestClient(server.app)


@pytest.fixture
def example_player_actor() -> models.Actor:
    return models.Actor(
        **{
            comm_consts.KEY_ACTOR_BASEID: 0,
            comm_consts.KEY_ACTOR_CUSTOMVALUES: {
                comm_consts.KEY_ACTOR_PC_DESCRIPTION: "",
                comm_consts.KEY_ACTOR_PC_VOICEPLAYERINPUT: False,
            },
            comm_consts.KEY_ACTOR_GENDER: 0,
            comm_consts.KEY_ACTOR_ISENEMY: False,
            comm_consts.KEY_ACTOR_ISINCOMBAT: False,
            comm_consts.KEY_ACTOR_ISPLAYER: True,
            comm_consts.KEY_ACTOR_NAME: "Prisoner",
            comm_consts.KEY_ACTOR_RACE: "[Race <NordRace (00013746)>]",
            comm_consts.KEY_ACTOR_REFID: 0,
            comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0,
            comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <MaleEvenToned (00013AD2)>]",
            comm_consts.KEY_ACTOR_EQUIPMENT: {
                "body": "Iron Armor",
                "feet": "Iron Boots",
                "hands": "Iron Gauntlets",
                "head": "Iron Helmet",
                "righthand": "Iron War Axe",
            }
        }
    )

@pytest.fixture
def example_npc_actor() -> models.Actor:
    return models.Actor(
        **{
            comm_consts.KEY_ACTOR_BASEID: 0,
            comm_consts.KEY_ACTOR_CUSTOMVALUES: None,
            comm_consts.KEY_ACTOR_GENDER: 0,
            comm_consts.KEY_ACTOR_ISENEMY: False,
            comm_consts.KEY_ACTOR_ISINCOMBAT: False,
            comm_consts.KEY_ACTOR_ISPLAYER: False,
            comm_consts.KEY_ACTOR_NAME: "Guard",
            comm_consts.KEY_ACTOR_RACE: "[Race <ImperialRace (00013744)>]",
            comm_consts.KEY_ACTOR_REFID: 0,
            comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0,
            comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <MaleEvenToned (00013AD2)>]",
            comm_consts.KEY_ACTOR_EQUIPMENT: {
                "body": "Iron Armor",
                "feet": "Iron Boots",
                "hands": "Iron Gauntlets",
                "head": "Iron Helmet",
                "righthand": "Iron War Axe",
            }
        }
    )

@pytest.fixture
def example_skyrim_player_character() -> Character:
    return Character(
        base_id = '000007',
        ref_id = '000014',
        name = 'Dragonborn',
        gender = 0,
        race = '[Race <NordRace (00013746)>]',
        is_player_character = True,
        bio = '',
        is_in_combat = False,
        is_enemy = False,
        relationship_rank = 0,
        is_generic_npc = False,
        ingame_voice_model = 'MaleEvenToned',
        tts_voice_model = 'MaleEvenToned',
        csv_in_game_voice_model = 'MaleEvenToned',
        advanced_voice_model = 'MaleEvenToned',
        voice_accent = 'en',
        voice_language = None,
        equipment = Equipment({
            'body': EquipmentItem('Iron Armor'),
            'feet': EquipmentItem('Iron Boots'),
            'hands': EquipmentItem('Iron Gauntlets'),
            'head': EquipmentItem('Iron Helmet'),
            'righthand': EquipmentItem('Iron Sword'),
        }),
        custom_character_values = {'mantella_pc_description': '', 'mantella_pc_voiceplayerinput': False},
    )

@pytest.fixture
def example_skyrim_npc_character() -> Character:
    return Character(
        base_id = '0',
        ref_id = '0',
        name = 'Guard',
        gender = 0,
        race = '[Race <ImperialRace (00013744)>]',
        is_player_character = False,
        bio = 'You are a male Imperial Guard.',
        is_in_combat = False,
        is_enemy = False,
        relationship_rank = 0,
        is_generic_npc = True,
        ingame_voice_model = 'MaleEvenToned',
        tts_voice_model = 'MaleEvenToned',
        csv_in_game_voice_model = 'MaleEvenToned',
        advanced_voice_model = 'MaleEvenToned',
        voice_accent = 'en',
        voice_language = None,
        equipment = Equipment({
            'body': EquipmentItem('Iron Armor'),
            'feet': EquipmentItem('Iron Boots'),
            'hands': EquipmentItem('Iron Gauntlets'),
            'head': EquipmentItem('Iron Helmet'),
            'righthand': EquipmentItem('Iron Sword'),
        }),
        custom_character_values = None,
    )

@pytest.fixture
def another_example_skyrim_npc_character() -> Character:
    return Character(
        base_id='1',
        ref_id='1',
        name='Lydia',
        gender=1,
        race='Nord',
        is_player_character=False,
        bio='You are Lydia.',
        is_in_combat=False,
        is_enemy=False,
        relationship_rank=0,
        is_generic_npc=False,
        ingame_voice_model='FemaleEvenToned',
        tts_voice_model='FemaleEvenToned',
        csv_in_game_voice_model='FemaleEvenToned',
        advanced_voice_model='FemaleEvenToned',
        voice_accent='en',
        voice_language=None,
        equipment = Equipment({
            'body': EquipmentItem('Iron Armor'),
            'feet': EquipmentItem('Iron Boots'),
            'hands': EquipmentItem('Iron Gauntlets'),
            'head': EquipmentItem('Iron Helmet'),
            'righthand': EquipmentItem('Iron Sword'),
        }),
        custom_character_values=None
    )

@pytest.fixture
def example_characters_pc_to_npc(example_skyrim_player_character: Character, example_skyrim_npc_character: Character) -> Characters:
    """Provides a Characters manager with the test character"""
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(example_skyrim_npc_character)
    return chars

@pytest.fixture
def example_characters_multi_npc(example_skyrim_player_character: Character, example_skyrim_npc_character: Character, another_example_skyrim_npc_character: Character) -> Characters:
    """Provides a Characters manager with the test character"""
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(example_skyrim_npc_character)
    chars.add_or_update_character(another_example_skyrim_npc_character)
    return chars

@pytest.fixture
def example_fallout4_npc_character() -> Character:
    return Character(
        base_id = '0',
        ref_id = '0',
        name = 'Guard',
        gender = 0,
        race = '[Race <HumanRace (00013746)>]',
        is_player_character = False,
        bio = 'You are a male Human Guard.',
        is_in_combat = False,
        is_enemy = False,
        relationship_rank = 0,
        is_generic_npc = True,
        ingame_voice_model = 'MaleBoston',
        tts_voice_model = 'MaleBoston',
        csv_in_game_voice_model = 'MaleBoston',
        advanced_voice_model = None,
        voice_accent = None,
        voice_language = None,
        equipment = None,
        custom_character_values = None,
    )

@pytest.fixture
def example_nearby_npcs_data() -> list[dict]:
    """Provides example nearby NPC data as would come from the game client"""
    return [
        {"name": "Bandit", "distance": 10.5},
        {"name": "Merchant", "distance": 15.2}
    ]

@pytest.fixture
def example_characters_with_nearby(example_characters_pc_to_npc: Characters, example_nearby_npcs_data: list[dict]) -> Characters:
    """Provides a Characters manager with both conversation participants and nearby NPCs"""
    example_characters_pc_to_npc.set_nearby_npcs(example_nearby_npcs_data)
    return example_characters_pc_to_npc

@pytest.fixture
def example_context_with_nearby(default_context: Context, example_nearby_npcs_data: list[dict]) -> Context:
    """Provides a Context with nearby NPCs set"""
    default_context.npcs_in_conversation.set_nearby_npcs(example_nearby_npcs_data)
    return default_context

@pytest.fixture
def example_start_conversation_request(example_player_actor: models.Actor, example_npc_actor: models.Actor) -> models.StartConversationRequest:
    return  models.StartConversationRequest(
        **{
            comm_consts.KEY_ACTORS: [
                example_player_actor,
                example_npc_actor,
            ],
            comm_consts.KEY_CONTEXT: {
                comm_consts.KEY_CONTEXT_INGAMEEVENTS: [],
                comm_consts.KEY_CONTEXT_LOCATION: "Skyrim",
                comm_consts.KEY_CONTEXT_TIME: 12
            },
            comm_consts.KEY_INPUTTYPE: comm_consts.KEY_INPUTTYPE_TEXT,
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_STARTCONVERSATION,
            comm_consts.KEY_STARTCONVERSATION_WORLDID: "Test1"
        }
    )

@pytest.fixture
def example_continue_conversation_request() -> models.ContinueConversationRequest:
    return models.ContinueConversationRequest(
        **{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION,
            comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1
        }
    )

@pytest.fixture
def example_player_input_textbox_request() -> models.PlayerInputRequest:
    return models.PlayerInputRequest(
        **{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
            comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: 'Oi oi.'
        }
    )

@pytest.fixture
def example_player_input_textbox_action_command_request() -> models.PlayerInputRequest:
    return models.PlayerInputRequest(
        **{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
            comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: 'Follow.'
        }
    )

@pytest.fixture
def example_player_input_textbox_goodbye_request() -> models.PlayerInputRequest:
    return models.PlayerInputRequest(
        **{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
            comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: 'Goodbye.'
        }
    )

@pytest.fixture
def skyrim(tmp_path, default_config: ConfigLoader) -> Skyrim:
    # Change folders where character overrides are searched in
    default_config.mod_path_base = str(tmp_path)
    default_config.save_folder = str(tmp_path)
    
    return Skyrim(default_config)

@pytest.fixture
def default_system_message(default_config: ConfigLoader, default_context: Context) -> str:
    """Provides a system message for the conversation"""
    return default_context.generate_system_message(default_config.prompt, [])
    

@pytest.fixture
def sample_message_thread_function_request(default_config: ConfigLoader, default_system_message: str) -> message_thread:
    """Provides a message thread that should trigger the Follow action"""
    thread = message_thread(default_config, default_system_message)
    user_message = UserMessage(default_config, "Follow me. I need your help.")
    thread.add_message(user_message)
    return thread

@pytest.fixture
def sample_message_thread_no_function_needed(default_config: ConfigLoader, default_system_message: str) -> message_thread:
    """Provides a message thread that should not trigger any functions"""
    thread = message_thread(default_config, default_system_message)
    user_message = UserMessage(default_config, "Hello, how are you today?")
    thread.add_message(user_message)
    return thread

@pytest.fixture
def sample_message_thread_multiple_functions_needed(default_config: ConfigLoader, default_system_message: str) -> message_thread:
    """Provides a message thread that should trigger multiple functions"""
    thread = message_thread(default_config, default_system_message)
    user_message = UserMessage(default_config, "Follow me and then stand down.")
    thread.add_message(user_message)
    return thread

@pytest.fixture(autouse=True)
def _own_script_watch(monkeypatch):
    """The watch over the game's scripts is one object for the whole server, and what it finds is spoken through
    the speakers: every test gets a watch of its own that says nothing, so pictures and orders posted in one test
    never add up to a warning in another."""
    import src.script_watch as watch_module
    monkeypatch.setattr(watch_module, "watch", watch_module.ScriptWatch())
    monkeypatch.setattr(watch_module, "real_announce_with", watch_module.announce_with, raising=False)
    monkeypatch.setattr(watch_module, "announce_with", lambda config: None)
    yield


@pytest.fixture(autouse=True)
def _own_live_link(monkeypatch):
    """The live link is one object for the whole server: every game manager writes its callbacks onto it, and a
    picture posted in one test started the idle-microphone listener of a manager built in another - which then
    went round four times a second for the rest of the run (a test that replaces time.sleep recorded 80,000 of
    its naps and failed). Every test gets a live link of its own, and any listener started in it is stopped."""
    import src.live_link as live_module
    from src.idle_mic import IdleMic
    monkeypatch.setattr(live_module, "live_link", live_module.LiveLink())
    yield
    for listener in IdleMic.started():
        thread = listener._thread
        listener.stop()
        if thread is not None and thread.is_alive():
            thread.join(1.5)


@pytest.fixture(autouse=True)
def _reset_event_cooldowns():
    """Event cooldowns are process-global, so one test's events silence the next
    test's identical ones. Clear between tests."""
    try:
        from src.event_cooldown import reset_event_cooldowns
        reset_event_cooldowns()
    except Exception:
        pass
    yield


@pytest.fixture(autouse=True)
def _no_windows_sounds(monkeypatch):
    """The suite must never make noise. play_error_sound() fires the Windows
    SystemHand ding from any unmocked error path, async, mid-run. Silenced
    globally here rather than trusting every test to remember the mock."""
    try:
        import winsound
    except ImportError:
        return
    monkeypatch.setattr(winsound, "PlaySound", lambda *a, **k: None)
    monkeypatch.setattr(winsound, "MessageBeep", lambda *a, **k: None)
    monkeypatch.setattr(winsound, "Beep", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_browser_tabs(monkeypatch):
    """The suite must never open a browser. The settings UI calls
    webbrowser.open when the config has auto_launch_ui on, and every
    full-suite run would leave a Mantella tab open. Reported as success so the fallback warning stays quiet."""
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: True)
    monkeypatch.setattr(webbrowser, "open_new", lambda *a, **k: True)
    monkeypatch.setattr(webbrowser, "open_new_tab", lambda *a, **k: True)
