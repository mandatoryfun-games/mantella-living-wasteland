# Mantella for The Living Wasteland

Talk to the people of the Commonwealth in Fallout 4 VR, out loud. This is the conversation server of
The Living Wasteland modlist: it hears what you say, has the character answer through a language model, and
speaks the answer in a voice cloned from the game's own lines.

This is a **modified version of Mantella** by art-from-the-machine and its contributors
(https://github.com/art-from-the-machine/Mantella), changed for The Living Wasteland. The date of this
copy and the commit it was built from are in `SOURCE.txt`. It is licensed under the
**GNU AGPL-3.0** (`LICENSE`), the same as Mantella; the files in this folder are its complete source.

## What you need

- Fallout 4 VR, installed through The Living Wasteland.
- An [OpenRouter](https://openrouter.ai) account with credit, and a key from openrouter.ai/keys. The characters'
  replies, summaries and Linked Memory are paid for there. Linked Memory is on from the start and costs about
  $5-10 a month at heavy play; see [Linked Memory](#linked-memory) to switch it off.
- A voice server (OmniVoice) with an NVIDIA graphics card. Best on a second PC on your network, so the game
  keeps the whole graphics card: the list was played that way and on one PC with a 32 GB card. On the PC you
  play on it needs about 4-5 GB of graphics memory free while you play. Get it
  from https://github.com/mandatoryfun-games/OmniSkyrim
  (Python 3.12; not 3.14 or later): run its `start.bat` once to set it up, then `start_omnivoice.bat` before you play.
  Give the Setup page its address: `http://<the second PC's address>:7860`, or `http://127.0.0.1:7860` on
  this PC.
- A microphone.

## Install

Do this before you start the game for the first time: the server also puts the list's own settings in place, and
the game reads them as it starts.

1. Run `setup.bat` in this folder once. It puts a private copy of Python in `%LOCALAPPDATA%\Mantella\python`
   (outside this folder, so an update of the list keeps it; it does not touch any other Python on your PC),
   installs the server's packages into it - about 1 GB, several minutes - starts the server and opens the Setup
   page. After that, `start.bat` starts the server; when an update of the list changes the packages it needs,
   `start.bat` installs them first.
2. On the Setup page (http://localhost:4999/setup), work through each line marked "To do": the game folder,
   the Mantella mod folder, your OpenRouter key and the voice server's address.
3. When the page says "Ready", start the game and talk to someone. What you can say is on the Cheatsheet page.

After that, start the server with `start.bat` before the game, every time you play, and close it with
`stop.bat` when you have finished.

## Linked Memory

After a conversation, Linked Memory writes down its facts - who did what, where and on which day - and later
replies draw on them. It is on from the start, and a language model does the writing: about $5-10 a month at heavy
play, paid from your OpenRouter credit.

To switch it off, open the Settings page (http://localhost:4999), go to Prompts and set "Linked Memory (memory
graph)" to Off. The Setup page then says "Off: nothing is written, nothing is spent on it."

## Where things are kept

Your settings, your key, conversation histories, memories and the log are in
`Documents\My Games\Mantella`. Nothing of yours is kept in this folder, so updating the modlist leaves it all
in place. Every setting is changed on the server's own pages; there are no files to edit by hand.

## Attributions

Mantella uses material from the "[Skyrim: Characters](https://elderscrolls.fandom.com/wiki/Category:Skyrim:_Characters)"
articles on the [Elder Scrolls wiki](https://elderscrolls.fandom.com/wiki/The_Elder_Scrolls_Wiki) and from the
Fallout 4 character articles on the [Fallout wiki](https://fallout.fandom.com/wiki/Fallout_Wiki) (the character
list in `data/Fallout4/fallout4_characters.csv`), both at [Fandom](https://www.fandom.com/) and licensed under the
[Creative Commons Attribution-Share Alike License](https://creativecommons.org/licenses/by-sa/3.0/) (CC BY-SA).

The sounds in `data/sounds/farts` are "Gastric Distress" by LFA on OpenGameArt.org, CC0 (see the `SOURCE.txt`
there).
