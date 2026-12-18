"""A Soundex-style key for names heard by speech-to-text, shared by the transcriber's name fix and the
recollection lookup: Curie, Currie, Kerry and Curry share one key, and so do Ann and Anne."""


def sound_key(word: str) -> str:
    """C, K and Q sound alike; repeats merge across vowels too ("Oakes" and "Oaks" are one sound)."""
    w = "".join(ch for ch in (word or "").lower() if ch.isalpha())
    if not w:
        return ""
    w = w.replace("ph", "f")
    first = "k" if w[0] in "ckq" else w[0]
    codes = {**dict.fromkeys("bfpv", "1"), **dict.fromkeys("cgjkqsxz", "2"), **dict.fromkeys("dt", "3"),
             "l": "4", **dict.fromkeys("mn", "5"), "r": "6"}
    out, last = [], codes.get(w[0], "")
    for ch in w[1:]:
        code = codes.get(ch, "")
        if code and code != last:
            out.append(code)
        if ch not in "hw":
            last = code
    merged = [c for i, c in enumerate(out) if i == 0 or c != out[i - 1]]
    return (first + "".join(merged) + "000")[:4]
