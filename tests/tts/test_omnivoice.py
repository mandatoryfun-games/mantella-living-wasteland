"""OmniVoice (OmniSkyrim server) backend - payload order, SSE parsing, fallback.

Everything runs offline: the server is mocked. The live contract was
established by scratch/ab_test_tts.py against jagerius/OmniSkyrim on :7860 -
a plain Gradio app, so the flow is queue (/gradio_api/call/generate_audio),
read the SSE result, fetch the wav.

The dangerous server behaviour these tests pin down: a reference the server
cannot find does NOT error - it silently synthesises with a default male
voice, so a female companion can come out a man.
"""
from src.tts.omnivoice import build_generate_payload, parse_sse_result


class TestPayloadShape:

    def test_positional_order_matches_gradio_info(self):
        data = build_generate_payload("Hello there.", "rand_f03.wav")
        # /gradio_api/info order: model_choice, text, language, speaker_audio,
        # prefix_audio, e1..e8, vq_single, fmax, pitch_std, speaking_rate,
        # dnsmos_ovrl, speaker_noised, cfg_scale, top_p, top_k, min_p,
        # linear, confidence, quadratic, job_id, randomize_seed, unconditional_keys
        assert len(data) == 29
        assert data[1] == "Hello there."
        assert data[2] == "en"
        assert data[3] == "rand_f03.wav"
        assert data[18] is False          # speaker_noised
        assert data[27] is False          # randomize_seed - reproducible takes

    def test_pitch_std_pinned_to_the_listening_test_winner(self):
        # Server default renders flat; 45/70/100 were auditioned on several
        # companion voices and 70 won.
        data = build_generate_payload("x", "y.wav")
        assert data[15] == 70.0

    def test_defaults_are_none_so_server_decides(self):
        data = build_generate_payload("x", "y.wav")
        # Every OTHER tuning knob is None - the server's defaults apply.
        assert all(v is None for i, v in enumerate(data)
                   if i not in (1, 2, 3, 15, 18, 26, 27))


class TestSseParsing:

    def test_file_url_extracted_from_complete_event(self):
        text = ('event: complete\n'
                'data: [{"path": "D:\\\\OmniSkyrim\\\\output_temp\\\\1\\\\x.wav",'
                ' "url": "http://host:7860/gradio_api/file=D:\\\\x.wav"}, 0.5]\n')
        assert parse_sse_result(text) == "http://host:7860/gradio_api/file=D:\\x.wav"

    def test_bare_path_becomes_file_url(self):
        text = 'event: complete\ndata: ["some/path.wav", 1.0]\n'
        assert parse_sse_result(text, base="http://h:7860") == \
            "http://h:7860/gradio_api/file=some/path.wav"

    def test_error_event_yields_none(self):
        assert parse_sse_result("event: error\ndata: null\n") is None

    def test_empty_stream_yields_none(self):
        assert parse_sse_result("") is None


class TestTextCleaning:

    def _bare(self):
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        return c

    def test_laugh_tags_become_omnivoices_laughter(self):
        # Auditioned on two companions: OmniVoice's own [laughter] is performed as a laugh, while [laugh] or
        # [chuckle] are read out as the word ("Chuckle, you actually pay for that?")
        c = self._bare()
        assert c._clean_text("You should have seen it. [laugh] Priceless.") == \
            "You should have seen it. [laughter] Priceless."
        assert c._clean_text("Nice one. [chuckle] Come on.") == "Nice one. [laughter] Come on."

    def test_every_auditioned_sound_goes_as_its_tag_or_its_written_form(self):
        # OmniVoice's tag where it has one; the written sound (auditioned at pitch_std 70, all passed but a sniff)
        # for the sounds it has no tag for
        c = self._bare()
        for tag, spoken in [("sigh", "[sigh]"), ("gasp", "[surprise-oh]"),
                            ("groan", "[dissatisfaction-hnn]"), ("cough", "Kh-khm"),
                            ("clear throat", "Ahem"), ("shush", "Shhh")]:
            out = c._clean_text(f"Before. [{tag}] After.")
            assert spoken in out, f"[{tag}] should go as {spoken!r}: {out!r}"

    def test_sniff_and_unknown_tags_are_stripped(self):
        c = self._bare()
        out = c._clean_text("It's nothing. [sniff] Just dust. [dramatic pause] *waves*")
        assert "[" not in out and "*" not in out
        assert "sniff" not in out.lower() and "pause" not in out.lower()


