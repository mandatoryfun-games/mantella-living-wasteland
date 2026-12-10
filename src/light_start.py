"""A light start: the game sends who is in the conversation and nothing else, and the server completes it.

Started by voice, a conversation waited 7 to 10 s for the game's scripts to read every person's outfit, items,
stock and job and the whole place before a word could be answered (each answer from the engine is a frame away).
A light start (scripts v188) carries only each person's identity - ids, name, sex, race, voice - marked
mantella_actor_light, and a context marked mantella_light_start that holds this start's events alone.

What is missing is taken from what the game last sent in full: each person's details by their form id, and the
place if it was seen lately. Nothing is made up: a stranger has no outfit until the game says what they wear. The
full picture comes with the game's next request, built while the first line is spoken, and replaces all of this.
"""
from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable

from src.http.communication_constants import communication_constants as cc

KEY_ACTOR_LIGHT = "mantella_actor_light"
KEY_LIGHT_START = "mantella_light_start"
# (scripts v192) the light request packed: each person one line of text, all in one array, and this start's
# events in another. Built as a dictionary and eight values per person it took the game's scripts 0.6 s, every
# call a frame apart; this is two calls.
KEY_LIGHT_PEOPLE = "mantella_light_people"      # "base id|form id|sex|player (1/0)|race|voice|name" each
KEY_LIGHT_EVENTS = "mantella_light_events"
# (scripts v198) the aircraft as it is now - airborne, flying state, the pilot's chart - laid over the place remembered
KEY_LIGHT_AIRCRAFT = "mantella_light_aircraft"
_FIELDS = 7


def _person(line) -> dict | None:
    parts = str(line).split("|", _FIELDS - 1)           # the name comes last and may hold the mark itself
    if len(parts) != _FIELDS:
        return None
    try:
        return {cc.KEY_ACTOR_BASEID: int(parts[0]), cc.KEY_ACTOR_REFID: int(parts[1]),
                cc.KEY_ACTOR_GENDER: int(parts[2]), cc.KEY_ACTOR_ISPLAYER: parts[3].strip() == "1",
                cc.KEY_ACTOR_RACE: parts[4], cc.KEY_ACTOR_VOICETYPE: parts[5], cc.KEY_ACTOR_NAME: parts[6],
                KEY_ACTOR_LIGHT: True}
    except ValueError:
        return None


def unpack(request) -> bool:
    """Turns a packed light request into the light request apply() completes, in place. True when it was one."""
    if not isinstance(request, dict) or KEY_LIGHT_PEOPLE not in request:
        return False
    people = [p for p in (_person(line) for line in request.pop(KEY_LIGHT_PEOPLE) or []) if p]
    events = [str(e) for e in request.pop(KEY_LIGHT_EVENTS, None) or [] if e]
    aircraft = request.pop(KEY_LIGHT_AIRCRAFT, None)
    request[cc.KEY_ACTORS] = people
    request[cc.KEY_CONTEXT] = {KEY_LIGHT_START: True, cc.KEY_CONTEXT_INGAMEEVENTS: events}
    if isinstance(aircraft, dict) and aircraft:
        request[cc.KEY_CONTEXT][cc.KEY_CONTEXT_CUSTOMVALUES] = dict(aircraft)
    return True


# (scripts v199) where the player is, sent with the aircraft: a request without a full rebuild kept the place of the
# last full picture, and a flight landed where it took off
KEY_LOCATION_NOW = "mantella_location_now"


def lay_over(remembered: dict, sent: dict) -> dict:
    """The context remembered with what a request without a full rebuild sent laid over it: the custom values it
    carries (the aircraft as it is now, and where the player is) replace those remembered one by one, the rest stays
    as remembered."""
    merged = copy.deepcopy(remembered)
    now = sent.get(cc.KEY_CONTEXT_CUSTOMVALUES)
    if isinstance(now, dict) and now:
        values = merged.get(cc.KEY_CONTEXT_CUSTOMVALUES)
        values = dict(values) if isinstance(values, dict) else {}
        values.update(now)
        merged[cc.KEY_CONTEXT_CUSTOMVALUES] = values
        where = str(now.get(KEY_LOCATION_NOW) or "").strip()
        if where:
            merged[cc.KEY_CONTEXT_LOCATION] = where
    return merged

