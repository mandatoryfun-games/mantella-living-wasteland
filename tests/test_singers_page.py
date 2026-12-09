import json

from src.singer_packs import import_flat
from src.ui.singers_page import build_singers_html, read_holders, read_packs


def make_pack(root, pid="peggylee", songs=(), sources=()):
    d = root / pid
    (d / "songs").mkdir(parents=True)
    (d / "singer.json").write_text(json.dumps({"id": pid, "stage_name": "Peggy Lee", "gender": "F"}))
    for name in sources:
        (d / "songs" / name).write_bytes(b"x")
    if songs:
        (d / "_built").mkdir()
        (d / "_built" / "songs.json").write_text(json.dumps(
            {"id": pid, "voice": f"singer_{pid}", "songs": list(songs)}))
    return d


def song(title, source, instrumental=False):
    return {"id": title.lower(), "title": title, "source": source, "file": "x.fuz",
            "duration": 185.2, "instrumental": instrumental}


def test_page_lists_songs_holder_stage_and_where_titles_are_edited(tmp_path):
    root = tmp_path / "singers"
    make_pack(root, songs=[song("Fever", "Peggy_Lee_-_Fever.mp3"), song("Theme", "Peggy_Lee_-_Theme.mp3", True)],
              sources=["Peggy_Lee_-_Fever.mp3", "Peggy_Lee_-_Is_That_All_There_Is.mp3",
                       "Peggy_Lee_-_Is_That_All_There_Is_(1).mp3"])
    state = tmp_path / "singers_state.json"
    state.write_text(json.dumps({"02FB06": {"pack": "peggylee", "before": {"assigned_name": "Prudence Farr"}}}))
    page = build_singers_html(root, state, 'Prudence Farr is singing "Fever" right now.')
    assert "Fever" in page and "3:05" in page and "instrumental - not sung" in page
    assert "Prudence Farr" in page and "02FB06" in page and "On stage" in page
    # nothing on the page names a file to edit by hand
    assert "songs.json" not in page and "singer.json" not in page and ".bat" not in page
    # one waiting song: the (1) copy is the same song and is skipped by the build
    assert read_packs(root)[0]["waiting"] == ["Peggy_Lee_-_Is_That_All_There_Is.mp3"]


def test_unbuilt_pack_and_no_packs(tmp_path):
    root = tmp_path / "singers"
    empty = build_singers_html(root, tmp_path / "none.json")
    assert "No singers yet" in empty and "action='/singers/new'" in empty
    make_pack(root, pid="elvis")
    page = build_singers_html(root, tmp_path / "none.json")
    assert "No songs are built yet" in page and "nobody yet" in page and "On stage" not in page


def test_bad_json_is_shown_not_raised(tmp_path):
    root = tmp_path / "singers"
    d = make_pack(root, songs=[song("Fever", "a.mp3")])
    (d / "_built" / "songs.json").write_text("{ not json")
    assert "songs.json is not valid JSON" in build_singers_html(root, tmp_path / "none.json")
    assert read_holders(tmp_path / "none.json") == {}


def test_import_keeps_an_act_line(tmp_path):
    src, root = tmp_path / "dl", tmp_path / "singers"
    src.mkdir()
    (src / "Peggy_Lee_-_Fever.mp3").write_bytes(b"x")
    d = make_pack(root)
    meta = json.loads((d / "singer.json").read_text())
    meta["act"] = "{name} does {stage}."
    (d / "singer.json").write_text(json.dumps(meta))
    import_flat(src, root, {"peggylee": ("F", "Peggy Lee")}, log=lambda *a: None)
    assert json.loads((d / "singer.json").read_text())["act"] == "{name} does {stage}."


# --- editing the stage name and act line on the page ---------------------

def test_the_page_has_an_edit_form_per_pack_with_a_preview(tmp_path):
    root = tmp_path / "singers"
    make_pack(root, songs=[song("Fever", "f.mp3")])
    page = build_singers_html(root, tmp_path / "none.json")
    assert "action='/singers/act'" in page and "name='stage_name' value='Peggy Lee'" in page
    assert "As a settler hears it:" in page and "Colleen Pryce is the settlement" in page


