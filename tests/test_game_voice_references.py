"""OmniVoice references built from the game's own voice lines.

A follower's reference on the server can be a single short clip, and
OmniVoice clones whatever it is handed - a short, shouty or reverby clip
drags the whole voice. Celebrity clips cannot be
shipped, but every player owns the game's voice archives, so the fix is a
tool that builds each follower's reference from that player's own
`Fallout4 - Voices.ba2`: calm, complete lines, joined into ~16 s.

Everything the tool parses is exercised here on synthetic bytes (no game
files): the BA2 index, the FUZE wrapper, the localised string table, the INFO
response data with its face-archetype emotion keyword, and the line chooser.
The sound itself is decoded and levelled in the server's own process, with no
ffmpeg program: those tests run with nothing on the PATH.
"""
import io
import pathlib
import struct
import wave

import pytest

from src import game_voice_references as gvr
from src.game_voice_references import Line

ROOT = pathlib.Path(__file__).resolve().parents[1]
NUL = bytes([0])


# --- synthetic file builders -------------------------------------------------

def make_ba2(files: dict[str, bytes]) -> bytes:
    """A minimal GNRL BA2: header, 36-byte entries, blobs, name table."""
    names = list(files)
    header_len = 24
    entries_len = 36 * len(names)
    data_off = header_len + entries_len
    blobs, offsets, cur = [], [], data_off
    for n in names:
        offsets.append(cur)
        blobs.append(files[n])
        cur += len(files[n])
    name_table_off = cur
    out = bytearray()
    out += b"BTDX" + struct.pack("<I4sIQ", 1, b"GNRL", len(names), name_table_off)
    for n, off in zip(names, offsets):
        out += struct.pack("<IIIIQIII", 0, 0, 0, 0, off, 0, len(files[n]), 0)
    for b in blobs:
        out += b
    for n in names:
        enc = n.encode()
        out += struct.pack("<H", len(enc)) + enc
    return bytes(out)


def make_fuz(audio: bytes, lip: bytes = b"L" * 10) -> bytes:
    return b"FUZE" + struct.pack("<II", 1, len(lip)) + lip + audio


def make_ilstrings(strings: dict[int, str]) -> bytes:
    data = bytearray()
    directory = []
    for sid, s in strings.items():
        enc = s.encode() + NUL
        directory.append((sid, len(data)))
        data += struct.pack("<I", len(enc)) + enc
    out = struct.pack("<II", len(strings), len(data))
    for sid, off in directory:
        out += struct.pack("<II", sid, off)
    return out + bytes(data)


def sub(sig: bytes, payload: bytes) -> bytes:
    return sig + struct.pack("<H", len(payload)) + payload


def record(sig: bytes, formid: int, body: bytes, flags: int = 0) -> bytes:
    return sig + struct.pack("<IIIIHH", len(body), flags, formid, 0, 0, 0) + body


def grup(inner: bytes) -> bytes:
    return b"GRUP" + struct.pack("<IIiIHH", 24 + len(inner), 0, 0, 0, 0, 0) + inner


def make_esm(infos: dict[int, list[tuple[int, int]]], keywords: dict[int, str],
             masters: list[str] = ()) -> bytes:
    """A TES4 header naming the masters, INFO records with one TRDA (emotion
    keyword formid) + NAM1 (string id) per response inside a group, and the
    KYWD records the emotions name."""
    header = sub(b"HEDR", struct.pack("<fII", 1.0, 0, 0))
    for m in masters:
        header += sub(b"MAST", m.encode() + NUL) + sub(b"DATA", struct.pack("<Q", 0))
    out = bytearray(record(b"TES4", 0, header))
    for fid, edid in keywords.items():
        out += record(b"KYWD", fid, sub(b"EDID", edid.encode() + NUL))
    inner = bytearray()
    for fid, responses in infos.items():
        body = bytearray(sub(b"ENAM", struct.pack("<I", 4)))
        for i, (emotion, sid) in enumerate(responses, start=1):
            body += sub(b"TRDA", struct.pack("<IIIII", emotion, i, 0x100, 0xFFFFFFFF, 0xFFFFFFFF))
            body += sub(b"NAM1", struct.pack("<I", sid))
            body += sub(b"NAM2", NUL)
        inner += record(b"INFO", fid, bytes(body))
    out += grup(bytes(inner))
    return bytes(out)


