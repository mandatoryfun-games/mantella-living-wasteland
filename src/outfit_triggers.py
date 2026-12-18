"""When a companion changes clothes without being asked.

Rules:
  1. inside a player settlement (safe) they may put on something casual, or
     just take their armour off;
  2. leaving the settlement they put combat gear back on if they carry it;
  3. weather, settlement only: rain gear if they have it - and only if the
     head slot is free, so a combat helmet is never swapped for a hat;
     clear sky, less.
And: never while in power armour - the frame locks the outfit.

The watch keeps its own last KNOWN state - settlement flag, settlement
name, weather kind - updated only on polls that are not suppressed
(combat, aboard the aircraft). A transition is whatever differs between
that and the current poll, so it survives suppression: a landing poll can
still count as airborne (the aboard debounce lags a few polls), and the flag
change would be consumed inside the suppressed window, so nobody was ever
told they had arrived. Flying settlement to
settlement is an arrival because the NAME changed. One shared watch
serves every conversation, so the cooldowns hold across them and a new
conversation inside a settlement does not re-offer within COOLDOWN.

Each trigger becomes ONE in-game event per companion with a pack, naming
what in it would fit; the companion decides in character and acts with
[wear: X] / [remove: armour] in its own line, or ignores it.

Further rules (src/outfit_plan.py has why):
  - a place has to HOLD: the game reported "Commonwealth" for single polls
    inside the settlement's own border, each one a "departure" that put the
    armour on and an "arrival" that took it off. A change of place counts
    once two polls HOLD_SECONDS apart agree with nothing else in between
    (scripts v77 also test the workshop's build area, not the map name);
  - swimwear, underwear and nightwear are named as "something comfortable"
    only to a companion under a roof (the game's roof check, v77);
  - the road re-arm is planned (outfit_plan.rearm), never the bare "all
    armour" keyword, and is done for every companion when the game takes
    addressed orders (src/outfit_orders.py);
  - stepping outside in swimwear put on indoors, proper clothes go back on;
  - a bare body the server's own changes left behind is dressed again.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.inventory_context import parse_inventory

COOLDOWN_SECONDS = 600.0
HOLD_SECONDS = 30.0
# Under a roof / out in the open has to hold this long before clothes follow it
# (a doorway is not a change of place; half a minute in the rain is too long).
COVER_HOLD_SECONDS = 10.0
# A bare body is dressed once it has stayed bare this long (the game needs a
# moment between an unequip and the equip that follows it) ...
BARE_GRACE_SECONDS = 20.0
# ... and only when this server changed their clothes within this window: a
# change made by another mod (its own reasons) is none of our business.
OWN_CHANGE_WINDOW = 180.0

CASUAL = re.compile(r"\b(bathrobe|robe|nightgown|nightwear|pajama|pyjama|dress|gown|shorts|underwear|"
                    r"bikini|lingerie|jeans|t-shirt|shirt|sweater|skirt|casual|summer|swimsuit|tank top|"
                    r"undershirt|flannel|slacks)\b", re.IGNORECASE)
RAIN = re.compile(r"\b(rain|raincoat|hood|hooded|fisherman|poncho|hat|cap|coat|duster|jacket|hazmat|gas mask)\b",
                  re.IGNORECASE)
COMBAT = re.compile(r"\b(armor|armour|helmet|helm|chest piece|torso|left arm|right arm|left leg|right leg|"
                    r"harness|bandolier|leather|metal|synth|combat|sturdy|heavy|marine|fatigues|military)\b",
                    re.IGNORECASE)


def weather_kind(text: str | None) -> str:
    """"rain", "radstorm", "clear" or "other" from the prompt's weather line."""
    t = (text or "").lower()
    if "radstorm" in t or "radiation storm" in t:
        return "radstorm"
    if "rain" in t:
        return "rain"
    if "clear" in t:
        return "clear"
    return "other"


def _apparel(raw: str | None) -> list[str]:
    return [name for name, _ in parse_inventory(raw).get("apparel", [])]


def candidates(raw: str | None, pattern: re.Pattern) -> list[str]:
    return [n for n in _apparel(raw) if pattern.search(n)]


