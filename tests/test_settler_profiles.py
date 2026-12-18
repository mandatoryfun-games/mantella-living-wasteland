"""Richer settler profiles, written once in the background, kept in conversations.db
(src/settler_texts.py) and editable on /roster/settler/<ref_id>."""
import contextlib
from types import SimpleNamespace

from src import settler_profiles, settler_texts
from src.generic_npc_registry import GenericNPCRegistry

TEXT = ("Gruff with grown-ups but endlessly patient with the kids, he hums old hymns when he thinks nobody "
        "is listening. He wants a proper roof before winter and lies awake worrying the well will go sour. "
        "He still owes Mary two caps from a bet on a radroach race and pretends he forgot. He says 'mark my "
        "words' far too often. He thinks Doug talks too much but would trust him with his life, and he likes "
        "to argue about which pre-war cereal was best.")


class _Client:
    def __init__(self, text):
        self.text, self.calls = text, 0

    @contextlib.contextmanager
    def override_params(self, **kw):
        yield

    def request_call(self, thread, model_override=None):
        self.calls += 1
        return self.text


def _setup(tmp_path, monkeypatch, text):
    reg = GenericNPCRegistry(str(tmp_path / "reg.json"))
    pool = {"male": ["rand_m1"], "female": ["rand_f1"]}
    a = reg.register("00000A01", 0, "Human", "Settler", pool)
    monkeypatch.setattr("src.model_table.for_task", lambda *x, **k: (None, {}))
    monkeypatch.setattr("src.llm.message_thread.message_thread",
                        lambda cfg, prompt: SimpleNamespace(add_message=lambda m: None))
    monkeypatch.setattr("src.llm.messages.UserMessage", lambda cfg, text: text)
    db = str(tmp_path / "conversations.db")
    client = _Client(text)
    w = settler_profiles.ProfileWriter()
    w.configure(registry=reg, client=client, config=SimpleNamespace(), db_path=db)
    return reg, a, db, client, w


def test_profile_written_once_into_the_db(tmp_path, monkeypatch):
    reg, a, db, client, w = _setup(tmp_path, monkeypatch, TEXT)
    w._write_one(a.ref_id)
    assert settler_texts.get(db, a.ref_id)["profile"].startswith("Gruff with grown-ups")
    w._write_one(a.ref_id)
    assert client.calls == 1                                   # never rewritten


def test_too_short_is_not_saved(tmp_path, monkeypatch):
    reg, a, db, client, w = _setup(tmp_path, monkeypatch, "Too short.")
    w._write_one(a.ref_id)
    assert settler_texts.get(db, a.ref_id)["profile"] == ""


def test_children_and_factions_are_never_profiled():
    w = settler_profiles.ProfileWriter()
    assert not w._eligible(SimpleNamespace(race="ChildRace", original_game_name="Settler"))
    assert not w._eligible(SimpleNamespace(race="Human", original_game_name="Gunner Sergeant"))
    assert w._eligible(SimpleNamespace(race="Human", original_game_name="Settler"))


def test_texts_store_and_full_bio(tmp_path):
    db = str(tmp_path / "conversations.db")
    assert settler_texts.get(db, "X") == {"profile": "", "bio": ""}
    settler_texts.set_profile(db, "X", "Likes cards.")
    assert settler_texts.full_bio("Template bio.", settler_texts.get(db, "X")) == "Template bio. Likes cards."
    settler_texts.set_bio(db, "X", "A rewritten bio.")
    assert settler_texts.full_bio("Template bio.", settler_texts.get(db, "X")) == "A rewritten bio. Likes cards."
    settler_texts.set_bio(db, "X", "")                          # empty = back to the template
    assert settler_texts.full_bio("Template bio.", settler_texts.get(db, "X")).startswith("Template bio.")
    assert not settler_texts.set_profile(db, "X", "Other.", only_if_empty=True)   # the model never overwrites


def test_details_page_escapes_and_shows_both(tmp_path):
    from src.ui.settler_roster import build_settler_html
    e = SimpleNamespace(assigned_name="Brock <Rusk>", bio="Brock is hot-headed.", gender=0, race="Human",
                        last_seen_job="Scavenger", last_seen_settlement="Tenpines Bluff", voice_model="rand_m11",
                        last_seen_game_days=677.0, ref_id="00000A01")
    page = build_settler_html(e, {"bio": "", "profile": "Owes Mary two caps."}, saved=True)
    assert "Brock &lt;Rusk&gt;" in page and "Owes Mary two caps." in page
    assert ">Brock is hot-headed.</textarea>" in page            # the box holds the bio as it is now
    assert "Put the original back" not in page and "edited" not in page
    assert "Saved" in page
    edited = build_settler_html(e, {"bio": "Brock mellowed out.", "profile": ""})
    assert ">Brock mellowed out.</textarea>" in edited and "Put the original back" in edited and "edited" in edited


def test_a_request_after_the_worker_went_idle_is_still_written(tmp_path, monkeypatch):
    # the idle worker's exit must not race a new request and leave the settler sitting in the queue
    import time
    reg, a, db, client, w = _setup(tmp_path, monkeypatch, TEXT)
    b = reg.register("00000A02", 1, "Human", "Settler", {"male": ["rand_m1"], "female": ["rand_f1"]})
    monkeypatch.setattr(settler_profiles.ProfileWriter, "IDLE_SECONDS", 0.05)
    w.request(a.ref_id)
    for _ in range(100):
        if settler_texts.get(db, a.ref_id)["profile"]:
            break
        time.sleep(0.02)
    assert settler_texts.get(db, a.ref_id)["profile"]
    for _ in range(100):                                 # the worker goes idle and hands over
        if w._thread is None:
            break
        time.sleep(0.02)
    assert w._thread is None
    w.request(b.ref_id)
    for _ in range(100):
        if settler_texts.get(db, b.ref_id)["profile"]:
            break
        time.sleep(0.02)
    assert settler_texts.get(db, b.ref_id)["profile"] and client.calls == 2
