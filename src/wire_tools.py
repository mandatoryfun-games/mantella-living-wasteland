"""Inspect and trim a recorded session.

A raw recording is mostly bulk. The game asks "is there a reply yet?" every
few seconds, so a five minute session is hundreds of identical
continue_conversation requests answered identically. None of that is
information, and it makes the file too large to keep as a test fixture.

Trimming collapses those runs and keeps everything else. The sequence is the
only reason the recording exists, so what survives is chosen to preserve it:
the first poll of a run (the one that produced the transition), the last
(whose reply ends the run), every request that is not a poll, and every
error, wherever it falls.

    python -m src.wire_tools recording.jsonl
    python -m src.wire_tools recording.jsonl --trim --out tests/recordings/radio-call.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from src.http.communication_constants import communication_constants as comm_consts
from src.wire_recorder import Exchange, load_recording

# The polling request. Everything else happens once and is always kept.
_POLL = comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION


def _request_type(exchange: Exchange) -> str:
    return exchange.request.get(comm_consts.KEY_REQUESTTYPE, "?")


def _reply_type(exchange: Exchange) -> str:
    return exchange.response.get(comm_consts.KEY_REPLYTYPE, "?")


def summarise(exchanges: list[Exchange]) -> dict:
    """What is actually in a recording."""
    exchanges = list(exchanges)
    # `is not None`, not truthiness: zero is a real timestamp.
    times = [e.t for e in exchanges if e.t is not None]
    return {
        "total": len(exchanges),
        "by_request_type": dict(Counter(_request_type(e) for e in exchanges)),
        "by_reply_type": dict(Counter(_reply_type(e) for e in exchanges)),
        "errors": sum(1 for e in exchanges if _reply_type(e) == "error"),
        "seconds": round(max(times) - min(times)) if len(times) > 1 else 0,
    }


def trim(exchanges: list[Exchange]) -> list[Exchange]:
    """Drop the redundant middle of every run of identical polls."""
    exchanges = list(exchanges)
    if not exchanges:
        return []

    keep = [False] * len(exchanges)
    for i, exchange in enumerate(exchanges):
        is_poll = _request_type(exchange) == _POLL
        # Anything that is not a routine poll is always worth keeping, and
        # so is any error - an error buried in the middle of a run is
        # precisely the thing being hunted.
        if not is_poll or _reply_type(exchange) == "error":
            keep[i] = True

        same_as_previous = (
            i > 0
            and is_poll
            and _request_type(exchanges[i - 1]) == _POLL
            and _reply_type(exchanges[i - 1]) == _reply_type(exchange)
        )
        if not same_as_previous:
            # A run ends here; keep its last member, and start a new run.
            if i > 0:
                keep[i - 1] = True
            keep[i] = True
    keep[-1] = True

    return [e for e, wanted in zip(exchanges, keep) if wanted]


def write_recording(path: Path, exchanges: list[Exchange]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for i, exchange in enumerate(exchanges):
            handle.write(json.dumps({
                "seq": i,
                "t": exchange.t,
                "request": exchange.request,
                "response": exchange.response,
            }, default=str) + "\n")


def _report(name: str, exchanges: list[Exchange]) -> None:
    report = summarise(exchanges)
    print(f"{name}: {report['total']} exchanges over {report['seconds']}s")
    if report["errors"]:
        print(f"  !! {report['errors']} exchange(s) came back as an error")
    print("  requests:")
    for kind, count in sorted(report["by_request_type"].items(),
                              key=lambda kv: -kv[1]):
        print(f"    {count:>6}  {kind}")
    print("  replies:")
    for kind, count in sorted(report["by_reply_type"].items(),
                              key=lambda kv: -kv[1]):
        print(f"    {count:>6}  {kind}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect or trim a recorded Mantella session.")
    parser.add_argument("recording", help="the .jsonl file to read")
    parser.add_argument("--trim", action="store_true",
                        help="collapse runs of identical polling requests")
    parser.add_argument("--out", help="where to write the trimmed copy")
    args = parser.parse_args(argv)

    source = Path(args.recording)
    exchanges = load_recording(source)
    if not exchanges:
        print(f"{source}: nothing to read (missing or empty)", file=sys.stderr)
        return 1

    _report(source.name, exchanges)
    if not args.trim:
        return 0

    trimmed = trim(exchanges)
    destination = Path(args.out) if args.out else source.with_suffix(".trimmed.jsonl")
    write_recording(destination, trimmed)
    saved = 100 - round(100 * len(trimmed) / len(exchanges))
    print()
    _report(destination.name, trimmed)
    print(f"\nwrote {destination} ({saved}% smaller)")
    return 0


if __name__ == "__main__":                              # pragma: no cover
    raise SystemExit(main())
