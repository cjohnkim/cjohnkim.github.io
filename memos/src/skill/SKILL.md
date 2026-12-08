---
name: memos
description: Open Memos Beta, select local Voice Memos, discuss a recording with timestamped sources and save the exchange when asked to note it.
---

Use the installed command at "$HOME/Library/Application Support/Memos Beta/memos". Quote its path. For “memos”, run it with `list`. Show up to five recent titles and preserve the returned IDs. Present clickable choices when the chat supports them. For a selection, run the command with `open ID` to show it in the local browser and select it for the terminal panel. To open a split manually, run the command with `panel` in the second terminal. For a question about the focused memo, send JSON on stdin to the command with `json`, first {"action":"focus"}, then {"action":"open","id":"ID"}. Read only the needed source and cite timestamps.

For an explicit “note”, save the relevant actual discussion with {"action":"note","id":"ID","turns":[{"speaker":"You","text":"..."},{"speaker":"Codex","text":"..."}]}. Use exact turns and attribution. For a cross-memo inquiry, use {"action":"research","op":"library"} to see groups and models. Freeze an inquiry with {"action":"research","op":"inquire","groups":[],"ids":["ID"],"question":"..."} and preserve its returned key. Ask which model to run if the user has not specified one. Memo excerpts read into this chat become part of the chat context. The local reader and local model also work independently of Codex.

For "remix [topic/question]", send {"action":"remix","prompt":"the user's topic","select":true} to the JSON command. Add ids to scope to a previously selected group of recordings. This returns an ordered list of transcript excerpts with original memo IDs and timestamps plus a saved key. The side panel opens the remix. Play remix assembles a single continuous audio track locally with short edge fades. State the duration, clip count and source count. Open a saved sequence again by using action remix with key and select true.
