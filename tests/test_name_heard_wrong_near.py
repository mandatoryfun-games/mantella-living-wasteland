"""A name the speech-to-text wrote wrong still calls the one who stands there.

Speech-to-text writes an unusual name its own way: "Hey Ann" to someone whose name is written with an e, "Emin"
or "Eamon" for a name that sounds like both. Called over like that, they did not come - the words went to whoever
was already being spoken with. The sound-alike correction knew only those already in the conversation, and the
one being called over is not in it yet. After a greeting it knows the nearest in earshot as well, by every word
of their name.
"""
from datetime import datetime, timedelta

import pytest

import src.stt as stt_mod
from src.live_link import LiveLink
from src.open_mic_rules import called_by_name

PIPER, ANNE, EMMON, SETTLER, FAR = "00002F1E", "00036D72", "68011A0E", "FF00A1B2", "FF00C3D4"
T0 = datetime(2026, 12, 3, 19, 46, 0)


def npc(ref, name, hears=True, distance=2.0):
    return {"ref": ref, "name": name, "distance": distance, "degrees": 30.0, "in_cone": False, "hears": hears,
            "follower": False, "in_convo": False, "dead": False, "speaker": True}


@pytest.fixture
def near(monkeypatch):
    """The game's picture: Piper in the conversation; a trader, a man and a settler with a given name in earshot,
    and someone too far off to hear."""
    import src.live_link as live_module
    now = [T0]
    link = LiveLink(now=lambda: now[0])
    link.alias_for = lambda ref: "Loretta Lockett" if ref == SETTLER else None
    for _ in range(4):
        link.take({"v": 12, "look": ANNE, "menus": [], "open_mic_start": True,
                   "convo": {"player_in": True, "ids": [PIPER]},
                   "npcs": [npc(PIPER, "Piper"), npc(ANNE, "Anne Hargraves"), npc(EMMON, "Emmon", distance=4.0),
                            npc(SETTLER, "Settler", distance=5.0), npc(FAR, "Deirdre", hears=False, distance=40.0)]})
        now[0] += timedelta(seconds=0.25)
    monkeypatch.setattr(live_module, "live_link", link)
    return link


def mic(prompt="Piper, Nick Valentine, Somerville Place. Vault-Tec, Nuka-Cola"):
    t = object.__new__(stt_mod.Transcriber)
    t.loglevel = 23
    t._name_corrections = t._build_name_corrections(prompt)
    t._prompt_names, t._pilot_name = t._people_in_prompt(prompt)
    t._present_names = t._present_people(prompt)
    return t


class TestWhoIsInEarshot:

    def test_their_names_nearest_first_as_the_player_knows_them(self, near):
        assert near.names_in_earshot() == ["Piper", "Anne Hargraves", "Emmon", "Loretta Lockett"]

    def test_nobody_without_a_picture(self):
        assert LiveLink().names_in_earshot() == []


class TestANameWrittenWrong:

    @pytest.mark.parametrize("heard, meant", [
        ("Hey Ann, what have you got for Piper?", "Hey Anne, what have you got for Piper?"),
        ("Hey Ann Hargraves", "Hey Anne Hargraves"),
        ("Hello, Eamon.", "Hello, Emmon."),
        ("Hey, Emin. What have you got?", "Hey, Emmon. What have you got?"),
        ("Hi Loreta", "Hi Loretta"),
        ("Hey Hargreaves", "Hey Hargraves"),
    ])
    def test_it_is_written_as_their_name(self, near, heard, meant):
        assert mic()._apply_name_corrections(heard) == meant

    def test_and_then_it_calls_them(self, near):
        assert not called_by_name("Anne Hargraves", "Hey Ann, what have you got for Piper?")
        assert called_by_name("Anne Hargraves", mic()._apply_name_corrections("Hey Ann, what have you got for Piper?"))

    @pytest.mark.parametrize("line", [
        "Hey Anne, what have you got?",             # written right already
        "Sure, let's go.", "Any news, Piper?", "Hey, any news?",
        "Thanks, Dee.",                             # like nobody who can hear
    ])
    def test_other_lines_stay_as_they_were(self, near, line):
        assert mic()._apply_name_corrections(line) == line

    def test_someone_out_of_earshot_is_not_meant(self, near):
        assert mic()._apply_name_corrections("Hey Deirdra") == "Hey Deirdra"

    def test_what_someone_is_is_no_name_to_correct_to(self, near):
        # the settler is known by her given name: "Settler" is not one a word is rewritten to
        assert mic()._apply_name_corrections("Hey Settlor") == "Hey Settlor"

    def test_with_no_picture_only_those_in_the_conversation_count(self, monkeypatch):
        import src.live_link as live_module
        monkeypatch.setattr(live_module, "live_link", LiveLink())
        assert mic()._apply_name_corrections("Hey Ann, what have you got?") == "Hey Ann, what have you got?"

    def test_two_near_who_sound_alike_are_not_guessed_between(self, monkeypatch):
        import src.live_link as live_module
        now = [T0]
        link = LiveLink(now=lambda: now[0])
        for _ in range(4):
            link.take({"v": 12, "look": None, "menus": [], "open_mic_start": True,
                       "convo": {"player_in": False, "ids": []},
                       "npcs": [npc(ANNE, "Anne Hargraves"), npc(EMMON, "Anna Reed")]})
            now[0] += timedelta(seconds=0.25)
        monkeypatch.setattr(live_module, "live_link", link)
        assert mic()._apply_name_corrections("Hey Ann") == "Hey Ann"