class TestVoiceResolution:

    def _bare(self):
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        return c

    def test_companion_resolves_to_voice_type_not_display_name(self):
        # The game sends voice=<display name>, in_game_voice=<voice type (form id)>.
        # The library names references by VOICE TYPE (npcf<name>.wav);
        # "<name>.wav" does not exist and the server silently speaks male.
        c = self._bare()
        got = c._resolve_reference("Piper", "NPCFPiper (0001928A)", None, None)
        assert got == "npcfpiper"

    def test_generic_npc_keeps_assigned_rand_voice(self):
        # The registry's persistent voices are rand_* and always exist -
        # they must beat the voice type or every settler collapses onto it.
        c = self._bare()
        got = c._resolve_reference("rand_f07", "FemaleBoston (00012345)", None, None)
        assert got == "rand_f07"

    def test_advanced_voice_model_wins_outright(self):
        c = self._bare()
        got = c._resolve_reference("Piper", "NPCFPiper (0001928A)", None, "SpecialVoice")
        assert got == "specialvoice"

    def test_gendered_fallback_when_nothing_given(self):
        c = self._bare()
        assert c._resolve_reference(None, None, None, None, gender=1).startswith("rand_f")


def test_reference_path_includes_the_voices_folder():
    # A bare filename NEVER resolves - the server silently synthesises a
    # RANDOM default voice per request (male one line, female the next).
    # Only "voices/<name>.wav" reaches the real file. Verified live: a bare
    # filename returns fast (fallback), the voices/ form takes far longer
    # (actual clone-prompt encoding).
    from src.tts.omnivoice import Omnivoice
    c = object.__new__(Omnivoice)
    assert c._reference_path("npcmmaccready") == "voices/npcmmaccready.wav"


class TestLoudness:

    def _convert(self, samples, tmp_path):
        import io, numpy as np, soundfile as sf
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        buf = io.BytesIO()
        sf.write(buf, np.asarray(samples, dtype=np.float32), 24000,
                 format="WAV", subtype="FLOAT")
        buf.seek(0)
        out = tmp_path / "g.wav"
        c._convert_to_16bit(buf, str(out))
        data, _ = sf.read(str(out))
        return data

    def test_typical_line_reaches_the_full_target(self, tmp_path):
        # Omni measures rms ~0.041. In game it needed about 20% more on
        # top of 0.112 -> 0.134. The full boost must
        # arrive - not get silently eaten by a peak cap.
        import numpy as np
        t = np.linspace(0, 1, 24000)
        quiet = 0.058 * np.sin(2 * np.pi * 220 * t)      # rms ~0.041
        data = self._convert(quiet, tmp_path)
        rms = float(np.sqrt(np.mean(np.square(data))))
        assert abs(rms - 0.134) < 0.015

    def test_peaky_line_still_gets_the_boost_without_clipping(self, tmp_path):
        # A line with tall transients: the body must still come UP to target
        # (soft limiter rounds the peaks) rather than the whole line staying
        # quiet because one spike hit the ceiling.
        import numpy as np
        t = np.linspace(0, 1, 24000)
        body = 0.058 * np.sin(2 * np.pi * 220 * t)
        body[1000:1100] = 0.69                            # transient spike
        data = self._convert(body, tmp_path)
        rms = float(np.sqrt(np.mean(np.square(data))))
        assert float(np.abs(data).max()) <= 0.999
        assert rms > 0.11, f"body stayed quiet: rms {rms:.3f}"


class TestManifestResolution:
    """data/tts_reference_manifest.txt lists the 415 references VERIFIED to
    exist on the server (built by fetching every one). With it,
    resolution can finally check availability like the other backends - a
    name not in the manifest means the random-default roulette, which is what
    'Settler' cycling male/female voices was."""

    def _bare(self, manifest):
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        c._manifest = set(manifest)
        return c

    def test_missing_voice_type_falls_to_gendered_rand(self):
        c = self._bare({"npcfpiper", "rand_f01", "rand_f07", "rand_m01"})
        got = c._resolve_reference("Settler", "MaleSettler (00012345)", None, None,
                                  gender=0)
        assert got == "rand_m01"

    def test_present_voice_type_still_wins(self):
        c = self._bare({"npcfpiper", "rand_f01"})
        got = c._resolve_reference("Piper", "NPCFPiper (0001928A)", None, None)
        assert got == "npcfpiper"

    def test_fallback_is_deterministic_per_character(self):
        # The same unknown settler must land on the same rand voice every
        # line - a stable voice, just not a curated one.
        c = self._bare({"rand_f01", "rand_f07", "rand_f19"})
        a = c._resolve_reference("Greta", "FemaleGhoul (00099999)", None, None, gender=1)
        b = c._resolve_reference("Greta", "FemaleGhoul (00099999)", None, None, gender=1)
        assert a == b and a.startswith("rand_f")

    def test_no_manifest_keeps_convention_behaviour(self):
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        c._manifest = set()
        got = c._resolve_reference("Piper", "NPCFPiper (0001928A)", None, None)
        assert got == "npcfpiper"

    def test_fallback_survives_a_restart(self):
        # hash() is salted per process; the pick must come from a stable
        # hash or the same settler changes voice every session.
        import zlib
        c = self._bare({"rand_f01", "rand_f07", "rand_f19"})
        got = c._resolve_reference("Greta", "FemaleGhoul (00099999)", None, None, gender=1)
        pool = sorted(["rand_f01", "rand_f07", "rand_f19"])
        assert got == pool[zlib.crc32(b"femaleghoul") % len(pool)]