def make_wav(path, seconds: float, rate: int = 24000, amplitude: int = 8000):
    n = int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{n}h", *([amplitude, -amplitude] * (n // 2) + [0] * (n % 2))))


# --- parsers -------------------------------------------------------------------

class TestArchive:

    def test_index_names_offsets_and_sizes(self):
        b = make_ba2({r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_1.fuz": b"one",
                      r"Sound\Voice\Fallout4.esm\NPCFPiper\00079222_1.fuz": b"three"})
        entries = gvr.ba2_index(io.BytesIO(b))
        assert [e.name for e in entries] == [r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_1.fuz",
                                             r"Sound\Voice\Fallout4.esm\NPCFPiper\00079222_1.fuz"]
        assert gvr.ba2_read(io.BytesIO(b), entries[1]) == b"three"

    def test_not_a_general_archive_is_empty(self):
        b = b"BTDX" + struct.pack("<I4sIQ", 1, b"DX10", 0, 24)
        assert gvr.ba2_index(io.BytesIO(b)) == []

    def test_voice_files_are_grouped_by_info_formid_and_response(self):
        b = make_ba2({r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_1.fuz": b"a",
                      r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_2.fuz": b"b",
                      r"Sound\Voice\Fallout4.esm\NPCFPiper\00079222_1.fuz": b"c"})
        entries = gvr.ba2_index(io.BytesIO(b))
        files = gvr.voice_files(entries, "npcfcait")
        assert sorted(files) == [(0x79221, 1), (0x79221, 2)]

    def test_fuz_wrapper_is_stripped_to_the_audio(self):
        assert gvr.fuz_audio(make_fuz(b"RIFFxxxx")) == b"RIFFxxxx"

    def test_a_bare_xwm_passes_through(self):
        assert gvr.fuz_audio(b"RIFFxxxx") == b"RIFFxxxx"


class TestStrings:

    def test_ilstrings_are_length_prefixed_and_nul_terminated(self):
        table = gvr.parse_ilstrings(make_ilstrings({7: "I've got your back.", 9: "Aye."}))
        assert table == {7: "I've got your back.", 9: "Aye."}