class TestOnlyWhereTheyAreCalled:
    """Dozens can be in earshot in a settlement. Someone spoken OF is corrected only when they are in the
    conversation ("save some for Kerry" to Curie's friends): a place or a stranger's name that sounds like a
    bystander's stays as it was heard."""

    def test_spoken_of_a_bystanders_sound_alike_is_left(self, near):
        assert mic()._apply_name_corrections("Save some of that stew for Anna.") == "Save some of that stew for Anna."
        assert mic()._apply_name_corrections("We should talk to Eamon about it") == "We should talk to Eamon about it"

    def test_called_it_is_them(self, near):
        assert mic()._apply_name_corrections("Hey Anna") == "Hey Anne"
        assert mic()._apply_name_corrections("Hello Anna, what have you got?") == "Hello Anne, what have you got?"

    def test_only_the_nearest_few_are_counted(self, monkeypatch):
        import src.live_link as live_module
        now = [T0]
        link = LiveLink(now=lambda: now[0])
        crowd = [npc(f"FF00{i:04X}", f"Person{chr(65 + i)} Smith{chr(65 + i)}", distance=1.0 + i) for i in range(12)]
        for _ in range(4):
            link.take({"v": 12, "look": None, "menus": [], "open_mic_start": True,
                       "convo": {"player_in": False, "ids": []},
                       "npcs": crowd + [npc(ANNE, "Anne Hargraves", distance=30.0)]})
            now[0] += timedelta(seconds=0.25)
        monkeypatch.setattr(live_module, "live_link", link)
        assert mic()._apply_name_corrections("Hey Ann") == "Hey Ann"


class TestABystanderIsMeantOnlyAfterAGreeting:
    """Found by a review of the change: a word in front of a comma, or set off by one, was matched against every
    bystander as well - "Dang, that hurt." became a call to Danse, "Quite, yes." one to Cait - and a name of three
    words gave its parts away ("Hey Rob" became "Hey Rep" beside a Vault-Tec Rep). A bystander's name is corrected
    to only straight after a greeting; a name of three words or more is called in full or not at all."""

    @pytest.fixture
    def crowd(self, monkeypatch):
        import src.live_link as live_module
        now = [T0]
        link = LiveLink(now=lambda: now[0])
        people = [npc(PIPER, "Piper"), npc("0001D162", "Danse"), npc("00079305", "Cait"),
                  npc("00019FDC", "Marcy Long"), npc("00031FB4", "Vault-Tec Rep")]
        for _ in range(4):
            link.take({"v": 12, "look": None, "menus": [], "open_mic_start": True,
                       "convo": {"player_in": True, "ids": [PIPER]}, "npcs": people})
            now[0] += timedelta(seconds=0.25)
        monkeypatch.setattr(live_module, "live_link", link)

    @pytest.mark.parametrize("line", ["Dang, that hurt.", "Quite, yes.", "Mercy, what a mess.",
                                      "Hey Rob, how are you?", "It hurt, dang.", "Well, Mercy me.",
                                      "Thanks, Marcie."])
    def test_ordinary_words_stay(self, crowd, line):
        assert mic()._apply_name_corrections(line) == line

    @pytest.mark.parametrize("heard, meant", [("Hey Marcie", "Hey Marcy"), ("Hello, Marcie.", "Hello, Marcy."),
                                              ("Hi Dance, got a minute?", "Hi Danse, got a minute?")])
    def test_after_a_greeting_it_is_them(self, crowd, heard, meant):
        assert mic()._apply_name_corrections(heard) == meant
