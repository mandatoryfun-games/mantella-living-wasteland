"""The /cheatsheet page: what to say, in-game, to make each feature work.

Rendered from the LIVE config values so the page can never disagree with
what Mantella actually listens for. Big type - it is read inside a VR
headset through a browser overlay.
"""
from src.ui.cheatsheet import build_cheatsheet_html


def _page():
    return build_cheatsheet_html(
        end_keywords="goodbye, bye, good-bye",
        quest_phrase="what's the plan")


class TestCheatsheet:

    def test_live_phrases_appear(self):
        html = _page()
        assert "goodbye" in html
        assert "what&#x27;s the plan" in html or "what's the plan" in html

    def test_summary_recall_is_documented(self):
        html = _page().lower()
        assert "summary" in html and "recap" in html

    def test_vision_phrases_present_and_nothing_the_code_does_not_do(self):
        # The page once promised a bare "Vision" word and a
        # "Listen" pause; neither exists in the server or the scripts. The
        # phrases shown are the ones is_vision_request() matches.
        from src.conversation.conversation import is_vision_request
        html = _page()
        for phrase in ("look at this", "check it out", "take a look", "what do you see"):
            assert phrase in html, phrase
            assert is_vision_request(f"hey, {phrase}"), phrase
        assert "Listen" not in html
        assert ">Vision<" not in html

    def test_who_speaks_first_follows_the_greeting_setting(self):
        # With automatic_greeting off the player speaks first; the page
        # must not say "They speak first" regardless.
        quiet = build_cheatsheet_html(end_keywords="goodbye", quest_phrase="q",
                                      npc_greets=False)
        greets = build_cheatsheet_html(end_keywords="goodbye", quest_phrase="q",
                                       npc_greets=True)
        assert "they wait for your first words" in quiet
        assert "They greet you first" in greets

    def test_follow_and_moves_are_documented(self):
        # the phrases a player says; the model writes the tokens, so the page shows
        # words, never brackets
        html = _page()
        for phrase in ("follow me", "stay here", "stop following", "take a seat", "get in the power armor", "have a drink"):
            assert phrase in html, phrase
        assert "[follow]" not in html and "[sit]" not in html

    def test_a_goodbye_inside_a_sentence_is_documented(self):
        # the words end it when said as a goodbye; the page must not promise they end it anywhere
        html = _page()
        assert "Any of these words ends it." not in html
        assert "said as a goodbye" in html and "Inside a longer sentence" in html

    def test_the_warning_that_the_scripts_stopped_is_documented(self):
        # heard in the headset, it has to be on the page too: what it means and what to do
        html = _page()
        assert "scripts have stopped" in html and "do not save" in html and "earlier save" in html
        assert "three beeps" in html and "One beep" in html

    def test_someone_with_a_job_staying_is_documented(self):
        # asked along, a settler with a job stays: the page must not promise they come
        assert "Someone with a job stays" in _page() and "have to be at work" in _page()

    def test_radio_features_present(self):
        html = _page().lower()
        assert "vertibird" in html
        assert "handset" in html

    def test_vr_sized_type(self):
        # The whole point: readable in a headset. Base font must be large.
        html = _page()
        assert "font-size" in html

    def test_multiple_end_keywords_render(self):
        html = build_cheatsheet_html(
            end_keywords="goodbye,bye ,  good bye",
            quest_phrase="q")
        assert "bye" in html and "good bye" in html

    def test_all_end_keywords_render_not_just_four(self):
        # The list was capped at 4; a config can have more goodbye variants
        # and the page must show every word that works.
        html = build_cheatsheet_html(
            end_keywords="one, two, three, four, five, six, seven",
            quest_phrase="q")
        for word in ("one", "two", "three", "four", "five", "six", "seven"):
            assert word in html, word

    def test_handset_instructions_cover_dialing_and_getting_one(self):
        # An operator answers the handset (radio_operator.py); the page used
        # to say the channel opened silent and that no name reached the pilot.
        # The handset is handed over out of the vault and made at a chemistry
        # station: the page no longer sends anyone to the console for it.
        html = _page()
        assert "operator" in html.lower()
        assert "Clearing the channel" in html
        assert "since Mantella started" not in html
        assert "additem" not in html
        assert "chemistry station" in html

    def test_an_addon_section_is_shown_after_the_rest(self):
        html = build_cheatsheet_html(end_keywords="goodbye", quest_phrase="q", extra_sections=[
            ("extras", "Extras", [("Wave", "Say it & they wave.", ["wave at me"])])])
        assert '<section id="extras"><h2>Extras</h2>' in html
        assert html.index('id="everyday"') < html.index('id="extras"')
        assert "wave at me" in html and "Say it &amp; they wave." in html

    def test_spoken_vertibird_destination_is_documented(self):
        # Any settlement or map marker; the pilot reads it back
        # and a short "ready" / "take off" sets the course.
        html = _page()
        assert "Fly somewhere" in html
        assert "take us to" in html and "ready" in html
        low = html.lower()
        assert "reads it back" in low
        assert "own settlements" in low

    def test_reading_aloud_is_documented(self):
        html = _page()
        assert "Read it out" in html and "read this out" in html and "go on" in html

    def test_the_pilots_knowledge_is_documented(self):
        html = _page()
        assert "Ask the pilot" in html
        assert "where can we fly?" in html
        assert "distance and bearing" in html

    def test_without_an_addon_there_is_no_extra_section(self):
        html = build_cheatsheet_html(end_keywords="goodbye", quest_phrase="q")
        assert html.count("<section") == 1

    def test_blank_quest_phrase_omits_the_row(self):
        # A blanked phrase disables the feature - advertising a default
        # that no longer works would be worse than saying nothing.
        html = build_cheatsheet_html(end_keywords="goodbye",
                                     quest_phrase="")
        assert "Mission rundown" not in html
