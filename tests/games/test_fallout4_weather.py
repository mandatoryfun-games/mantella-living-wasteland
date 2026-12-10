"""Fallout 4 has no snow.

The weather list was copied from Skyrim, where classification 3 is snowfall.
Fallout 4 reuses Bethesda's classification enum but never snows, so index 3 was
telling every NPC it was snowing - and they talked about it at length."""


class TestNoSnowInTheCommonwealth:

    def _fo4(self):
        from src.games.fallout4 import Fallout4
        return Fallout4

    def test_no_classification_claims_snow(self):
        for line in self._fo4().WEATHER_CLASSIFICATIONS:
            assert "snow" not in line.lower()

    def test_classification_three_describes_a_radstorm(self):
        """Every class-3 weather in the base game and both DLCs is a radstorm or
        irradiated dust - CommonwealthGSRadstorm, DLC03_RadStorm,
        DLC04NukaWorldDust - never snowfall."""
        cls = self._fo4().WEATHER_CLASSIFICATIONS
        assert len(cls) > 3
        low = cls[3].lower()
        assert "rad" in low
        assert "snow" not in low

    def test_the_real_classifications_still_describe_weather(self):
        cls = self._fo4().WEATHER_CLASSIFICATIONS
        assert "pleasant" in cls[0].lower()
        assert "overcast" in cls[1].lower()
        assert "rain" in cls[2].lower()
