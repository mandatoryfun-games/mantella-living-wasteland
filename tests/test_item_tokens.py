"""[use: ...] / [give: ...] in a companion's line: consume or hand over a
carried item. Parsed with the wear tokens, but never through the outfit planner."""
from src.http.communication_constants import communication_constants as cc
from src.inventory_context import extract_wear_tokens, is_item_action, ITEM_RULE
from src.llm.output.sentence_accumulator import sentence_accumulator


def test_use_and_give_become_item_actions():
    text, actions = extract_wear_tokens("Here [give: Stimpak x4], you look rough. [use: Nuka-Cola]")
    assert text == "Here , you look rough." or "Stimpak" not in text
    ids = [a["identifier"] for a in actions]
    assert ids == [f"{cc.ACTION_NPC_GIVE_PREFIX}Stimpak", f"{cc.ACTION_NPC_USE_PREFIX}Nuka-Cola"]
    assert all(is_item_action(i) for i in ids)


def test_eat_and_drink_are_use():
    _, actions = extract_wear_tokens("[eat: Iguana on a Stick] [drink: Purified Water]")
    assert [a["identifier"] for a in actions] == [f"{cc.ACTION_NPC_USE_PREFIX}Iguana on a Stick",
                                                  f"{cc.ACTION_NPC_USE_PREFIX}Purified Water"]


def test_wear_is_still_an_outfit_action():
    _, actions = extract_wear_tokens("[wear: Vault Suit]")
    assert not is_item_action(actions[0]["identifier"])


def test_a_bare_word_use_is_not_a_token():
    text, actions = extract_wear_tokens("What use is that to me?")
    assert actions == [] and text == "What use is that to me?"


def test_the_stream_lifts_the_new_tokens_too():
    assert sentence_accumulator.TOKEN.search("sure [give: Stimpak] there")
    assert sentence_accumulator.TOKEN.search("[drink: Nuka-Cola]")


def test_rule_mentions_both():
    assert "[use:" in ITEM_RULE and "[give:" in ITEM_RULE
    # a companion may say she is drinking without the token: the rule says the token is the act
    assert "only way it happens" in ITEM_RULE and "same reply" in ITEM_RULE


def test_healing_the_player_is_a_give():
    """"Curie, can you heal me?" got "Just a little pinch. [use: Stimpak] There, all better!" - and the game
    healed Curie. [use:] is the speaker treating themselves; the player is healed by handing one over."""
    assert "only ever treats YOU" in ITEM_RULE and "[give: Stimpak]" in ITEM_RULE


def test_wear_parser_sends_items_straight_and_outfits_through_the_planner(monkeypatch):
    from src.llm.output.wear_parser import wear_parser
    from src import outfit_orders
    planned = []
    monkeypatch.setattr(outfit_orders, "plan_and_send", lambda speaker, actions: planned.extend(actions) or actions)
    content = type("C", (), {})()
    content.text = "Take this [give: Stimpak] and let me change [wear: Vault Suit]"
    content.actions = []
    content.speaker = type("S", (), {"get_custom_character_value": lambda self, k: ""})()
    settings = type("St", (), {})()
    wear_parser().modify_sentence_content(content, None, settings)
    ids = [a["identifier"] for a in content.actions]
    assert f"{cc.ACTION_NPC_GIVE_PREFIX}Stimpak" in ids
    assert [a["identifier"] for a in planned] == [f"{cc.ACTION_NPC_EQUIP_PREFIX}Vault Suit"]


def test_a_seated_speaker_may_give_but_not_use():
    from src.llm.output.wear_parser import wear_parser
    content = type("C", (), {})()
    content.text = "[use: Stimpak] [give: RadAway]"
    content.actions = []
    content.speaker = type("S", (), {"get_custom_character_value": lambda self, k: ""})()
    wear_parser(blocked_reason="seated aboard").modify_sentence_content(content, None, type("St", (), {})())
    assert [a["identifier"] for a in content.actions] == [f"{cc.ACTION_NPC_GIVE_PREFIX}RadAway"]


class TestOncePerGift:
    """One hand-over can arrive as several identical notices; it must be told once, or the NPC thanks twice."""

    def test_identical_gift_notices_collapse(self):
        from src.flight_events import once_per_gift
        ev = ["The player handed Cait: Deathclaw Steak."] * 4 + ["Cait used Beer.", "Cait used Beer."]
        assert once_per_gift(ev) == ["The player handed Cait: Deathclaw Steak.", "Cait used Beer.", "Cait used Beer."]

    def test_different_gifts_stay(self):
        from src.flight_events import once_per_gift
        ev = ["The player handed Cait: Beer.", "The player handed Nick Valentine: Fusion Cell x20.",
              "The player took from Cait: Beer."]
        assert once_per_gift(ev) == ev


class TestItemAtEndOfReply:
    """A closing [use: ...] token belongs to the speaker who wrote it, not to another NPC, and is no outfit order."""

    def test_labels_are_read_from_the_whole_stream_not_per_chunk(self):
        # a group reply on one line, several speakers each with a token: per-chunk labels gave one
        # speaker's token to the next (a name split across chunks was misread) and the wrong NPC
        # undressed. The writer must not depend on where the chunks break.
        from src.llm.output.sentence_accumulator import sentence_accumulator
        reply = ("Piper: Finally. I can't wait to get out of this clanking tin can. [remove: armour] Deacon: I'm "
                 "already in my \"fancy\" clothes. Heather: Give it a rest, Deacon. I'm getting this gear off the "
                 "second we're safe. [remove: armour]")
        for chunks in ([reply], [w + " " for w in reply.split(" ")], [reply[i:i + 5] for i in range(0, len(reply), 5)],
                       [reply[i:i + 3] for i in range(0, len(reply), 3)]):
            toks = []
            a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append, names=["Piper", "Deacon", "Heather"])
            for c in chunks:
                a.accumulate(c)
            assert toks == ["[remove: armour]", "[remove: armour]"]
            assert a.token_speakers == ["Piper", "Heather"], chunks[:3]

    def test_a_pass_before_the_token_does_not_move_it_to_the_passing_speaker(self):
        # "[pass]" was taken out of the chunk before the tokens were lifted, so every token after it sat five
        # characters earlier than in the stream, and the label read there was the passing NPC's
        from src.llm.output.sentence_accumulator import sentence_accumulator
        for chunks in (["Piper: [pass]\nDeacon: [mood: amused] Fine, I'll go."],
                       ["Piper: [pa", "ss]\nDeacon: [mood: amused] Fine, I'll go."]):
            toks = []
            a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append, names=["Piper", "Deacon"])
            for c in chunks:
                a.accumulate(c)
            assert toks == ["[mood: amused]"] and a.token_speakers == ["Deacon"], chunks

    def test_only_the_conversation_names_count_as_labels(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        toks = []
        a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append, names=["Cait", "Pilot Reyes"])
        a.accumulate("Cait: Fine. Here's the thing: [give: Stimpak] Reyes: Copy that. [wear: Flight Helmet]")
        assert a.token_speakers == ["Cait", "Reyes"]
        # without names the old behaviour: any label-shaped text counts, the caller resolves it
        toks = []
        a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append)
        a.accumulate("Cait: Fine. Here's the thing: [give: Stimpak]")
        assert a.token_speakers == ["Here's the thing"]

