# Memos Beta for Mac

Download the Apple silicon tester build from [Memos for Mac](https://cjohnkim.github.io/memos/). The local browser reader, terminal panel and Codex skill share a per-user library. The sample audio is an original synthesized three-note melody with an authored listening guide.

## Running the beta

Open Memos Beta to install or relaunch the local reader. The launcher reuses a compatible Homebrew or /usr/local Python, or asks to download a checksum-pinned 26 MB standalone Python. The reader binds an available loopback port. The launch agent starts at login and checks the Inbox and any connected Voice Memos folder every five minutes. Reopening the app resolves the current port.

In Setup, connect the Apple Recordings folder for read-only access, pause future sync, open the manual Inbox, request a scan, or install the optional Codex skill. The automatic cutoff starts at connection time. Earlier recordings can be exported into the Inbox. On iPhone, first allow time for Voice Memos to sync to the Mac.

Reports and questions use loopback Ollama if an installed text model is available, preferring llama3.2:3b. The Topic lab lets you choose a model, freeze inputs, compare prompts and retain observations. Without Ollama you can play recordings, read available transcripts, browse excerpts and save notes. Whisper fallback during import requires ffmpeg and whisper-cli on PATH and ggml-small.en.bin in the library's Models directory. Recordings without either transcript source import as audio only.

Data lives in `~/Library/Application Support/Memos Beta/Library`. For the interactive terminal panel, run `"$HOME/Library/Application Support/Memos Beta/memos" panel` in a second terminal pane. The same command accepts `list`, `open ID`, and `json` (one JSON request on stdin). Reopen the app after moving to a new compatible Python if your Homebrew Python was removed.

## Build and verify

On an Apple silicon Mac with Xcode Command Line Tools and Python 3.11 or newer, run the following commands from this directory.

```sh
python3 -m unittest discover -s reader -p 'test_*.py'
python3 build.py
```

The archive lands in `dist/Memos-Beta-Mac.zip`. The build script explicitly enumerates shipped resources. App, helper, and sample are built without an account or an archive of recordings. The friend beta is ad-hoc signed. Public production distribution needs Developer ID signing and notarization.

## Removing the beta

In Setup choose **Pause sync**. To stop the local service and remove its login entry, run these in Terminal.

```sh
launchctl bootout "gui/$(id -u)/io.github.cjohnkim.memos-beta"
rm -f "$HOME/Library/LaunchAgents/io.github.cjohnkim.memos-beta.plist"
```

Move Memos Beta.app to the Trash. The library and your notes remain under `~/Library/Application Support/Memos Beta/Library`. You can archive that folder before removing the Memos Beta support folder. If you opted into Codex, remove the Memos Beta skill from `~/.agents/skills/memos` after checking that it still belongs to this app.

## Listening across recordings

In the terminal panel, choose **Remix…** or press **x** and type a spoken topic. From a topic's memo list the search is scoped to that group. From the library it searches across recordings. The reader ranks transcript matches, selects distinct passages, then arranges them by recording date and source time. **Play remix** assembles one local audio file with 12 ms edge fades. Click a row to jump inside it. **Source** opens the original recording at the current instant. **f** saves an auto-labeled flag in the original memo. On Recording, use **[** and **]** or click **Prev** and **Next** to jump between moments.

The Mac's local browser reader also has **Remix**. Enter a topic, choose **Build remix**, and use the audio scrubber or click an excerpt. The source clock and flag button follow the passage currently playing.

**Stories** in the terminal opens the saved editorial cuts. Choose one to start continuous playback, or choose **Find another story across recordings** to ask an installed local model to select and order scenes. In chat, ask “find me all the good stories” to review scene candidates across the library and create a cut with exact source ranges. In the Mac browser reader, use **Remix → Saved stories**.