class TestInfoRecords:

    KW = {0xD755D: "AnimFaceArchetypeNeutral", 0xFA84A: "AnimFaceArchetypeAngry"}

    def test_each_response_carries_its_emotion_and_text_id(self):
        esm = make_esm({0x79221: [(0xD755D, 7), (0xFA84A, 9)], 0x79222: [(0xFFFFFFFF, 11)]}, self.KW)
        got = gvr.info_responses(esm, {0x79221, 0x79222})
        assert got[0x79221] == [(0xD755D, 7), (0xFA84A, 9)]
        assert got[0x79222] == [(0xFFFFFFFF, 11)]

    def test_only_wanted_records_are_returned(self):
        esm = make_esm({0x79221: [(0xD755D, 7)], 0x79222: [(0xD755D, 8)]}, self.KW)
        assert list(gvr.info_responses(esm, {0x79222})) == [0x79222]

    def test_dlc_files_are_named_by_local_id_and_match_the_plugins_own_records(self):
        # DLCCoast's INFO 0101AEF9 is voiced as ...\0001AEF9_1.fuz: the file
        # name drops the load-order byte. A record the DLC merely overrides
        # from its master (00xxxxxx) must not be taken for the DLC's own.
        esm = make_esm({0x0101AEF9: [(0xD755D, 7)], 0x0001AEF9: [(0xFA84A, 9)]},
                       self.KW, masters=["Fallout4.esm"])
        got = gvr.info_responses(esm, {0x0001AEF9})
        assert got == {0x0001AEF9: [(0xD755D, 7)]}

    def test_base_game_records_have_no_load_order_byte(self):
        esm = make_esm({0x79221: [(0xD755D, 7)]}, self.KW, masters=[])
        assert gvr.info_responses(esm, {0x79221}) == {0x79221: [(0xD755D, 7)]}
        assert gvr.plugin_master_count(esm) == 0

    def test_emotion_names_come_from_the_keyword_records(self):
        esm = make_esm({}, self.KW)
        names = gvr.keyword_names(esm)
        assert names[0xD755D] == "AnimFaceArchetypeNeutral"
        assert gvr.emotion_of(0xFFFFFFFF, names) == "none"
        assert gvr.emotion_of(0xFA84A, names) == "Angry"

    def test_a_dlc_line_names_its_emotion_through_the_master(self):
        # The face archetypes are Fallout4.esm keywords; a DLC record points
        # at them by the master's formid, so the master's KYWDs are needed.
        b = make_ba2({r"Sound\Voice\DLCCoast.esm\DLC03MaleOldLongfellow\0001AEF9_1.fuz": make_fuz(b"RIFF1")})
        entries = gvr.ba2_index(io.BytesIO(b))
        dlc = make_esm({0x0101AEF9: [(0xD755D, 7)]}, {}, masters=["Fallout4.esm"])
        master = make_esm({}, self.KW)
        lines = gvr.lines_for(entries, "dlc03maleoldlongfellow", dlc,
                              {7: "Somethin' ain't right here, feel it in my bones."}, masters=[master])
        assert [l.emotion for l in lines] == ["Neutral"]

    def test_a_mods_own_text_keeps_its_windows_1252_characters(self):
        # A mod that is not localized stores the line in NAM1 as the Creation Kit wrote it: Windows-1252.
        # Read as UTF-8, its non-breaking space became U+FFFD, which the Windows console cannot print -
        # the whole build stopped at that voice.
        body = sub(b"TRDA", struct.pack("<IIIII", 0xD755D, 1, 0x100, 0xFFFFFFFF, 0xFFFFFFFF))
        body += sub(b"NAM1", b"A doc said I should try some\xa0ground bloodleaf \x96 for the snoring." + NUL)
        esm = record(b"TES4", 0, sub(b"HEDR", struct.pack("<fII", 1.0, 0, 0))) + grup(record(b"INFO", 0x801, body))
        got = gvr.info_responses(esm, {0x801}, localized=False)
        text = got[0x801][0][1]
        assert text == "A doc said I should try some\xa0ground bloodleaf – for the snoring."
        text.encode("cp1252")                       # printable on the Windows console

    def test_a_mods_utf8_text_stays_utf8(self):
        body = sub(b"TRDA", struct.pack("<IIIII", 0xD755D, 1, 0x100, 0xFFFFFFFF, 0xFFFFFFFF))
        body += sub(b"NAM1", "Café au lait, if you please.".encode() + NUL)
        esm = record(b"TES4", 0, sub(b"HEDR", struct.pack("<fII", 1.0, 0, 0))) + grup(record(b"INFO", 0x801, body))
        assert gvr.info_responses(esm, {0x801}, localized=False)[0x801][0][1] == "Café au lait, if you please."

    def test_lines_join_files_text_and_emotion(self):
        b = make_ba2({r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_1.fuz": make_fuz(b"RIFF1"),
                      r"Sound\Voice\Fallout4.esm\NPCFCait\00079221_2.fuz": make_fuz(b"RIFF2")})
        entries = gvr.ba2_index(io.BytesIO(b))
        esm = make_esm({0x79221: [(0xD755D, 7), (0xFA84A, 9)]}, self.KW)
        lines = gvr.lines_for(entries, "npcfcait", esm, {7: "I've got your back, you've got mine.", 9: "Die!"})
        assert [(l.formid, l.index, l.text, l.emotion) for l in lines] == [
            (0x79221, 1, "I've got your back, you've got mine.", "Neutral"),
            (0x79221, 2, "Die!", "Angry")]


