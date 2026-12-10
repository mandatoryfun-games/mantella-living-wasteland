"""Ground place names in the game's own geography.

Asked where Med-Tek Research was, an NPC answered "Medford, north-west of
Oberland Station". Medford is not a Fallout 4 map location at all - Med-Tek sits
in Malden - and the bearing came from real Massachusetts, where Medford is
north-west of Boston. Nothing in the prompt carried the game's districts, so the
model filled the gap from the real world.
"""
from src.wiki.quest_context import QuestContextBuilder


MED_TEK_PAGE = """{{Infobox location
|games =FO4
|type =hospital
|map marker ='''Med-Tek Research'''
|part of =Malden
|crafting =Chemistry station
}}
Med-Tek Research is a location in the Commonwealth.
"""

OBERLAND_PAGE = """{{Infobox location
|games =FO4
|type =farm
|part of =The Commonwealth
}}
"""


def test_part_of_district_is_extracted():
    b = QuestContextBuilder()
    assert b._extract_part_of(MED_TEK_PAGE) == "Malden"


def test_generic_commonwealth_is_not_a_useful_district():
    b = QuestContextBuilder()
    assert b._extract_part_of(OBERLAND_PAGE) == ""


def test_missing_part_of_yields_nothing():
    b = QuestContextBuilder()
    assert b._extract_part_of("no infobox here") == ""


KNOWN = {"Mass Pike Interchange", "Med-Tek Research", "Goodneighbor", "Malden"}


def test_run_together_location_field_is_split_on_known_places():
    # The importer joined the location list with no separator, so the raw field
    # is "Mass Pike InterchangeMed-Tek ResearchGoodneighbor".
    b = QuestContextBuilder()
    got = b._split_locations(
        "Mass Pike InterchangeMed-Tek ResearchGoodneighbor",
        resolves=lambda n: n in KNOWN,
    )
    assert got == ["Mass Pike Interchange", "Med-Tek Research", "Goodneighbor"]


def test_unsplittable_field_is_left_alone():
    b = QuestContextBuilder()
    assert b._split_locations("Somewhere Unknown", resolves=lambda n: False) == [
        "Somewhere Unknown"
    ]


def test_location_line_names_the_district():
    b = QuestContextBuilder()
    line = b._location_line(
        "Mass Pike InterchangeMed-Tek ResearchGoodneighbor",
        resolves=lambda n: n in KNOWN,
        district_of=lambda n: "Malden" if n == "Med-Tek Research" else "",
    )
    assert line == (
        "Location: Mass Pike Interchange, Med-Tek Research (in Malden), Goodneighbor"
    )


def test_location_line_empty_for_no_location():
    b = QuestContextBuilder()
    assert b._location_line("", resolves=lambda n: False, district_of=lambda n: "") == ""


class TestWorldspaceQualifier:
    """The prompt's {location} says "Dalton Farm" and nothing says Far Harbor -
    so NPCs spoke as if in the Commonwealth, and the summarizer, knowing only
    "a bar" plus fog, invented a place name."""

    def test_location_gains_region_outside_the_commonwealth(self):
        from src.conversation.context import qualify_location
        assert qualify_location("Dalton Farm", "Far Harbor") == \
            "Dalton Farm (on the island of Far Harbor, Maine)"

    def test_commonwealth_needs_no_qualifier(self):
        from src.conversation.context import qualify_location
        assert qualify_location("Sanctuary Hills", "Commonwealth") == "Sanctuary Hills"

    def test_nuka_world_qualifier(self):
        from src.conversation.context import qualify_location
        assert qualify_location("Fizztop Grille", "Nuka-World") == \
            "Fizztop Grille (in the Nuka-World amusement park)"

    def test_unknown_or_empty_worldspace_changes_nothing(self):
        from src.conversation.context import qualify_location
        assert qualify_location("Dalton Farm", "") == "Dalton Farm"
        assert qualify_location("Dalton Farm", None) == "Dalton Farm"

    def test_location_already_naming_the_region_is_not_doubled(self):
        from src.conversation.context import qualify_location
        assert qualify_location("Far Harbor", "Far Harbor") == "Far Harbor"
