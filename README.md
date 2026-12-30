# Story Engine Link

A small app for the Mac. It lets Story Engine show the scene you are making in a Quest on its cable, as you make it.

**[Download it](https://github.com/okck429/story-engine-link/releases/latest/download/Story-Engine-Link.zip)**, for macOS 13 or newer, Apple silicon and Intel.

## Opening it the first time

Your Mac warns of malware and harm with any app that is not signed with Apple. That is expected here. Do it for this one app, got from this page.

1. **Open it, then press Done.** In Downloads, double click Story-Engine-Link.zip, then the app beside it. Your Mac shows a warning: press **Done**, never the blue Move to Trash.

   <img src="art/first-open.png" width="524" alt="Downloads: the zip, and the app beside it">

2. **Your Mac stops it. Press Done.** It says it could not check the app. Press **Done**, the grey one. Was it Move to Trash? Then download it again.

   <img src="art/first-done.png" width="524" alt="Story Engine Link Not Opened: Done, not Move to Trash">

3. **Open System Settings.** Apple menu › System Settings. Far down on the left is **Privacy & Security**. Then scroll down on the right, to Security.

   <img src="art/first-settings.png" width="524" alt="System Settings: Privacy and Security, down to Security">

4. **Press Open Anyway.** It stands beside “Story Engine Link” was blocked. Not there? It stays for about an hour: open the app again, then look.

   <img src="art/first-anyway.png" width="524" alt="Security: Open Anyway">

5. **Press Open Anyway again.** Your Mac asks once more. Press **Open Anyway**, the grey one in the middle, not the blue Move to Trash.

   <img src="art/first-again.png" width="524" alt="Open Story Engine Link? Open Anyway, not Move to Trash">

6. **Give your Mac’s password.** It is your Mac that asks, and the app never sees it. Then the app opens: press **Move to Applications**.

   <img src="art/first-password.png" width="524" alt="The Mac’s password, then Move to Applications">

Its window comes, and says the one thing to do next. In Story Engine, open a scene and press the headset button: your Mac asks once whether to let it in. Press **Allow** if both show the same four figures.

A newer version is stopped once more in the same way.

## What it does

- It passes the scene from Story Engine to the headset, on this computer and its cable only. Nothing goes to the internet.
- With Live switched off in Story Engine it does nothing: it leaves the headset alone and holds nothing.
- With Live on it opens the scene in the headset's browser, once the headset is awake. **Open it in the headset** does it again. It changes no setting of the headset.
- Its window says how things stand and what to do next. Closed, it goes on, in the menu bar; open the app again to see it. It starts with your Mac, with no window, until you say otherwise.
- It lets in only a browser you pressed Allow for.
- If adb, Google's tool that talks to the headset, is not on the Mac, it offers to get it from Google.
- **What happened** copies a short list of what it did, to paste to whoever helps you: times, versions, whether a headset was there and awake. Nothing of your story, no name of a file, and not the headset's number.

To take it away, choose Quit, then put it in the Trash. What it kept is in `~/Library/Application Support/Story Engine Link`.

## How it is made

`story-engine-live.py` does all of the work and decides everything; `main.swift` is its menu and its windows. `build.sh` builds the app on a Mac, and `try.py` tries it as a person would. The files here are copied out of Story Engine's own repository, so changes are made there.