# --- choosing ------------------------------------------------------------------

def line(text, emotion="none", duration=4.0, formid=1, index=1):
    return Line(formid=formid, index=index, text=text, emotion=emotion, entry=None, duration=duration)


class TestChoosingLines:

    def test_shouts_short_lines_and_anger_are_rejected(self):
        assert gvr.line_score(line("Die, you bastard!")) is None
        assert gvr.line_score(line("Aye.")) is None
        assert gvr.line_score(line("I am going to tear you apart, do you hear me", emotion="Angry")) is None
        assert gvr.line_score(line("I am going to tear you apart, do you hear me", emotion="Irritated")) is None
        assert gvr.line_score(line("I am going to tear you apart, do you hear me", emotion="Disgust")) is None

    def test_calm_full_sentences_score_and_neutral_beats_amused(self):
        neutral = gvr.line_score(line("Bein' out here with you makes me glad I left the Combat Zone.", "Neutral"))
        untagged = gvr.line_score(line("Bein' out here with you makes me glad I left the Combat Zone.", "none"))
        amused = gvr.line_score(line("Bein' out here with you makes me glad I left the Combat Zone.", "Amused"))
        assert neutral is not None and untagged is not None and amused is not None
        assert neutral >= untagged > amused

    def test_too_long_and_too_short_clips_are_rejected(self):
        ok = "Only thing better than gettin' pissed is pickin' a fight, am I right"
        assert gvr.line_score(line(ok, duration=1.2)) is None
        assert gvr.line_score(line(ok, duration=9.0)) is None
        assert gvr.line_score(line(ok, duration=4.0)) is not None

    def test_chooser_fills_the_target_with_distinct_records_and_stops(self):
        pool = [line(f"This is a perfectly ordinary sentence number {i} for the record.",
                     "Neutral", duration=3.0, formid=i) for i in range(20)]
        chosen = gvr.choose_lines(pool, target_seconds=12.0)
        assert 12.0 <= sum(l.duration for l in chosen) <= 12.0 + 3.0
        assert len({l.formid for l in chosen}) == len(chosen)

    def test_chooser_prefers_the_best_scored_lines(self):
        good = line("A steady sentence about the road ahead and the weather today.", "Neutral", 3.0, formid=1)
        meh = line("A steady sentence about the road ahead and the weather today.", "Sarcastic", 3.0, formid=2)
        chosen = gvr.choose_lines([meh, good], target_seconds=3.0)
        assert chosen == [good]

    def test_a_line_that_says_a_name_is_not_preferred(self):
        # Reference lines are transcribed by Whisper on the server; proper
        # nouns it cannot spell hurt more than they help.
        plain = gvr.line_score(line("There's nothing I like more than a quiet walk and a full bottle.", "none"))
        named = gvr.line_score(line("There's nothing Preston likes more than a quiet walk in Sanctuary.", "none"))
        assert plain > named


# --- assembling ----------------------------------------------------------------

