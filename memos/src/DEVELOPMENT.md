# Memos for Mac

## Local setup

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

## Sign the GitHub download for other Macs

Use the Apple Developer Program team you use for iPhone distribution. Its Account Holder can create a **Developer ID Application** certificate in **Xcode → Settings → Apple Accounts → Manage Certificates → +**. Select the paid team first. The signing private key stays in your Mac login keychain. [Apple certificate instructions](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/)

Run the first two commands once. For the second, follow Apple's prompts in Terminal using your developer Apple Account, team ID and an app-specific password. Then copy the exact Developer ID Application identity shown by the first command into the build command.

```sh
security find-identity -v -p codesigning
xcrun notarytool store-credentials "memos-notary"
python3 build.py --developer-id "Developer ID Application: YOUR NAME (TEAMID)" --notary-profile "memos-notary"
```

The release build signs the Mac components, submits the app archive to Apple, staples the accepted ticket to the app and verifies it before replacing the output ZIP. Publish that ZIP for testers. Confirm first launch from a fresh download on a second Mac. [Apple notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## Removing the beta

In Setup choose **Pause sync**. To stop the local service and remove its login entry, run these in Terminal.

```sh
launchctl bootout "gui/$(id -u)/io.github.cjohnkim.memos-beta"
rm -f "$HOME/Library/LaunchAgents/io.github.cjohnkim.memos-beta.plist"
```

Move Memos Beta.app to the Trash. The library and your notes remain under `~/Library/Application Support/Memos Beta/Library`. You can archive that folder before removing the Memos Beta support folder. If you opted into Codex, remove the Memos Beta skill from `~/.agents/skills/memos` after checking that it still belongs to this app.
