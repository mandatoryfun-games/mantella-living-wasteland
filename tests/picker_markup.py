"""Reads one of the pages' drop-downs (src/ui/picker.py) out of a page's HTML, for the tests of the pages:
what it would send, what it shows, and its choices - the questions a test used to ask of a <select>."""
import html
import json
import re


def read_picker(page: str, box_id: str) -> dict:
    """The drop-down whose text box has this id: {"name", "value", "shown", "groups": [[title, [[value, shown]]]],
    "flags"}. Choices kept once for many boxes (data-source) are read from the block they are in."""
    at = page.index(f"id='{box_id}' role='combobox'")
    start = page.rindex("<div class='mt-picker'", 0, at)
    opening = page[start:page.index(">", start)]
    block = page[start:page.index("role='listbox'", at)]
    carrier = re.search(r"<input type='hidden'([^>]*)>", block).group(1)
    name = re.search(r" name='([^']*)'", carrier)
    value = re.search(r" value='([^']*)'", carrier).group(1)
    box = block[block.index("<input type='text'"):]
    shown = re.search(r" value='([^']*)'", box).group(1)
    source = re.search(r"data-source='([^']*)'", opening)
    if source:
        data = page.split(f"<script type='application/json' id='{source.group(1)}'>")[1].split("</script>")[0]
    else:
        data = page[at:].split("<script type='application/json' class='mt-picker-data'>")[1].split("</script>")[0]
    return {"name": html.unescape(name.group(1)) if name else "", "value": html.unescape(value),
            "shown": html.unescape(shown), "groups": json.loads(data),
            "flags": set(re.findall(r"data-(free|submit|navigate)", opening)), "carrier": carrier}


def choices(picker: dict) -> list:
    """Every choice of a drop-down, in order: (value, how it is shown)."""
    return [(value, shown) for _, group in picker["groups"] for value, shown in group]