class TestAssembling:

    def test_clips_are_joined_with_a_gap(self, tmp_path):
        a, b = tmp_path / "a.wav", tmp_path / "b.wav"
        make_wav(a, 1.0)
        make_wav(b, 2.0)
        out = tmp_path / "ref.wav"
        gvr.concat_wavs([a, b], out, gap_seconds=0.5)
        with wave.open(str(out), "rb") as w:
            assert w.getframerate() == 24000 and w.getnchannels() == 1 and w.getsampwidth() == 2
            assert w.getnframes() == pytest.approx(24000 * 3.5, abs=2)

    def test_a_game_line_decodes_with_no_ffmpeg_installed(self, monkeypatch, tmp_path):
        """A player has no ffmpeg. A one-second tone in the left channel, the right silent, as the
        High-Fidelity Voices files are: it comes out 24 kHz mono at the left channel's full level."""
        import av  # noqa: F401  loaded before the PATH is emptied, as the server has it loaded
        audio = (ROOT / "tests" / "fixtures" / "audio" / "tone_left_440hz.xwm").read_bytes()
        monkeypatch.setenv("PATH", str(tmp_path))
        wav = gvr.decode_xwm(audio, tmp_path / "x.wav")
        with wave.open(str(wav), "rb") as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)
            assert w.getnframes() / 24000 == pytest.approx(1.0, abs=0.05)
            peak = max(abs(v) for (v,) in struct.iter_unpack("<h", w.readframes(w.getnframes())))
        assert peak > 10000            # 12000 went in; a downmix with the silent channel would halve it
        assert not (tmp_path / "x.xwm").exists()

    def test_the_joined_lines_are_levelled_with_no_ffmpeg_installed(self, monkeypatch, tmp_path):
        import av  # noqa: F401
        import math
        quiet = tmp_path / "ref.wav"
        with wave.open(str(quiet), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
            w.writeframes(b"".join(struct.pack("<h", int(300 * math.sin(2 * math.pi * 220 * n / 24000)))
                                    for n in range(24000 * 4)))
        monkeypatch.setenv("PATH", str(tmp_path))
        gvr.normalise(quiet)
        with wave.open(str(quiet), "rb") as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)
            peak = max(abs(v) for (v,) in struct.iter_unpack("<h", w.readframes(w.getnframes())))
        assert peak > 1500             # brought up towards -20 LUFS from a tone at about -40

    def test_duration_is_read_from_the_wav_header(self, tmp_path):
        p = tmp_path / "d.wav"
        make_wav(p, 3.25)
        assert gvr.wav_seconds(p) == pytest.approx(3.25, abs=0.001)


# --- the follower set ----------------------------------------------------------

class TestFollowerSet:

    @pytest.mark.private_files
    def test_every_default_follower_voice_is_a_verified_reference_name(self):
        manifest = {l.strip() for l in (ROOT / "data" / "tts_reference_manifest.txt").read_text().splitlines()}
        for voice, plugin, archive in gvr.FOLLOWER_VOICES:
            assert voice in manifest, voice
            assert plugin.lower().endswith(".esm") and archive.endswith(".ba2")

    def test_the_named_companions_are_all_there(self):
        voices = {v for v, _, _ in gvr.FOLLOWER_VOICES}
        for v in ("npcfcait", "npcfpiper", "npcfcurie", "npcmnickvalentine", "npcmprestongarvey",
                  "npcmpaladindanse", "npcmx6-88", "robotmrhandy", "npcmhancock", "npcmmaccready",
                  "npcmdeacon", "npcmstrong", "dlc03maleoldlongfellow", "dlc04npcmgage"):
            assert v in voices, v

    def test_cli_parses_a_voice_list_and_output_folder(self):
        args = gvr.parse_args(["--data", r"D:\x\Data", "--out", r"D:\refs", "--voice", "npcfcait",
                               "--voice", "npcfpiper", "--seconds", "14"])
        assert args.voices == ["npcfcait", "npcfpiper"] and args.seconds == 14.0
        args = gvr.parse_args(["--data", r"D:\x\Data", "--out", r"D:\refs", "--followers"])
        assert args.followers and args.voices == []


# --- mod voices and MO2 sources -------------------------------------

