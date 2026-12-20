"""The shared header on the companion pages (src/ui/nav.py)."""
import re

from src.ui.nav import GROUPS, PAGES, nav_html, with_nav


def _links(bar: str) -> list:
    """The bar's links, in order: (address, the rest of the opening tag, the words)."""
    return re.findall(r'<a href="([^"]*)"([^>]*)>(?:<span aria-hidden="true">[^<]*</span>)?([^<]*)</a>',
                      bar.split("<nav")[1].split("</nav>")[0])


def test_every_page_linked_in_same_tab_and_current_marked():
    bar = nav_html("/roster/settler/00D157")
    for href, *_ in PAGES:
        assert f'href="{href}"' in bar
    assert "_blank" not in bar
    assert bar.count('aria-current="page"') == 1
    assert [href for href, tag, _ in _links(bar) if 'aria-current="page"' in tag] == ["/roster"]
    # and it looks the part: the bar's stylesheet fills in the link that is marked
    assert "nav.mantella-nav a[aria-current=page] {" in bar


def test_gradio_paths_with_query_marked():
    bar = nav_html("/diary")
    assert [href for href, tag, _ in _links(bar) if 'aria-current="page"' in tag] == ["/diary?__theme=dark"]
    assert 'aria-current=' not in nav_html("").split("<style>")[0]


def test_the_links_are_in_four_named_groups():
    # thirteen links in one line ran off a 1280 window and scrolled sideways: grouped, a group wraps whole
    bar = nav_html("/roster")
    assert [title for title, _ in GROUPS] == ["Start", "People", "In game", "Story"]
    # every page is in exactly one group, and the bar shows the groups in order under their names
    assert sorted(href for _, hrefs in GROUPS for href in hrefs) == sorted(href for href, *_ in PAGES)
    parts = bar.split('<div class="mt-nav-group" role="group"')[1:]
    assert len(parts) == len(GROUPS)
    for (title, hrefs), part in zip(GROUPS, parts):
        part = part.split("</div></div>")[0]
        assert f'<span class="mt-nav-label" id="mt-nav-group-{GROUPS.index((title, hrefs))}">{title}</span>' in part
        assert re.findall(r'<a href="([^"]*)"', part) == hrefs
    # no sideways scrolling: the groups wrap, a link's own words never do (how it sits in a window is in tests/ui)
    assert "overflow-x" not in bar and "flex-wrap: wrap" in bar and "white-space: nowrap" in bar


def test_no_link_of_the_bar_says_quest():
    words = {href: text for href, _, text in _links(nav_html("/setup"))}
    assert "quest" not in " ".join(words.values()).lower()


def test_the_bar_can_be_jumped_over():
    # the first thing the keyboard reaches is a link past the thirteen links, to a place that takes the focus
    bar = nav_html("/voices")
    assert bar.startswith('<a class="mt-skip" href="#mt-content">')
    assert bar.endswith('<div id="mt-content" tabindex="-1"></div>')


def test_the_gradio_pages_get_the_same_bar_without_a_box():
    # the settings and board pages showed the bar in Gradio's padded block
    import inspect
    import gradio as gr
    from src.ui.nav import NAV_CSS, NAV_ELEM_ID, nav_block
    with gr.Blocks(css=NAV_CSS) as demo:
        block = nav_block("/diary")
    assert block.elem_id == NAV_ELEM_ID and 'href="/diary?__theme=dark"' in block.value
    assert f"#{NAV_ELEM_ID}" in NAV_CSS and "padding: 0 !important" in NAV_CSS
    from src.ui import start_ui, settlement_board
    for mod in (start_ui, settlement_board):
        src = inspect.getsource(mod)
        assert "nav_block(" in src and "NAV_CSS" in src, mod.__name__


def test_with_nav_after_body_tag_only():
    page = "<html><head><title>x</title></head><body class='a'><main>hi</main></body></html>"
    out = with_nav(page, "/pilot")
    start = out.index("<body class='a'>") + len("<body class='a'>")
    # the bar first (its skip link, then its links), then the page as it was
    assert out[start:].startswith('<a class="mt-skip"') and out.index("<nav") < out.index("<main>hi</main>")
    assert out.endswith("<main>hi</main></body></html>")
    assert with_nav("<p>no body</p>", "/pilot") == "<p>no body</p>"


def test_the_three_gradio_pages_still_build(default_config, tmp_path, monkeypatch):
    # the bar's css goes into each Blocks: a bad string would take the page down at restart
    import gradio as gr
    from src.ui import settlement_board
    monkeypatch.setattr(settlement_board, "_get_db_path", lambda cfg: tmp_path / "conversations.db")
    assert isinstance(settlement_board.create_settlement_board(default_config), gr.Blocks)


def test_the_shared_theme_builds_and_the_board_uses_the_shared_palette(tmp_path):
    # "settlement board and radio contacts" looked like two different programs
    import gradio as gr
    from src.ui.nav import page_theme, PAGE_CSS, PAGE_BG, CARD_BG, CARD_BORDER
    theme = page_theme()
    assert isinstance(theme, gr.themes.Base)
    assert PAGE_BG in PAGE_CSS and "Segoe UI" in PAGE_CSS
    from src.ui.settlement_board import _build_board_html
    page = _build_board_html(tmp_path / "none.db")
    assert CARD_BG in page and CARD_BORDER in page and "Segoe UI" in page
    assert "Courier" not in page and "#0a0a0a" not in page
    # the contacts page shares the same values
    from src.ui.radio_contacts_page import build_contacts_html
    contacts = build_contacts_html({})
    assert CARD_BG in contacts and PAGE_BG in contacts and "Segoe UI" in contacts
