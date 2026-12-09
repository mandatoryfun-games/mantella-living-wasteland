"""What an NPC is wearing and carrying.

Papyrus reads the actor's worn apparel and equipped weapon and sends a compact
string per NPC. Fallout 4 layers armour pieces over an outfit, so both can be
present; either can also be absent, and "nothing" is a real answer."""


class TestOutfit:

    def test_no_data_gives_nothing(self):
        from src.worn_context import describe_worn
        assert describe_worn("") == ""
        assert describe_worn(None) == ""

    def test_clothing_alone(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:Blue Vault Suit")
        assert "Blue Vault Suit" in out

    def test_armour_over_clothing_is_layered(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:Vault Suit|armor:Leather Chest Piece,Leather Left Arm")
        assert "Vault Suit" in out
        assert "Leather Chest Piece" in out and "Leather Left Arm" in out

    def test_wearing_nothing_is_stated_plainly(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:").lower()
        assert "nothing" in out or "no clothes" in out

    def test_headwear_included(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:Vault Suit|head:Newsboy Cap")
        assert "Newsboy Cap" in out

    def test_third_person_headwear_says_their_not_your(self):
        # "Bruno Flagg is wearing ... on your head" - the head clause was
        # hardcoded second-person even when describing someone else.
        from src.worn_context import describe_worn
        out = describe_worn("body:Vault Suit|head:Newsboy Cap", subject="Bruno Flagg")
        assert "your" not in out.lower()
        assert "their head" in out


class TestWeapon:

    def test_equipped_weapon_named(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:Vault Suit|weapon:10mm Pistol")
        assert "10mm Pistol" in out

    def test_no_weapon_is_not_invented(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:Vault Suit")
        assert "weapon" not in out.lower() or "unarmed" in out.lower()

    def test_weapon_without_clothes_still_works(self):
        from src.worn_context import describe_worn
        out = describe_worn("body:|weapon:Combat Knife")
        assert "Combat Knife" in out


class TestSafety:

    def test_malformed_input_never_raises(self):
        from src.worn_context import describe_worn
        for raw in ("garbage", "|||", "body", "armor:", ":", "weapon"):
            assert isinstance(describe_worn(raw), str)