def make_mod_esp(infos: dict[int, list[tuple[int, str]]], masters: list[str] = ("Fallout4.esm",)) -> bytes:
    """A NOT-localized plugin: NAM1 holds the text itself, as in most mods."""
    header = sub(b"HEDR", struct.pack("<fII", 1.0, 0, 0))
    for m in masters:
        header += sub(b"MAST", m.encode() + NUL) + sub(b"DATA", struct.pack("<Q", 0))
    out = bytearray(record(b"TES4", 0, header))
    inner = bytearray()
    own = len(masters) << 24
    for fid, responses in infos.items():
        body = bytearray()
        for i, (emotion, text) in enumerate(responses, start=1):
            body += sub(b"TRDA", struct.pack("<IIIII", emotion, i, 0x100, 0xFFFFFFFF, 0xFFFFFFFF))
            body += sub(b"NAM1", text.encode() + NUL)
        inner += record(b"INFO", own | fid, bytes(body))
    out += grup(bytes(inner))
    return bytes(out)


class TestModVoices:

    def test_a_mod_plugin_carries_its_text_in_the_record(self):
        esp = make_mod_esp({0x812: [(0xFFFFFFFF, "Hi.")]})
        assert not gvr.is_localized(esp)
        assert gvr.info_responses(esp, {0x812}, localized=False) == {0x812: [(0xFFFFFFFF, "Hi.")]}

    def test_mod_lines_join_files_and_inline_text(self):
        esp = make_mod_esp({0x812: [(0xFFFFFFFF, "I sing at the Dugout on Fridays, you should come.")]})
        ba2 = make_ba2({"Sound\\Voice\\Darlene.esm\\VanessaNPCF\\00000812_1.fuz": make_fuz(b"RIFFxx")})
        entries = gvr.ba2_index(io.BytesIO(ba2))
        lines = gvr.lines_for(entries, "vanessanpcf", esp, {}, plugin="Darlene.esm", localized=False)
        assert [(l.formid, l.text) for l in lines] == [(0x812, "I sing at the Dugout on Fridays, you should come.")]

    def test_voice_files_scoped_to_the_plugin(self):
        # a mod voicing a vanilla voice type names the files by ITS records
        ba2 = make_ba2({"Sound\\Voice\\Fallout4.esm\\NPCFCait\\00079221_1.fuz": b"a",
                        "Sound\\Voice\\SomeMod.esp\\NPCFCait\\00000812_1.fuz": b"b"})
        entries = gvr.ba2_index(io.BytesIO(ba2))
        assert set(gvr.voice_files(entries, "npcfcait", "Fallout4.esm")) == {(0x79221, 1)}
        assert set(gvr.voice_files(entries, "npcfcait", "SomeMod.esp")) == {(0x812, 1)}
        assert len(gvr.voice_files(entries, "npcfcait")) == 2

    def test_the_first_copy_of_a_file_wins(self):
        a = gvr.Ba2Entry("sound\\voice\\fallout4.esm\\npcfcait\\00079221_1.fuz", 0, 0, 1, archive="hifi")
        b = gvr.Ba2Entry("sound\\voice\\fallout4.esm\\npcfcait\\00079221_1.fuz", 0, 0, 1, archive="vanilla")
        assert gvr.voice_files([a, b], "npcfcait")[(0x79221, 1)].archive == "hifi"

    def test_voice_types_are_the_folder_names(self):
        ba2 = make_ba2({"Sound\\Voice\\3DNPC_FO4.esp\\f3DNPC_Voice01\\00000812_1.fuz": b"a",
                        "Sound\\Voice\\3DNPC_FO4.esp\\f3DNPC_Voice02\\00000813_1.fuz": b"b"})
        assert gvr.voice_types_in(gvr.ba2_index(io.BytesIO(ba2))) == ["f3dnpc_voice01", "f3dnpc_voice02"]


class TestRepeats:

    def test_a_repeated_sentence_is_taken_once(self):
        # Darlene's "You... you're a Courser" sat in ten records and filled a whole clip
        same = [Line(0x800 + i, 1, "You... you're a Courser. Jesus. I ain't done anything.", "none", None, 4.0)
                for i in range(10)]
        other = [Line(0x900, 1, "I sing at the Dugout on Fridays, you should come by.", "none", None, 4.0)]
        chosen = gvr.choose_lines(same + other, 16.0)
        assert len(chosen) == 2