def test_sse_url_never_uses_localhost():
    # Windows resolves localhost to ::1 first; the server binds IPv4 only,
    # and the fallback costs ~2s PER REQUEST. Discovered when the 5090 took
    # 6.1s/line of which 0.3s was generation.
    from src.tts.omnivoice import parse_sse_result
    text = 'event: complete\ndata: [{"url": "http://localhost:7860/gradio_api/file=x.wav"}, 1]\n'
    assert parse_sse_result(text) == "http://127.0.0.1:7860/gradio_api/file=x.wav"


class TestFastRoute:
    """POST /tts_to_audio (single request, wav bytes back) replaces the
    three-request Gradio flow when the server offers it - ~0.2-0.4s/line.
    Probed at startup; the Gradio path stays as fallback so servers without
    the route keep working."""

    def _bare(self, fast=True):
        from src.tts.omnivoice import Omnivoice
        c = object.__new__(Omnivoice)
        c._Omnivoice__base_url = "http://t:7860"
        c._manifest = set()
        c._last_voice = "rand_f22"
        c._loglevel = 10
        c._fast_route = fast
        return c

    def test_fast_payload_uses_stem_not_path(self):
        c = self._bare()
        p = c._fast_payload("Hello.", "rand_f22")
        assert p["speaker_wav"] == "rand_f22"      # stem - no folder, no .wav
        assert p["text"] == "Hello."
        assert p["pitch_std"] == 70.0

    def test_fast_route_used_when_available(self):
        from unittest.mock import MagicMock, patch
        from src.tts.omnivoice import Omnivoice
        c = self._bare(fast=True)
        ok = MagicMock(status_code=200, content=b"RIFF" + b"\x00" * 64)
        with patch("src.tts.omnivoice.requests.post", return_value=ok) as post, \
             patch.object(Omnivoice, "_convert_to_16bit"):
            c.tts_synthesize("Hello.", "out.wav", None)
        assert post.call_count == 1
        assert post.call_args.args[0].endswith("/tts_to_audio")

    def test_gradio_flow_when_route_absent(self):
        from unittest.mock import MagicMock, patch
        from src.tts.omnivoice import Omnivoice
        c = self._bare(fast=False)
        queued = MagicMock(status_code=200)
        queued.json.return_value = {"event_id": "e1"}
        sse = MagicMock(status_code=200,
                        text='event: complete\ndata: [{"url": "http://t:7860/f.wav"}, 1]\n')
        wav = MagicMock(status_code=200, content=b"RIFF" + b"\x00" * 64)
        with patch("src.tts.omnivoice.requests.post", return_value=queued) as post, \
             patch("src.tts.omnivoice.requests.get", side_effect=[sse, wav]), \
             patch.object(Omnivoice, "_convert_to_16bit"):
            c.tts_synthesize("Hello.", "out.wav", None)
        assert "gradio_api/call" in post.call_args.args[0]


def test_radio_flag_bandlimits_the_output(tmp_path):
    # A flagged line comes out telephone-banded: low rumble gone.
    import io, numpy as np, soundfile as sf
    from src.tts.omnivoice import Omnivoice
    c = object.__new__(Omnivoice)
    sr = 24000
    t = np.linspace(0, 1, sr)
    x = (0.05 * np.sin(2 * np.pi * 100 * t) + 0.05 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)
    buf = io.BytesIO(); sf.write(buf, x, sr, format="WAV", subtype="FLOAT"); buf.seek(0)
    out = tmp_path / "r.wav"
    c._convert_to_16bit(buf, str(out), radio=True)
    y, _ = sf.read(str(out))
    spec = np.abs(np.fft.rfft(y))
    freqs = np.fft.rfftfreq(len(y), 1 / sr)
    low = spec[(freqs > 80) & (freqs < 120)].max()
    mid = spec[(freqs > 950) & (freqs < 1050)].max()
    assert low < 0.2 * mid