def test_save_act_writes_singer_json_keeps_other_keys_and_a_backup(tmp_path):
    from src.ui.singers_page import save_act
    root = tmp_path / "singers"
    d = make_pack(root)
    ok, msg = save_act(root, "peggylee", "  Miss  Peggy Lee ", "{name} sings {stage} and {she} loves it.")
    assert ok, msg
    meta = json.loads((d / "singer.json").read_text(encoding="utf-8"))
    assert meta == {"id": "peggylee", "stage_name": "Miss Peggy Lee", "gender": "F",
                    "act": "{name} sings {stage} and {she} loves it."}
    assert json.loads((d / "singer.json.bak").read_text())["stage_name"] == "Peggy Lee"
    ok, _ = save_act(root, "peggylee", "Peggy Lee", "")            # empty act = the default line
    assert ok and "act" not in json.loads((d / "singer.json").read_text(encoding="utf-8"))


def test_save_act_refuses_bad_input(tmp_path):
    from src.ui.singers_page import save_act
    root = tmp_path / "singers"
    make_pack(root)
    assert save_act(root, "peggylee", "Peggy", "{name} as {artist}")[1].startswith("unknown word")
    assert "stray" in save_act(root, "peggylee", "Peggy", "{name as")[1]
    assert save_act(root, "peggylee", "", "")[1] == "the stage name is empty"
    assert save_act(root, "..", "Peggy", "")[0] is False                   # outside the packs folder
    assert save_act(root, "nobody", "Peggy", "")[0] is False


def test_the_route_is_there():
    import inspect
    from src.ui import start_ui
    src = inspect.getsource(start_ui)
    assert '@app.post("/singers/act")' in src and "save_act(root, folder, stage_name, act)" in src


def test_each_song_title_is_an_edit_box(tmp_path):
    root = tmp_path / "singers"
    make_pack(root, songs=[song("Fever", "Peggy_Lee_-_Fever.mp3")])
    page = build_singers_html(root, tmp_path / "none.json")
    assert "action='/singers/title'" in page and "value='Peggy_Lee_-_Fever.mp3'" in page
    assert "name='title' value='Fever'" in page


def test_save_title_writes_songs_json_and_keeps_the_rest(tmp_path):
    from src.ui.singers_page import save_title
    root = tmp_path / "singers"
    d = make_pack(root, songs=[song("Fever", "Peggy_Lee_-_Fever.mp3"), song("Theme", "theme.mp3", True)])
    ok, msg = save_title(root, "peggylee", "Peggy_Lee_-_Fever.mp3", "  Fever  (live) ")
    assert ok, msg
    built = json.loads((d / "_built" / "songs.json").read_text(encoding="utf-8"))
    assert built["songs"][0]["title"] == "Fever (live)" and built["songs"][0]["source"] == "Peggy_Lee_-_Fever.mp3"
    assert built["songs"][1]["title"] == "Theme" and built["voice"] == "singer_peggylee"
    assert json.loads((d / "_built" / "songs.json.bak").read_text())["songs"][0]["title"] == "Fever"


def test_save_title_refuses_bad_input(tmp_path):
    from src.ui.singers_page import save_title
    root = tmp_path / "singers"
    make_pack(root, songs=[song("Fever", "f.mp3")])
    make_pack(root, pid="unbuilt")
    assert save_title(root, "peggylee", "f.mp3", "  ")[1] == "the title is empty"
    assert save_title(root, "peggylee", "other.mp3", "X")[0] is False
    assert save_title(root, "..", "f.mp3", "X")[0] is False
    assert save_title(root, "unbuilt", "f.mp3", "X")[1] == "this pack is not built yet"
    assert save_title(root, "peggylee", "f.mp3", "x" * 500)[0] is False


def test_the_title_route_is_there_and_a_rebuild_keeps_an_edited_title():
    import inspect
    from src.ui import start_ui
    from src import singer_packs
    assert '@app.post("/singers/title")' in inspect.getsource(start_ui)
    assert 's["title"] = prior[src.name]["title"]' in inspect.getsource(singer_packs.build_pack)


def test_a_title_takes_letters_numbers_and_ordinary_punctuation_only(tmp_path):
    from src.ui.singers_page import check_title, save_title
    assert check_title("Is That All There Is? (Live, 1969) - Pt. 2") == ""
    assert check_title("Ça c'est l'amour") == "" and check_title("Don’t Fence Me In") == ""
    assert "double quotes" in check_title('The "Fever" song')
    assert "not:" in check_title("Fever \U0001F525") and "U+0000" in check_title("Fe\x00ver")
    assert "not:" in check_title("Fever {name}") and "not:" in check_title("<b>Fever</b>")
    root = tmp_path / "singers"
    make_pack(root, songs=[song("Fever", "f.mp3")])
    ok, msg = save_title(root, "peggylee", "f.mp3", 'Say "hi"')
    assert not ok and "double quotes" in msg
