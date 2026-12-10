Scriptname MantellaGazeVR Native Hidden
{The MantellaGazeVR F4SE VR plugin, for Mantella's scripts. The plugin sends the Mantella server who the
player is looking at and who can hear them; with the open mic, the server may order a conversation started
when the player speaks to someone, and the game takes that order here.
Log: Documents\My Games\Fallout4VR\F4SE\MantellaGazeVR.log}

; the plugin's version; 0 means the plugin is not loaded
Int Function GetVersion() Global Native

; (v12) the form id of the one the server ordered a conversation with, once; 0 when there is none
Int Function TakeOpenMicTarget() Global Native
