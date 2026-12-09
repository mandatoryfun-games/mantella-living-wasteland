Scriptname MantellaWorld extends Quest
{This playthrough's world: the id every Mantella memory of it is filed under (src/worlds.py).
Kept on a quest of its own in MantellaWorld.esp that nothing stops, starts again or resets - Mantella's
main quest is reset by its menu, which wipes that quest's script variables.
Decided once per save line, when this quest first starts: a new game gets a new random id; a save that
already carried one (kept on Mantella's main quest before this plugin) keeps it; anything else gets a
new random id. Nothing else - the player's name, the game day - ever decides it.}

int MAIN_QUEST = 0x000F99 const        ; MantellaQuest (Mantella.esp): MantellaRepository
String MAIN_FILE = "Mantella.esp" const
int RADIANT_ENABLED = 0x00D51E const   ; MantellaRadiantEnabled (Mantella.esp), 0 in the plugin
int RADIANT_FREQUENCY = 0x015DC1 const ; MantellaRadiantFrequency (Mantella.esp), 10 seconds in the plugin

String id = ""

Event OnQuestInit()
    Get()
EndEvent

String Function Get()
    if id != ""
        return id
    endif
    ; worked out in locals: the calls below let another thread in, and the id must be set once, with no call
    ; between the test and the write
    String had = ""
    MantellaRepository repository = Game.GetFormFromFile(MAIN_QUEST, MAIN_FILE) as MantellaRepository
    if repository
        had = repository.StoredWorldId()
    endif
    String made = had
    if made == ""
        made = NewId()
    endif
    bool mine = false
    if id == ""
        id = made
        mine = true
    endif
    if mine && had != ""
        Debug.Trace("[Mantella][World] this save's world, kept: " + id)
    elseif mine
        Debug.Trace("[Mantella][World] new world for this playthrough: " + id)
        ; a new playthrough starts with radiant conversations on, tried once a minute: each one spends the
        ; player's API credit. Only here: from now on the menu's settings decide
        GlobalVariable radiant = Game.GetFormFromFile(RADIANT_ENABLED, MAIN_FILE) as GlobalVariable
        if radiant
            radiant.SetValue(1.0)
        endif
        GlobalVariable frequency = Game.GetFormFromFile(RADIANT_FREQUENCY, MAIN_FILE) as GlobalVariable
        if frequency
            frequency.SetValue(60.0)
        endif
    endif
    return id
EndFunction

; 32 random hex digits (128 bits)
String Function NewId()
    String[] digits = new String[16]
    digits[0] = "0"
    digits[1] = "1"
    digits[2] = "2"
    digits[3] = "3"
    digits[4] = "4"
    digits[5] = "5"
    digits[6] = "6"
    digits[7] = "7"
    digits[8] = "8"
    digits[9] = "9"
    digits[10] = "a"
    digits[11] = "b"
    digits[12] = "c"
    digits[13] = "d"
    digits[14] = "e"
    digits[15] = "f"
    ; the game's random numbers may start the same way every launch: skip a number of them that depends on
    ; the moment this runs
    int skip = ((Utility.GetCurrentRealTime() * 1000.0) as int) % 4096
    while skip > 0
        Utility.RandomInt(0, 15)
        skip -= 1
    endwhile
    String made = ""
    int i = 0
    while i < 32
        made += digits[Utility.RandomInt(0, 15)]
        i += 1
    endwhile
    return made
EndFunction
