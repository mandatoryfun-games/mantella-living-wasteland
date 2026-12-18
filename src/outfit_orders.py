"""Clothing changes sent to the game on their own, addressed to one actor.

Until scripts v77 an outfit change could only ride on a spoken sentence and
landed on whoever spoke it. Two things followed: when the player spoke before
"fine, I'll put my armour back on" was sent, the sentence was dropped and the
change with it - the companion stayed as they were while believing they had
dressed - and in a group a change decided by the server could have no line of
that companion's to ride on at all.

Orders wait here and go out with the NEXT reply of any kind to the game
(`mantella_outfit_refs` / `mantella_outfit_actions`, read by
MantellaConversation.ContinueConversation), each with the actor's reference
id. The game says it understands them by sending `mantella_outfit_orders_ok`
in its context; older scripts do not, and the sentence route stays in use.

Also kept here, because every route needs it: what the outfit code knows
about each companion between polls - indoors or not, the last proper outfit,
whether a bare body is their own choice, when the server last changed their
clothes.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

import src.utils as utils

logger = utils.get_logger()

KEY_SUPPORTED = "mantella_outfit_orders_ok"
KEY_ITEMS_SUPPORTED = "mantella_item_orders_ok"         # scripts v97: [use:]/[give:] as addressed orders
KEY_REPLY_REFS = "mantella_outfit_refs"
KEY_REPLY_ACTIONS = "mantella_outfit_actions"
KEY_ACTOR_UNDER_COVER = "mantella_actor_under_cover"      # 1 under a roof, 0 open sky, -1 / absent unknown

_lock = threading.Lock()
_orders: list[tuple[int, str]] = []
_supported = False


_items_supported = False


def set_supported(value: bool) -> None:
    global _supported
    _supported = bool(value)


def set_items_supported(value: bool) -> None:
    global _items_supported
    _items_supported = bool(value)


def items_supported() -> bool:
    return _items_supported


def supported() -> bool:
    return _supported


def signed_ref(full_ref_id: str | None) -> int | None:
    """The reference id as Papyrus holds it: a signed 32-bit integer (FF...
    references are negative there)."""
    try:
        value = int(str(full_ref_id), 16)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return value - 0x100000000 if value >= 0x80000000 else value


# a move ordered from the player's own words, by actor: the model's tag for the same
# move in the reply that follows is the same order - sent once (the game may have taken the first already)
_SPOKEN_HOLD_SECONDS = 30.0
_spoken: dict = {}


def file_orders(full_ref_id: str | None, identifiers: list[str], who: str = "", spoken: bool = False) -> bool:
    """Queue actions for one actor. False when they cannot be addressed (no
    reference id, or the game's scripts do not take orders)."""
    ref = signed_ref(full_ref_id)
    if ref is None or not _supported or not identifiers:
        return False
    now = time.monotonic()
    if spoken:
        for ident in identifiers:
            _spoken[(ref, ident)] = now
    else:
        identifiers = [i for i in identifiers if now - _spoken.get((ref, i), -1e9) > _SPOKEN_HOLD_SECONDS]
        if not identifiers:
            logger.log(23, f"Order for {who or full_ref_id} already sent from the player's words - not again")
            return True
    with _lock:
        for ident in identifiers:
            # the same token written twice in one reply ("[remove: armour] ...
            # [remove: armour]") queued the order twice; once is the order
            if (ref, ident) not in _orders:
                _orders.append((ref, ident))
    if who:
        state_for(who).last_change_at = time.monotonic()
    for ident in identifiers:
        logger.log(23, f"Outfit order for {who or full_ref_id}: {ident}")
    return True


def take_orders() -> list[tuple[int, str]]:
    with _lock:
        out = list(_orders)
        _orders.clear()
    return out


def put_back(orders: list[tuple[int, str]]) -> None:
    """A reply that carried orders was thrown away before it was sent."""
    if orders:
        with _lock:
            _orders[0:0] = orders


def attach(reply: dict) -> dict:
    """Add the waiting orders to a reply on its way to the game."""
    if not isinstance(reply, dict) or not _supported:
        return reply
    orders = take_orders()
    if orders:
        reply[KEY_REPLY_REFS] = [ref for ref, _ in orders]
        reply[KEY_REPLY_ACTIONS] = [ident for _, ident in orders]
    return reply


def detach(reply: dict) -> None:
    """Take the orders off a reply that will not be sent, back into the queue."""
    if not isinstance(reply, dict) or KEY_REPLY_REFS not in reply:
        return
    put_back(list(zip(reply.pop(KEY_REPLY_REFS), reply.pop(KEY_REPLY_ACTIONS, []))))


@dataclass
class OutfitState:
    under_cover: bool | None = None       # the game's roof check, None = unknown
    last_outfit: str = ""                 # last proper body garment seen on them
    chose_bare: bool = False              # took their clothes off by their own [remove: ...]
    # The garment they took off, until a reading shows them without it. The game request that
    # carries the order back was built before it landed, so its worn list still names the
    # garment - that reading cleared chose_bare and the server dressed them again 20 s later.
    chose_bare_from: str = ""
    skimpy_since_indoors: bool = False    # swimwear put on while under a roof
    last_change_at: float = 0.0           # monotonic time of the last change this server made
    bare_since: float | None = None


@dataclass
class _States:
    by_name: dict[str, OutfitState] = field(default_factory=dict)
    in_settlement: bool = False
    settlement: str = ""


_states = _States()


def state_for(name: str) -> OutfitState:
    return _states.by_name.setdefault(name, OutfitState())


def place() -> tuple[bool, str]:
    return _states.in_settlement, _states.settlement


def set_place(in_settlement: bool, settlement: str) -> None:
    _states.in_settlement = bool(in_settlement)
    _states.settlement = settlement or ""


_notes: list[str] = []


def add_note(text: str) -> None:
    """Something a companion must be told on the next prompt (what a change
    really did). The context drains these into its in-game events."""
    if text:
        with _lock:
            _notes.append(text)


def take_notes() -> list[str]:
    with _lock:
        out = list(_notes)
        _notes.clear()
    return out


def plan_and_send(speaker, actions: list[dict]) -> list[dict]:
    """A companion's own [wear: ...] / [remove: ...], made safe and sent.

    "All armour" on or off goes through the planner (src/outfit_plan.py) so
    it cannot end on a bare body; a named armour piece gets a layer under
    it. The result goes out as addressed orders when the game takes them -
    then nothing is returned - and otherwise comes back for the caller to
    put on a sentence, as before v77."""
    from src.http.communication_constants import communication_constants as cc
    from src.inventory_context import ARMOUR_KEYWORD, clothing_slots, slot_tag, with_underlayer
    from src import outfit_plan
    from src.radio_contacts import FULL_REF_ID_KEY
    get = getattr(speaker, "get_custom_character_value", None)
    worn = inventory = ref = None
    if callable(get):
        try:
            worn, inventory, ref = get(cc.KEY_ACTOR_WORN), get(cc.KEY_ACTOR_INVENTORY), get(FULL_REF_ID_KEY)
        except Exception as e:      # a MagicMock speaker in tests, a missing table
            logger.debug(f"outfit plan skipped: {e}")
    worn = worn if isinstance(worn, str) else None
    inventory = inventory if isinstance(inventory, str) else None
    name = str(getattr(speaker, "prompt_name", "") or getattr(speaker, "name", "") or "")
    st = state_for(name)
    # the same token twice in one line ("[remove: armour] ... [remove: armour]")
    # was planned twice: "taken off all your armour and all your armour"
    idents = list(dict.fromkeys(a.get("identifier", "") for a in actions))
    equip, unequip = cc.ACTION_NPC_EQUIP_PREFIX, cc.ACTION_NPC_UNEQUIP_PREFIX
    all_on, all_off = f"{equip}{ARMOUR_KEYWORD}", f"{unequip}{ARMOUR_KEYWORD}"
    if worn is not None:
        slots = clothing_slots()
        body = outfit_plan.worn_body(worn)

        def is_garment(ident: str) -> bool:
            tag = slot_tag(ident[len(equip):], slots) if ident.startswith(equip) else ""
            return bool(tag) and not tag.startswith("armour piece")

        planned: list[str] = []
        helmet_on = bool(re.search(r"(^|\|)head:[^|]*(helmet|helm|mask)", worn, re.IGNORECASE))
        armour_on = bool(outfit_plan.worn_armour(worn)) or helmet_on
        for i, ident in enumerate(idents):
            if ident == all_off and not armour_on:
                # Already off. A model can keep writing [remove: armour] for
                # several lines after the one that did it: nothing is sent, and
                # the NPC is told it is done. Not when a garment follows: putting
                # on a bathrobe adds this step itself, and the NPC would be told
                # to leave out a token it never wrote.
                if not any(is_garment(later) for later in idents[i + 1:]):
                    add_note(f"{name}: your armour is off already - leave [remove: armour] out of your lines.")
                continue
            if ident.startswith(equip) and body and ident[len(equip):].lower() == body.lower():
                add_note(f"{name}: you have your {body} on already - no [wear: ...] needed.")
                continue
            if ident == all_off and not any(is_garment(later) for later in idents[i + 1:]):
                # Armour off with nothing named to change into: end in a full outfit.
                # Swimwear only at a settlement: Papyrus reports every interior as "under a
                # roof", and a raider dungeon must not end in a bikini.
                plan = outfit_plan.disarm(worn, inventory, st.last_outfit,
                                          bool(st.under_cover) and place()[0], slots)
                if not plan:
                    add_note(f"{name}: your armour stays on - you have nothing else to wear under it.")
                elif len(plan) > 1:
                    add_note(f"{name}: with the armour off you have {outfit_plan.describe(plan[1:])}, "
                             f"so that you are properly dressed.")
                planned.extend(plan)
            elif ident == all_on:
                plan = outfit_plan.rearm(worn, inventory, slots, explicit=True)
                if not plan and body and not outfit_plan.carries_plates(inventory, slots):
                    add_note(f"{name}: you carry no armour pieces - you are still in your {body}.")
                elif not plan and body:
                    add_note(f"{name}: your armour does not fit over your {body} and you carry nothing it "
                             f"does fit over - you are still in your {body}, without the armour.")
                planned.extend(plan)
            else:
                if body and ident.lower() == f"{unequip}{body}".lower():
                    st.chose_bare = True        # their own choice; not for the server to undo
                    st.chose_bare_from = body
                planned.append(ident)
        idents = planned
    out = [{"identifier": i} for i in idents]
    if worn is not None:
        try:
            out = with_underlayer(out, worn, inventory)
        except Exception as e:
            logger.debug(f"underlayer check skipped: {e}")
    if not out:
        return []
    st.last_change_at = time.monotonic()
    # What was acted on, said back once: a model that never hears its
    # [wear: ...] took effect writes it again on the next line.
    # asked for, not "done": the game confirms each change itself ("X equipped Y"),
    # and an NPC told "done" again and again while the change kept failing believed it
    add_note(f"{name}: asked for - {outfit_plan.describe([a['identifier'] for a in out])}. Do not write it "
             f"again; the game reports it when it has happened. If nothing changes, you may not have it.")
    if file_orders(ref if isinstance(ref, str) else None, [a["identifier"] for a in out], name):
        return []
    return out


def drop_pending(reason: str) -> None:
    """Orders and notes left when a conversation ends belong to it: the end reply carries
    none, and the next conversation - maybe in a settlement, maybe without that companion -
    would act on them."""
    with _lock:
        dropped = len(_orders), len(_notes)
        _orders.clear()
        _notes.clear()
    if any(dropped):
        logger.info(f"Outfit: {dropped[0]} order(s) and {dropped[1]} note(s) dropped ({reason})")


def reset_for_tests() -> None:
    global _supported
    with _lock:
        _orders.clear()
        _notes.clear()
    _spoken.clear()
    _supported = False
    _states.by_name.clear()
    _states.in_settlement = False
    _states.settlement = ""
