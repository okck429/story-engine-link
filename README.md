# Story Engine Link

A small app for the Mac's menu bar. It lets Story Engine show the scene you are making in a Quest on its cable, as you make it.

**[Download it](https://github.com/okck429/story-engine-link/releases/latest/download/Story-Engine-Link.zip)**, for macOS 13 or newer, Apple silicon and Intel.

1. Open what you downloaded. The first time, your Mac stops it, since this app is not signed with Apple: go to System Settings › Privacy & Security, scroll down and press **Open Anyway**.
2. Press **Move to Applications**. It then sits in the menu bar and starts with your Mac.
3. In Story Engine, open a scene and press the headset button. Your Mac asks once whether to let it in: press **Allow** if both show the same four figures.

To take it away, choose Quit in its menu, then put it in the Trash. What it kept is in `~/Library/Application Support/Story Engine Link`.

## What it does

- It passes the scene from Story Engine to the headset, on this computer and its cable only. Nothing goes to the internet.
- With Live switched off in Story Engine it does nothing: it leaves the headset alone and holds nothing.
- It lets in only a browser you pressed Allow for.
- If adb, Google's tool that talks to the headset, is not on the Mac, it offers to get it from Google.

## How it is made

`story-engine-live.py` does all of the work and decides everything; `main.swift` is its menu and its windows. `build.sh` builds the app on a Mac, and `try.py` tries it as a person would. The files here are copied out of Story Engine's own repository, so changes are made there.