class TestMo2Sources:

    def _profile(self, tmp_path, mods, plugins):
        mo2 = tmp_path / "mo2"
        prof = mo2 / "profiles" / "P"
        prof.mkdir(parents=True)
        (mo2 / "overwrite").mkdir()
        (prof / "modlist.txt").write_text("\n".join("+" + m for m in mods), encoding="utf-8")
        (prof / "plugins.txt").write_text("\n".join("*" + x for x in plugins), encoding="utf-8")
        data = tmp_path / "Data"
        data.mkdir()
        return mo2, data

    def test_a_later_plugins_archive_wins(self, tmp_path):
        # Hi-Fi's archives load with plugins placed before UFO4P: UFO4P's fixed lines still win
        mo2, data = self._profile(tmp_path, ["UFO4P", "HiFi"], ["HighFidelityVoices01.esp", "Unofficial Fallout 4 Patch.esp"])
        (data / "Fallout4 - Voices.ba2").write_bytes(b"")
        for mod, name, plug in (("HiFi", "HighFidelityVoices01 - Voices_en.ba2", "HighFidelityVoices01.esp"),
                                ("UFO4P", "Unofficial Fallout 4 Patch - Main.ba2", "Unofficial Fallout 4 Patch.esp")):
            d = mo2 / "mods" / mod
            d.mkdir(parents=True)
            (d / name).write_bytes(b"")
            (d / plug).write_bytes(b"TES4" + struct.pack("<III", 0, 1, 0))   # master-flagged
        src = gvr.Mo2Sources(mo2, "P", data)
        assert [a.name for a in src.archives()] == ["Fallout4 - Voices.ba2", "HighFidelityVoices01 - Voices_en.ba2",
                                                    "Unofficial Fallout 4 Patch - Main.ba2"]

    def test_a_plugin_is_found_in_the_highest_priority_mod(self, tmp_path):
        mo2, data = self._profile(tmp_path, ["High", "Low"], ["Darlene.esm"])
        for mod in ("High", "Low"):
            (mo2 / "mods" / mod).mkdir(parents=True)
            (mo2 / "mods" / mod / "Darlene.esm").write_bytes(b"TES4" + struct.pack("<III", 0, 1, 0))
        assert gvr.Mo2Sources(mo2, "P", data).plugin("Darlene.esm").parent.name == "High"

    def test_cli_takes_mo2_and_mod_voices(self):
        args = gvr.parse_args(["--data", r"D:\x", "--out", r"D:\r", "--mo2", r"D:\MO2", "--profile", "P",
                               "--mod-voices", "Darlene.esm", "--mod-voices", "3DNPC_FO4.esp"])
        assert args.mo2 and args.profile == "P" and args.mod_voices == ["Darlene.esm", "3DNPC_FO4.esp"]


class TestModTextOnTheConsole:
    """A mod's lines can carry Windows-1252 characters in its string table, and the console prints
    in a code page that cannot show every character; either stopped a whole build before."""

    def test_a_string_table_in_windows_1252_keeps_its_characters(self):
        raw = b"Nice\xa0day \x96 isn't it?"
        enc = raw + b"\0"
        table = struct.pack("<II", 1, 4 + len(enc)) + struct.pack("<II", 5, 0) + struct.pack("<I", len(enc)) + enc
        assert gvr.parse_ilstrings(table) == {5: "Nice\xa0day \u2013 isn't it?"}

    def test_a_line_the_console_cannot_show_does_not_stop_the_build(self):
        stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        gvr.console_safe(stream)
        print("odd text \ufffd \u4e2d", file=stream)        # raised UnicodeEncodeError before
        stream.flush()
        assert b"odd text" in stream.buffer.getvalue()
