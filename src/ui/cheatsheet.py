"""The in-game cheatsheet: what to SAY to make each feature work.

Served at /cheatsheet. Every phrase is rendered from the live config, so
the page cannot drift from what Mantella actually listens for. It is read
inside a VR headset through a desktop/browser overlay: a card per thing to
do, the words to say first.
"""
import html as _html

from src.ui.nav import SHARED_CSS


def _keywords(raw: str) -> list[str]:
    return [k.strip() for k in (raw or "").split(",") if k.strip()]


def _chips(words: list[str]) -> str:
    return " ".join(f'<span class="say">{_html.escape(w)}</span>' for w in words)


def build_cheatsheet_html(end_keywords: str, quest_phrase: str, npc_greets: bool = False,
                          extra_sections=()) -> str:
    """extra_sections: an add-on pack's own sections, (id, title, [(what you want, note, [words to say])]),
    shown after the rest."""
    # ALL configured goodbye words - the page must show every word that works.
    end_chips = _chips(_keywords(end_keywords))
    # Raw here - _chips() escapes each word itself. A BLANK configured phrase
    # means the feature is off, so its row is omitted rather than advertising
    # a default that no longer works.
    quest = (quest_phrase or "").strip()

    rows = [
        ("Talk to someone",
         ("Aim at them and activate. They greet you first. "
          if npc_greets else
          "Aim at them and activate, then speak - they wait for your first words. ")
         + "No button needed while the conversation runs.",
         ""),
        ("End the conversation",
         "Any of these ends it when said as a goodbye: on its own, or with their name or an "
         "\"okay\" or \"I've got to go\" around it. Inside a longer sentence it ends nothing.",
         end_chips),
        ("Ask what they remember",
         "One-on-one only. They will recount your past conversations.",
         _chips(["give me a summary", "recap for me"])),
    ]
    if quest:
        rows.append(("Mission rundown",
                     "Say any of these, on its own, to a companion - they list your running missions and help you pick.",
                     _chips(_keywords(quest))))
    rows += [
        ("Make them look",
         "Any of these, anywhere in a sentence. The snapshot of your view is taken after you ask, "
         "so they answer on their own a moment later, once it has landed.",
         _chips(["look at this", "check it out", "take a look", "what do you see?"])),
        ("Pilot over the radio",
         "Automatic. When your vertibird is away - following, orbiting, on a mission - the pilot answers over the radio, in your ear. In power armor, helmet-to-helmet radio is automatic too when you are both sealed in.",
         ""),
        ("Radio Handset",
         "Use the Radio Handset from your AID items, anywhere. An operator answers and asks "
         "for a name after a tone: say any follower or the pilot you have ever talked to on "
         "this save - the contact book is kept with the save. They answer in your ear with "
         "their own voice and memories; end the call like any conversation. No name, or a "
         "name not in the book, and the operator clears the channel. If settlers are "
         "mid-chat you will see 'Clearing the channel...' and connect a moment later. "
         "You get the handset when you first step out into the world (out of the vault on a "
         "new game). It is never used up; lost it, make another at a chemistry station "
         "(Utility: copper, circuitry, plastic, rubber).",
         _chips(["Cait", "Pilot"])),
        ("Join a conversation",
         "NPCs strike up their own conversations nearby. Walk up and simply speak - you join in.",
         ""),
        ("Bring someone along",
         "Ask in your own words, in the conversation, and they come with you; tell them to stay and "
         "they go back to their own business. Companions through the game's own follower system; "
         "settlers and other grown-ups need the Mantella Follow plugin installed - never a named "
         "character who is not a settler, a child, a robot, the pilot or a singer on stage. "
         "Someone with a job stays: they tell you they have to be at work. "
         "They keep standing with you until the conversation ends, so say goodbye when you want "
         "them to move.",
         _chips(["follow me", "come with me", "come along", "stay here", "wait here", "stop following"])),
        ("Sit, suit up, eat and drink",
         "Companions only, asked in your own words: they take the nearest free chair, climb into an "
         "empty power armour frame nearby or out of the one they wear, eat or drink what they carry, "
         "or hand you something from their pack. Drinks add up by the bottle: a beer is light, "
         "spirits are not, and enough of them puts them out cold on the ground for a few hours.",
         _chips(["take a seat", "get in the power armor", "get out of the power armor", "have a drink", "give me a stimpak"])),
        ("Fly somewhere",
         "With the pilot in the conversation, name any of your own settlements or any place "
         "on your map after one of these. The pilot reads it back and waits; a short 'ready', "
         "'go' or 'take off' sets the course, 'no' or 'cancel' drops it. Unanswered, it "
         "expires. Every phrase the pilot takes: the Vertibird Pilot page (/pilot).",
         _chips(["take us to", "fly us to", "head for", "set course for", "ready", "take off"])),
        ("Ask the pilot",
         "Any pilot of any of your vertibirds knows their aircraft while talking to you: fuel, "
         "hull, whether she is parked or up, her home pad, and every settlement of yours with "
         "distance and bearing from where you stand. 'Can we fly to X' is answered from that "
         "list - a region opens up once you own a settlement there.",
         _chips(["where can we fly?", "how far is Sanctuary?", "how's the fuel?", "can we get to Nuka-World?"])),
        ("Read it out",
         "Whoever is with you saw the last note, book, magazine page or terminal entry you "
         "opened, and can mention it. Ask and they read it aloud in their own voice, a page at "
         "a time. Needs SubtitleHook v15 or later.",
         _chips(["read this out", "read it to me", "what does it say?", "go on", "that's enough"])),
    ]
    rows.append(("If it stops working",
                 "If someone goes quiet, end with a goodbye and re-engage them. If a voice in your ear - or "
                 "three beeps, when no voice can be made - warns that the game's scripts have stopped, speak to "
                 "someone who always answers. If they do not, do not save: quit the game and load an earlier "
                 "save. A save made after they stopped keeps them stopped. One beep, or the voice again, says "
                 "they are answering.",
                 ""))

    def lines(some) -> str:
        # one line each, the same three columns on every line: what you want, the words to say, the note
        return "".join(
            f'<div class="row"><h3>{_html.escape(title)}</h3>'
            f'<div class="words chips">{chips}</div>'
            f'<p>{_html.escape(text)}</p></div>'
            for title, text, chips in some)

    body = f'<section id="everyday"><h2>In any conversation</h2>{lines(rows)}</section>'
    for section_id, title, section_rows in extra_sections or ():
        # apart from the rest and after it
        body += (f'<section id="{_html.escape(section_id)}"><h2>{_html.escape(title)}</h2>'
                 f'{lines([(t, text, _chips(list(words))) for t, text, words in section_rows])}</section>')

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cheatsheet - Mantella</title>
<style>
{SHARED_CSS}
  /* read at a glance in a headset: one line per thing to do, every line the same three columns, so the eye
     runs down the words to say */
  .sheet section {{ margin: 0 0 0.9em; }}
  .sheet .row {{ display: grid; grid-template-columns: 13em minmax(0, 1.1fr) minmax(0, 1fr); gap: 0.2em 1.2em;
               align-items: start; padding: 0.55em 0; border-top: 1px solid var(--mt-rule); }}
  .sheet .row h3 {{ margin: 0; font-size: 1em; }}
  .sheet .row .words {{ margin: 0; min-height: 1px; }}
  .sheet .row p {{ margin: 0; color: var(--mt-dim); font-size: 0.85em; max-width: none; }}
  /* a narrow window: the three parts of a line under one another, still in the same order */
  @media (max-width: 900px) {{ .sheet .row {{ grid-template-columns: minmax(0, 1fr); }} }}
</style>
</head>
<body>
<main>
  <h1>Cheatsheet</h1>
  <p class="sub">What to say in the game, out loud. The words in boxes are the ones that work.</p>
  <div class="sheet">{body}</div>
</main>
</body>
</html>"""