# what the character loader reads without asking whether it is there
_NEEDED = {cc.KEY_ACTOR_ISINCOMBAT: False, cc.KEY_ACTOR_ISENEMY: False, cc.KEY_ACTOR_RELATIONSHIPRANK: 0}
# never taken from an earlier conversation: where they stand and what they are doing now
_NOT_REMEMBERED = (cc.KEY_ACTOR_DISTANCE, cc.KEY_ACTOR_ISINCOMBAT, cc.KEY_ACTOR_ISENEMY)
_ACTOR_ABOARD = "mantella_actor_aboard"
# nor these of the place: true of that moment only. After a handset call the next start by voice was completed
# from the call's context - "this is a radio call" came with it, and the first words went down the line as a hail.
# The aircraft's state and whether it carried the player are of that moment too: remembered, a pilot who had landed
# was "in the air" at the next start by voice (the start carries none of the aircraft; the request after it does).
_OF_THAT_MOMENT = (cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL, cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_INCOMING,
                   cc.KEY_CONTEXT_IS_FLYING, cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE,
                   cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE, cc.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE,
                   cc.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB, cc.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION,
                   "mantella_vertibird_remaining", KEY_LOCATION_NOW, "mantella_vb_riders")


class LightStart:
    PLACE_SECONDS = 600.0       # the place as last sent in full stands in this long (ten minutes)
    MAX_PEOPLE = 256

    def __init__(self, now: Callable[[], float] = time.time):
        self._now = now
        self._lock = threading.Lock()
        self._people: dict[Any, dict] = {}                  # form id -> the actor as last sent in full
        self._place: tuple[dict, float] | None = None       # the context as last sent in full, and when

    def apply(self, request: dict) -> bool:
        """Completes a light request in place and remembers a full one. True when anything was completed."""
        if not isinstance(request, dict):
            return False
        unpack(request)
        completed = False
        actors = request.get(cc.KEY_ACTORS)
        with self._lock:
            if isinstance(actors, list):
                for i, actor in enumerate(actors):
                    if not isinstance(actor, dict):
                        continue
                    ref = actor.get(cc.KEY_ACTOR_REFID)
                    if actor.get(KEY_ACTOR_LIGHT):
                        actors[i] = self._complete(actor, self._people.get(ref))
                        completed = True
                    elif ref is not None:
                        if len(self._people) >= self.MAX_PEOPLE and ref not in self._people:
                            self._people.pop(next(iter(self._people)))
                        self._people[ref] = copy.deepcopy(actor)
            context = request.get(cc.KEY_CONTEXT)
            if isinstance(context, dict):
                if context.get(KEY_LIGHT_START):
                    request[cc.KEY_CONTEXT] = self._place_for(context)
                    completed = True
                elif context.get(cc.KEY_CONTEXT_LOCATION) is not None:
                    self._place = (copy.deepcopy(context), self._now())
        return completed

    @staticmethod
    def _complete(light: dict, remembered: dict | None) -> dict:
        out: dict = {}
        if remembered:
            out.update({k: copy.deepcopy(v) for k, v in remembered.items() if k not in _NOT_REMEMBERED})
            values = out.get(cc.KEY_ACTOR_CUSTOMVALUES)
            if isinstance(values, dict) and _ACTOR_ABOARD in values:
                # aboard the aircraft is of that moment: remembered, a pilot flying an hour ago was "aboard it" with
                # the player on the ground at the next start by voice
                out[cc.KEY_ACTOR_CUSTOMVALUES] = {k: v for k, v in values.items() if k != _ACTOR_ABOARD}
        out.update({k: v for k, v in light.items() if k != KEY_ACTOR_LIGHT})
        for key, default in _NEEDED.items():
            out.setdefault(key, default)
        return out

    def _place_for(self, light: dict) -> dict:
        events = list(light.get(cc.KEY_CONTEXT_INGAMEEVENTS) or [])
        own = {k: v for k, v in light.items() if k not in (KEY_LIGHT_START, cc.KEY_CONTEXT_INGAMEEVENTS)}
        if self._place is not None and self._now() - self._place[1] <= self.PLACE_SECONDS:
            merged = copy.deepcopy(self._place[0])
            values = merged.get(cc.KEY_CONTEXT_CUSTOMVALUES)
            if isinstance(values, dict):
                for key in _OF_THAT_MOMENT:
                    values.pop(key, None)
            merged = lay_over(merged, own)
            merged.update({k: v for k, v in own.items() if k != cc.KEY_CONTEXT_CUSTOMVALUES})
            merged[cc.KEY_CONTEXT_INGAMEEVENTS] = events
            return merged
        # the aircraft alone is no picture: standing as the whole set of custom values it would read as everything else
        # gone (a radio call in progress as ended) - with no place to lay it over, it is dropped
        own.pop(cc.KEY_CONTEXT_CUSTOMVALUES, None)
        own[cc.KEY_CONTEXT_INGAMEEVENTS] = events
        return own
