# How Notetaker Fits Together

**English** | [繁體中文](How-Notetaker-Fits-Together.zh-TW.md) | [简体中文](How-Notetaker-Fits-Together.zh-CN.md)

**Start with the Notetaker app on your phone, add Notetaker Desktop, and let Wiki Agent tie them together into an automated LLM Wiki. Three levels: install only as much as you need.**

![How Notetaker Fits Together: the Notetaker app (which includes Scribe2MD Mobile) and Notetaker Desktop sync voiceprints and lists. Level 3 offers two paths, pick one. Mobile LLM Wiki: tap Send to GitHub on the phone, files go to _inbox/ on GitHub, and Claude on phone picks them up with a scheduled task you set up and writes linked pages into the LLM Wiki on your GitHub. Desktop LLM Wiki: tap Send on the phone or click Send to LLM Wiki in Notetaker Desktop, files go to the _WikiBox folder in a cloud drive, and Wiki Agent + Scribe2MD checks it every minute, transcribes, and writes linked pages into the LLM Wiki on your computer. Either LLM Wiki is downloaded from GitHub into the Reader in the Notetaker app, to read and search](How-Notetaker-Fits-Together.svg)

## Level 1: Phone only

- Record, tell speakers apart, get a transcript
- Offline AI drafts the meeting notes
- Share with colleagues, or hand to ChatGPT or Claude

Download: [iPhone (App Store)](https://apps.apple.com/app/id6824144336) · [Android (Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)

## Level 2: Add Notetaker Desktop

- Record online meetings, transcribe existing audio
- Turn Word, PDF and slides into AI-ready md
- Voiceprints and lists sync with your phone

Free for Windows and Mac: see the [Notetaker Desktop guide](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.md) (download links at the top).

## Level 3: Automatic knowledge base

- Pick one of two paths in the app's Settings › Switch Mode
- Links to what you already have, grows over time

> **Coming soon**: Mobile LLM Wiki and reading your LLM Wiki on the phone are new in Notetaker 2.0.0, which is not out yet; Desktop LLM Wiki is available today.

New to LLM Wiki? See [What is an LLM Wiki?](What-is-LLM-Wiki.md)

### Mobile LLM Wiki: no computer needed (coming soon)

- Recordings, documents and photos become md on the phone and go to your GitHub
- Claude picks them up on a schedule and files them into your LLM Wiki
- Originals are backed up to the cloud (you can turn this off): iPhone and iPad use iCloud Drive, Android uses Google Drive

Needs a GitHub account and a paid Claude plan (Pro or higher). The inbox is the `_inbox/` folder in that repository on your GitHub.

### Desktop LLM Wiki: needs an always-on computer

- Tap Send; Wiki Agent on your computer picks it up
- Recordings and documents become text, filed into your LLM Wiki
- Can run on the Level 2 computer, or on a separate always-on one

Needs an always-on computer (it can be the one running Notetaker Desktop) and a paid Claude plan (Pro or higher). The `_WikiBox` inbox folder lives in a cloud drive, depending on what sends the files: iPhone uses iCloud Drive, Android uses Google Drive; Notetaker Desktop prefers OneDrive on Windows and iCloud Drive on Mac (the other two also work). The installer asks which ones to watch; the others are ignored. Wiki Agent checks the inbox every minute.

The Wiki Agent installer offers to download Scribe2MD (about 1 GB, optional). Without it Claude reads documents and photos directly, and recordings and video wait until it is installed.

- About Wiki Agent & setup: [README](README.md), [Mac install guide](Mac-Install-Guide.md), [Windows install guide](Windows-Install-Guide.md)

### Read your LLM Wiki on the phone (coming soon)

- The LLM Wiki button at the bottom of the home screen: index, search, pages
- Reads the LLM Wiki on GitHub, so both paths work
- With Desktop LLM Wiki, push the wiki to GitHub first
- Read-only, never changes your wiki; downloaded pages work offline

## What is Scribe2MD

- The engine that turns recordings and documents into md
- Scribe2MD Mobile on the phone converts recordings, documents and photos right there
- Built into Notetaker Desktop: install that to convert files, or for the doc2md skill in Claude Code
- Wiki Agent installs and updates it for you; no separate install

What it converts and how to get it: see [Scribe2MD](Scribe2MD.md).