def _listed(items: list[str]) -> str:
    if not items:
        return ""
    return " (you have " + ", ".join(items[:5]) + ")"


@dataclass
class Companion:
    name: str
    inventory: str | None
    in_power_armor: bool = False
    worn: str | None = None
    under_cover: bool | None = None      # the game's roof check; None = not known

    @property
    def head_free(self) -> bool:
        """Nothing on the head. The rain offer is only made then: a companion in a combat helmet is not to swap it for
        a hat because it drizzled."""
        for part in (self.worn or "").split("|"):
            k, _, v = part.partition(":")
            if k.strip().lower() == "head" and v.strip():
                return False
        return True


@dataclass
class OutfitTriggerWatch:
    cooldown: float = COOLDOWN_SECONDS
    hold: float = HOLD_SECONDS
    cover_hold: float = COVER_HOLD_SECONDS
    _last: dict[tuple[str, str], float] = field(default_factory=dict)
    # Actions the caller should queue alongside the events of the same
    # observe(): (companion name, action identifier). Leaving a settlement
    # re-arms deterministically - an offer tends to be answered with "we're
    # good to go" and no token - the event still goes so
    # the companion says a word about it. The caller decides whether the
    # queued action can safely ride on the next spoken line (one-on-one).
    pending_actions: list[tuple[str, str]] = field(default_factory=list)
    # A place seen but not yet held for `hold` seconds: (in settlement, name), since when.
    _candidate: tuple[bool, str] | None = None
    _candidate_since: float = 0.0
    # Per companion: the roof state that has held, the one waiting, since when; the body item last seen.
    _cover_known: dict[str, bool] = field(default_factory=dict)
    _cover_candidate: dict[str, tuple[bool, float]] = field(default_factory=dict)
    _last_body: dict[str, str] = field(default_factory=dict)
    _bare_tries: dict[str, int] = field(default_factory=dict)
    # Last state seen on an UNSUPPRESSED poll. None until the first one.
    _known_in: bool | None = None
    _known_where: str = ""
    _known_weather: str | None = None

    def _ready(self, kind: str, who: str, now: float) -> bool:
        last = self._last.get((kind, who))
        if last is not None and now - last < self.cooldown:
            return False
        self._last[(kind, who)] = now
        return True

    @staticmethod
    def _wearable_for_rain(c: Companion) -> list[str]:
        """Rain gear in the pack that is not on already."""
        on = (c.worn or "").lower()
        return [n for n in candidates(c.inventory, RAIN) if n.lower() not in on]

    def _held(self, current: tuple[bool, str], now: float) -> bool:
        """Seen on two polls `hold` apart with nothing else in between?"""
        if self.hold <= 0:
            return True
        if self._candidate != current:
            self._candidate, self._candidate_since = current, now
            return False
        return now - self._candidate_since >= self.hold

    def _learn(self, c: Companion, st, body: str, now: float) -> bool:
        """Carry one companion's roof state and outfit forward. True when
        they have just stepped out from under a roof (and it has held)."""
        from src.outfit_plan import is_skimpy
        stepped_out = False
        if c.under_cover is None:
            st.under_cover = None
        else:
            known = self._cover_known.get(c.name)
            if known is None:
                self._cover_known[c.name] = c.under_cover
            elif c.under_cover == known:
                self._cover_candidate.pop(c.name, None)
            else:
                waiting = self._cover_candidate.get(c.name)
                need = 0.0 if self.hold <= 0 else self.cover_hold
                if need <= 0 or (waiting and waiting[0] == c.under_cover and now - waiting[1] >= need):
                    self._cover_known[c.name] = c.under_cover
                    self._cover_candidate.pop(c.name, None)
                    stepped_out = known and not c.under_cover
                elif not waiting or waiting[0] != c.under_cover:
                    self._cover_candidate[c.name] = (c.under_cover, now)
            st.under_cover = self._cover_known.get(c.name)
        if c.worn is None:
            return stepped_out
        previous = self._last_body.get(c.name)
        if body:
            if not (st.chose_bare and st.chose_bare_from
                    and body.lower() == st.chose_bare_from.lower()):
                # the garment they took off still listed = a reading from before the order
                st.chose_bare = False
                st.chose_bare_from = ""
            st.bare_since = None
            self._bare_tries.pop(c.name, None)
            if is_skimpy(body):
                if previous is not None and previous.lower() != body.lower():
                    st.skimpy_since_indoors = bool(st.under_cover)
            else:
                st.skimpy_since_indoors = False
                st.last_outfit = body
        else:
            st.chose_bare_from = ""          # seen bare: whatever they put on next is new
            if st.bare_since is None:
                st.bare_since = now
        self._last_body[c.name] = body
        return stepped_out

    def observe(self, *, in_settlement: bool | None, weather: str | None,
                in_combat: bool, airborne: bool, now: float, location: str,
                companions: list[Companion], deterministic: bool = False,
                busy: frozenset[str] | set[str] = frozenset()) -> list[str]:
        """`deterministic`: the caller can carry out pending_actions for each
        companion (addressed orders, or a one-on-one). Without it a change is
        only asked for. `busy`: names an add-on activity is busy with (left to it)."""
        if in_combat or airborne or in_settlement is None:
            # Not a moment to change, and not a moment to learn from either:
            # the state carried over is what was true before the fight or
            # the flight, so the change shows on the first quiet poll after.
            return []
        from src import outfit_orders, outfit_plan
        where = location or ""
        # compared without case or spacing: the game reported "Sanctuary hills" one poll and
        # "Sanctuary Hills" the next, and that was a second arrival
        def key(name: str) -> str:
            return " ".join((name or "").casefold().split())
        current = (bool(in_settlement), key(where) if in_settlement else "")
        known = (self._known_in, key(self._known_where) if self._known_in else "")
        entered = left = False
        # nothing known yet (the server has just started): the place the player
        # is found in is where they ARE, not somewhere they have just come to
        found_here = self._known_in is None
        if self._known_in is not None and current == known:
            self._candidate = None
        elif self._held(current, now):
            entered = current[0] and (self._known_in is not True or key(self._known_where) != key(where))
            left = self._known_in is True and not current[0]
            # Learned now, so a second poll in the same place is not a second arrival.
            self._known_in = current[0]
            if current[0]:
                self._known_where = where
            self._candidate = None
        in_now = bool(self._known_in)
        outfit_orders.set_place(in_now, self._known_where if in_now else "")
        new_w = weather_kind(weather) if weather is not None else None
        old_w = self._known_weather
        weather_changed = new_w is not None and old_w is not None and new_w != old_w
        if new_w is not None:
            self._known_weather = new_w

        def comfortable(c: Companion, st) -> list[str]:
            # Swimwear, underwear and nightwear only for someone under a roof.
            return [n for n in candidates(c.inventory, CASUAL)
                    if st.under_cover or not outfit_plan.is_skimpy(n)]

        events: list[str] = []
        for c in companions:
            if not c.inventory or c.in_power_armor:
                continue
            st = outfit_orders.state_for(c.name)
            body = outfit_plan.worn_body(c.worn)
            stepped_out = self._learn(c, st, body, now)
            # Keyed by place as well: settlement B ten minutes after settlement
            # A is a new arrival, settlement A again is not.
            if entered and self._ready(f"settle:{key(where)}", c.name, now):
                if c.worn is not None and not outfit_plan.worn_armour(c.worn):
                    continue        # no armour on: nothing to take off, nothing to ask
                casual = comfortable(c, st)
                # An offer with "or stay as you are" was declined nearly every
                # time. A settlement is safe; the default is to take the armour off.
                arrived = "you are at" if found_here else "you have just arrived at"
                events.append(
                    f"{c.name}: {arrived} {where}, one of the player's settlements - a "
                    f"safe place, so take your armour off now: write [remove: armour] in your line"
                    + (f", and change into something comfortable if you like{_listed(casual)}" if casual else "")
                    + ". Say a word about it. Keep the armour on only if you have a reason, and say "
                    "the reason out loud.")
            elif left and self._ready("road", c.name, now):
                place = self._known_where or "the settlement"
                if deterministic:
                    # Done, not asked: an offer tends to be answered with
                    # "we're good to go" and no token. The event tells the
                    # companion what they have on, so they do not write a
                    # token for it as well.
                    plan = outfit_plan.rearm(c.worn, c.inventory)
                    if plan:
                        self.pending_actions.extend((c.name, a) for a in plan)
                        events.append(
                            f"{c.name}: you are leaving {place} for the open road, so your travelling "
                            f"gear is going back on as you walk - you have {outfit_plan.describe(plan)}. "
                            f"One line about it if you like, then carry on; write no [wear: ...] for it.")
                else:
                    gear = candidates(c.inventory, COMBAT)
                    # "[wear: armour]" puts every carried plate on; named pieces
                    # were listed five at a time and the model put on exactly
                    # those, the rest left in the pack.
                    events.append(
                        f"{c.name}: you are leaving {place} for the open road. "
                        f"Put your travelling gear back on now: write [wear: armour] for all your armour pieces"
                        f"{_listed(gear)}, plus [wear: item] for anything else - one line about it, then carry on. "
                        f"If it is already on, say nothing about it.")
            elif (deterministic and st.skimpy_since_indoors and (not body or outfit_plan.is_skimpy(body))
                  and (st.under_cover is False or not in_now)):
                # a state, not the one poll the roof reading flipped on: that
                # poll could go to an arrival or a departure, and leaving an interior settlement
                # for the open Commonwealth reads "unknown" (-1), so it never came at all
                plan = outfit_plan.covered_up(c.worn, c.inventory, st.last_outfit)
                st.skimpy_since_indoors = False
                if plan:
                    self.pending_actions.extend((c.name, a) for a in plan)
                    events.append(
                        f"{c.name}: you have stepped outside, so you have covered up again - you have "
                        f"{outfit_plan.describe(plan)}. No [wear: ...] needed; mention it or not, as you like.")
            elif (deterministic and c.worn is not None and not body and not st.chose_bare
                  and c.name not in busy and st.bare_since is not None
                  and now - st.bare_since >= BARE_GRACE_SECONDS
                  and st.last_change_at and now - st.last_change_at <= OWN_CHANGE_WINDOW
                  and self._bare_tries.get(c.name, 0) < 2):
                plan = outfit_plan.dress(c.worn, c.inventory, st.last_outfit, in_now)
                self._bare_tries[c.name] = self._bare_tries.get(c.name, 0) + 1
                st.bare_since = now
                if plan:
                    self.pending_actions.extend((c.name, a) for a in plan)
                    events.append(
                        f"{c.name}: the last change of clothes left you with nothing on, so you have "
                        f"dressed again - you have {outfit_plan.describe(plan)}. No [wear: ...] needed.")
            elif (in_now and self._known_weather in ("rain", "radstorm") and c.head_free
                  and (st.under_cover is False or (c.under_cover is None and weather_changed))
                  and self._wearable_for_rain(c) and self._ready("rain", c.name, now)):
                # Out in the rain with a bare head and something for it in the
                # pack. With the game's roof check (scripts v77) this is asked
                # whenever that is the case - stepping out into rain that was
                # falling all along, or the helmet coming off out there - and
                # never under a roof. Before that, a companion could stand in
                # the rain with a hat in the pack: the offer came only when the
                # weather CHANGED during the conversation. Without a
                # roof reading it still does.
                rain = self._wearable_for_rain(c)
                what = "raining" if self._known_weather == "rain" else "a radstorm"
                out_in_it = " and you are out in it" if st.under_cover is False else ""
                events.append(
                    f"{c.name}: it is {what} now{out_in_it}. If you carry anything for it{_listed(rain)}, "
                    f"this is the moment to put it on; say so if you do.")
            elif weather_changed and in_now:
                if new_w == "clear" and old_w in ("rain", "radstorm") and self._ready("clear", c.name, now):
                    casual = comfortable(c, st)
                    events.append(
                        f"{c.name}: the sky has cleared. Something lighter, if you like{_listed(casual)}; "
                        f"otherwise nothing to do.")
        if left:
            self._known_where = ""
        return events


_shared: OutfitTriggerWatch | None = None


def shared_watch() -> OutfitTriggerWatch:
    """One watch for the whole server: cooldowns and the last known place
    hold across conversations."""
    global _shared
    if _shared is None:
        _shared = OutfitTriggerWatch()
    return _shared
