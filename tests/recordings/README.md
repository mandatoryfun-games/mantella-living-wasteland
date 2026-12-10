# Recorded sessions

Every `.jsonl` file here is a real play session, replayed automatically by
`tests/test_wire_replay.py`. One recording is worth more than a dozen unit
tests, because it exercises the request *sequence* — which is where the bugs
that survive unit testing actually live.

## The whole workflow

**1. Start Mantella with recording on.** In the Mantella window, before
`python main.py`:

```
set MANTELLA_RECORD_WIRE=D:\recordings\radio-call.jsonl
```

It has to be set in the same shell that launches `main.py`, and before it
starts — the recorder is created once at startup. Confirm it took: the log
says `Recording the game/Mantella wire to ...`. If that line is absent,
nothing is being written.

**2. Play the scenario.** Short and deliberate. See below.

**3. Quit the game, then look at what you got.**

```
python -m src.wire_tools D:\recordings\radio-call.jsonl
```

That prints how many exchanges, over how long, broken down by request and
reply type — and flags any exchange that came back as an error. Errors here
are findings in themselves: they are things that went wrong in game that you
may not have noticed.

**4. Trim it.** Most of a recording is the game asking "is there a reply
yet?" every few seconds and getting the same answer. That is bulk, not
information:

```
python -m src.wire_tools D:\recordings\radio-call.jsonl --trim --out tests\recordings\radio-call.jsonl
```

Trimming keeps every request that is not a poll, every error wherever it
falls, and the first and last poll of each run — so the sequence is intact
and the file is a fraction of the size. It prints how much it saved.

**5. Run the suite.** The new file is picked up with no other changes:

```
python -m pytest tests/test_wire_replay.py -q
```

From then on, that session replays on every run.

## What to record

Short and deliberate beats long and rambling. A five-minute session that
does one awkward thing is a better fixture than an hour of ordinary play.
Record them as separate files — one scenario each — so a failure names the
scenario. The sequences worth having are the ones that have broken before:

- **Two radio calls in a row.** Call someone, hang up, call someone else.
  This is where the second call inherited the first call's switchboard.
- **A failed dial.** Say something that is not a name, twice, let the
  operator clear the channel — then keep talking.
- **Silence during dialling.** Use the handset and say nothing until the
  timeout fires.
- **A fight during a call.** The caller should hear that something is
  happening and learn nothing tactical about it.
- **An ordinary conversation with a companion**, as a control. If this one
  ever fails, something broad has broken.

## What is checked

The replay compares a *normalised* trace: reply type, speaker, and attached
actions. Not the NPC's words — those come from a model and change every run
— and not voiceline paths, which carry timestamps.

The default assertion is that no exchange comes back as an error. That alone
catches a surprising amount: a crash mid-sequence, a request type that
stopped being recognised, a conversation that will not close.

## Before committing one

Trim it first — an untrimmed recording is a data file, not a fixture.

The recorder redacts anything whose key looks like a credential before
writing, but a recording still contains your character name, where you were,
and whatever you said out loud. Read it before committing it.
