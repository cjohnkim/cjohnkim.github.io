# Memos for Mac

Memos turns your Voice Memos into a searchable library. A remix plays excerpts from different recordings as one continuous track. Each excerpt links back to the moment you recorded it.

1. **Open Memos.** Download the Apple silicon beta, unzip it, move **Memos Beta** to Applications and open it. Play **Garden bells** to try the sample. [Download and first-open instructions](https://cjohnkim.com/memos/)
2. **Add a recording.** Choose **Setup → Connect Voice Memos** to import new recordings as they sync to your Mac. For an older memo, drag its exported M4A into **Setup → Open Inbox**.
3. **Make a remix.** Click **Make a remix**, type “Bring together the parts about the bell,” and press Enter. Click an excerpt to jump there. Try words you remember saying in any transcribed recording.
4. **Ask from chat.** Choose **Setup → Connect to Codex**, start a fresh chat, and type `memos`. Try “Make a remix of the rehearsal moments” or “Find me a story across my recordings.” Excerpts you discuss become part of that chat.

To listen beside chat, run this in a second terminal pane. Select a topic to narrow the remix, press **x** to create it, and choose **Play remix**. Press **f** to flag the current moment.

```sh
"$HOME/Library/Application Support/Memos Beta/memos" panel
```

**Notes** saves your observations. **Topic lab** compares prompts and local Ollama models on the same transcripts.

[Try one recording in your browser](https://cjohnkim.com/memos/try/) · [Build, local model setup, and removal](src/DEVELOPMENT.md)
