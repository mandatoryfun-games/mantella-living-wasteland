"""Videos of the Wasteland screens in the prompt - only when a video is
actually placed on the display (scripts v49)."""
from src.screen_context import describe_screen, parse_screen, screen_change_event

TV = "type:television|src:video"
PR = "type:projector|src:video|title:Nosferatu Part 01"


class TestDescribeScreen:

    def test_nothing_for_nothing(self):
        assert describe_screen("") == ""
        assert describe_screen(None) == ""

    def test_the_old_on_off_reading_is_ignored(self):
        # Up to v48 the display's on/off value was sent bare. It stays set on
        # a dark projector after a reload, so it is never trusted again.
        assert describe_screen("type:projector") == ""
        assert describe_screen("type:television") == ""
        assert parse_screen("type:projector") == {}

    def test_a_placed_video_is_a_picture(self):
        out = describe_screen(TV)
        assert "television" in out.lower() and "picture" in out.lower()
        assert describe_screen(TV) != describe_screen("type:projector|src:video")

    def test_the_tape_name_is_passed_on_as_a_label(self):
        out = describe_screen(PR)
        assert "Nosferatu Part 01" in out
        assert "labelled" in out
        assert "have not seen it before" in out

    def test_without_a_name_the_npc_is_told_not_to_invent_one(self):
        out = describe_screen("type:projector|src:video").lower()
        assert "do not invent" in out

    def test_unknown_kinds_are_dropped(self):
        assert describe_screen("type:hologram|src:video") == ""


class TestScreenChangeEvent:

    def test_start_names_the_tape(self):
        event = screen_change_event("", PR)
        assert event and "Nosferatu Part 01" in event and "projector" in event

    def test_start_without_a_name_says_so(self):
        event = screen_change_event("", TV)
        assert event and "something new" in event

    def test_stop(self):
        assert screen_change_event(PR, "") == "The screen nearby has stopped - the picture is off."

    def test_no_change_no_event(self):
        assert screen_change_event(PR, PR) is None
        assert screen_change_event("", "") is None

    def test_a_tape_change_is_a_new_start(self):
        event = screen_change_event(PR, "type:projector|src:video|title:Nosferatu Part 02")
        assert event and "Part 02" in event

    def test_old_readings_never_make_events(self):
        assert screen_change_event("", "type:projector") is None
        assert screen_change_event("type:projector", "") is None
