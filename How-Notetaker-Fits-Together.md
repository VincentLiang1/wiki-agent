# How Notetaker Fits Together

**English** | [繁體中文](How-Notetaker-Fits-Together.zh-TW.md) | [简体中文](How-Notetaker-Fits-Together.zh-CN.md)

**Start with the Notetaker app on your phone, add Notetaker Desktop, and let Wiki Agent tie them together into an automated LLM Wiki. Install only as much as you need.**

![How Notetaker Fits Together, in two halves. On the left, Mobile LLM Wiki on the phone: tap Send in the Notetaker app and content that is already md goes to _inbox/ on GitHub; Claude Code checks it with a scheduled task you set up, writes notes, and adds linked pages to the LLM Wiki on your GitHub. On the right, Desktop LLM Wiki on the computer: click Send to LLM Wiki in Notetaker Desktop, or send from the phone (files go as originals), into the _WikiBox folder in a cloud drive; Claude Code + Wiki Agent checks it every minute, converts originals to md, writes notes, and adds linked pages to the LLM Wiki on your computer. The app and Notetaker Desktop sync voiceprints and lists. To read on the phone, Mobile LLM Wiki downloads from GitHub; push Desktop LLM Wiki to GitHub to read it on the phone too. You can read it in Notetaker Desktop too](How-Notetaker-Fits-Together.svg)

Get the Notetaker app: [iPhone (App Store)](https://apps.apple.com/app/id6824144336) · [Android (Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md)

## Mobile LLM Wiki

1. Recordings, documents and photos become md on your phone
2. Tap Send to put them on your GitHub
3. Claude Code checks on a schedule and adds them to your LLM Wiki
4. Read and search on your phone, even offline

Needs a GitHub account and a paid Claude plan (Pro or higher). The inbox is the `_inbox/` folder in that repository on your GitHub. Originals are backed up (you can turn this off) to iCloud Drive on iPhone and iPad, or Google Drive on Android.

## Desktop LLM Wiki

1. Tap Send on your phone, or click Send to LLM Wiki in Notetaker Desktop
2. Transcripts go as md; documents and photos from your phone go as originals
3. Wiki Agent checks every minute and converts originals to md
4. Claude Code adds them to the LLM Wiki on your computer
5. Read in Notetaker Desktop; push to GitHub to read on your phone too

Needs an always-on computer; it can be the one running Notetaker Desktop. Needs a paid Claude plan (Pro or higher).

The `_WikiBox` inbox folder lives in a cloud drive, depending on what sends the files: iPhone and iPad use iCloud Drive (Windows needs iCloud for Windows), Android uses Google Drive; Notetaker Desktop prefers OneDrive on Windows and iCloud Drive on Mac (the other two also work). The installer asks which ones to watch; the others are ignored.

Converting originals to md uses [Scribe2MD](Scribe2MD.md), which the Wiki Agent installer offers to download (about 1 GB, optional). Without it Claude reads documents and photos directly, and recordings and video wait until it is installed.

- Notetaker Desktop: records online meetings and transcribes audio files, free for Windows and Mac. See the [Notetaker Desktop guide](https://github.com/VincentLiang1/notetaker-desktop/blob/main/README.md) (download links at the top)
- About Wiki Agent & setup: [README](README.md), [Mac install guide](Mac-Install-Guide.md), [Windows install guide](Windows-Install-Guide.md)

---

Pick one of the two paths in the app's Settings › Switch Mode. New to LLM Wiki? See [What is an LLM Wiki?](What-is-LLM-Wiki.md)
