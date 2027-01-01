# wiki-agent Installation Guide for Mac

**English** | [繁體中文](Mac-Install-Guide.zh-TW.md) | [简体中文](Mac-Install-Guide.zh-CN.md)

Follow the steps in order; it takes about 30–40 minutes (mostly waiting for downloads). Each step says where to go, what to click and what you should see. If your screen looks different from what is described here, stop and send a photo of the screen to the person helping you install.

> **About the language**: the installer, the summary emails and the alerts come in English, Traditional Chinese or Simplified Chinese — the installer's first question asks which one. Notetaker Desktop (only used in the optional step 7) shows its own English screens, which this guide quotes; the Notetaker iPhone app's screens are quoted in Chinese with the English meaning in parentheses — if your phone already shows English, follow those English names.

## 0. Set up the cloud drive for the inbox

Files sent from the phone first land in an inbox folder `_WikiBox` in a cloud drive. Which one depends on your phone (do both if you use both):

- **iPhone → iCloud Drive**:  menu (top left) → **System Settings** → click **your name** at the top → **iCloud** → **iCloud Drive**: the switch must be on (signed in with the same Apple Account as your iPhone); open **Finder**: if you see **iCloud Drive** in the left sidebar, you're set
- **Android → Google Drive**: download and install "Google Drive for desktop" from <https://www.google.com/drive/download/> and sign in with the same Google account as the phone (click Allow if macOS asks about a system extension); **Google Drive** appears in Finder's sidebar. Later, in Finder, right-click `_WikiBox` under "My Drive" → **Available offline** (after the installer has created the folder)

Notetaker Desktop can send files in too: on a Mac iCloud Drive is the first choice; OneDrive and Google Drive also work.

## 1. Open Terminal

You'll need it for several steps: press **⌘ + Space** (Spotlight), type `Terminal`, press Enter. A window with plain text on a white (or black) background appears — that's Terminal. **Paste a command with ⌘V and press Enter to run it.**

## 2. Install Claude Code and sign in

1. Paste this line into Terminal and press Enter:
   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   ```
   When it finishes it says the installation succeeded (if it asks you to add a folder to your PATH, paste and run the line it prints)
2. Type `claude` and press Enter. The first time, it asks for a color theme (just press Enter), then a sign-in method — choose **Claude account (subscription)**. Your browser opens the Claude sign-in page; sign in with your own account and click **Authorize**
3. Back in Terminal, when you see a prompt where you can type, you're signed in. Type `/exit` and press Enter to leave

## 3. (Optional) Scribe2MD (turns recordings and documents into text)

wiki-agent works without it: PDFs, photos, Word/Excel/PowerPoint and EPUB are read directly by Claude at ingest time (using more tokens; pictures inside Office files are not seen). **Recordings and video are only processed with Scribe2MD** (so are old .doc/.xls/.ppt files and Outlook .msg): without it those files wait in the pending folder and the daily summary reminds you once a day; to add it later, run the installer again and answer **n** to keeping the current settings, and the next round handles them.

**Nothing to do here in advance**: in step 5 the installer asks `[Transcription] Download and install Scribe2MD?`. Answer **y** and it downloads Scribe2MD from wiki-agent's own release (about 1 GB; it shows the progress and then sets it up, which takes a few minutes the first time). If you already use Notetaker Desktop (會議助手電腦版, formerly scribe2md), its transcription engine is found and used automatically.

## 4. (Optional, can be done later) Create a Gmail app password

The daily summary is sent through Gmail. If you don't want the email you can skip this and set it up later by double-clicking wiki-agent again.

1. In your browser, open <https://myaccount.google.com/security> and make sure **2-Step Verification** is on
2. Open <https://myaccount.google.com/apppasswords>, type `wiki-agent` as the name and click **Create**
3. A 16-letter password appears — **keep that page open**; you'll need it in step 5 (it is shown only once)

## 5. Install wiki-agent

1. In your browser, open <https://github.com/VincentLiang1/wiki-agent/releases/latest/download/wiki-agent-mac.zip>; it downloads **wiki-agent-mac.zip**
2. Open your Downloads folder, double-click the zip to unpack it, and **drag the unpacked wiki-agent into the Applications folder**. ⚠️ Move it first: if you double-click it inside Downloads, it asks you to move it
3. Open Applications and **double-click wiki-agent**. The first time macOS asks whether you're sure you want to open an app downloaded from the internet — click **Open**
4. A Terminal window opens on its own; continue below

**First, pick the language** (before anything is installed; from then on the screens, questions, summary emails, alerts and a newly created knowledge base use only that language, and the questions won't ask again):

```
語言 / 语言 / Language:1 繁體中文  2 简体中文  3 English(Enter = English)
```

Type `3` and press Enter (if your Mac is set to English, just press Enter; when you run setup again, Enter keeps the language you chose last time).

(Alternative: pasting `curl -fsSL https://raw.githubusercontent.com/VincentLiang1/wiki-agent/main/install.sh | bash` into Terminal installs the same thing with the same questions, but then you also have to add an executable to Full Disk Access; Terminal shows you how.)

### 5-1. Command line developer tools (first time only)

Terminal shows `=== 1/4 Command Line Tools (git) ===` and a window pops up: *"The "git" command requires the command line developer tools. Would you like to install the tools now?"*

- Click **Install** (not "Get Xcode") → click **Agree** on the license → wait for the progress bar (about 5–15 minutes) → click **Done**
- Terminal carries on by itself; you don't need to paste the line again

It then goes through `=== 2/4 uv (Python environment manager) ===` and `=== 3/4 Downloading the program to … ===` (into the `wiki-agent` folder in your home folder) and prepares the Python environment (a few minutes the first time). At `=== 4/4 Settings ===` the questions begin.

### 5-2. Answer the questions

Every question ends with `(Enter = …)` showing the default, and yes/no questions end with `(Y/n)` — **pressing Enter is almost always the right answer**:

| Question on screen | What to do |
| --- | --- |
| `=== Checking Claude Code ===` | Automatic. It continues only after showing `✓ … (signed in)`; if it says `✗ Claude Code isn't signed in`, go back to step 2 |
| `[Knowledge base] Do you already have an LLM Wiki (a knowledge base folder with a CLAUDE.md)?` | If you already have one (its folder contains a `CLAUDE.md`): Enter or `y`. If not: `n` |
| `[CLAUDE.md] The CLAUDE.md in your knowledge base (or the knowledge base folder)` | (Asked only if you have one) If the program found it, just press Enter; otherwise **drag the knowledge base folder (or its `CLAUDE.md`) from Finder into the Terminal window** and press Enter. The program reads `CLAUDE.md` to find the originals folder and where new files go (only if it can't tell does it ask Claude to read it, a few seconds), shows them, and asks you to confirm — press Enter if they're right (new files go to the folder your `CLAUDE.md` names, whatever it's called). If you pick an originals folder or inbox that differs from `CLAUDE.md`, it asks once more, defaulting to the one in `CLAUDE.md` |
| `[Knowledge base] The WIKI folder: the knowledge base itself (…)` | (Asked only for a new one) Just press Enter, and press Enter again when asked whether to create it. `WIKI` is the knowledge base itself: it holds the rules file `CLAUDE.md` and the notes the AI organizes; `Raw_Sources` next to it holds the originals. For what the folders look like, see "What does the knowledge base look like?" in [What is an LLM Wiki?](What-is-LLM-Wiki.md) |
| `[Originals folder] Raw_Sources (…)` | (Asked only for a new one) Enter (`Raw_Sources`, next to WIKI) |
| `⚠ … is in iCloud Drive` (or OneDrive, Dropbox …) | Only shown when the knowledge base or originals folder is inside a sync folder. **Don't put them in OneDrive, iCloud Drive, Dropbox, Google Drive or similar sync folders** (including a synced Documents / Desktop): files may stay only in the cloud, edits from another device create conflict copies, and the knowledge base's version history breaks when it is synced. Press Enter to pick another place (`LLMWiki` in your home folder is suggested); an existing knowledge base you move yourself, then run the installer again. If you insist: type `2`, read the consequences and type `yes` — the version history (git) is then kept in this computer's wiki-feeder folder instead of the sync folder; conflict copies and cloud-only files still happen |
| `[Inbox] Files sent by Notetaker go to an inbox folder in a cloud drive…` | Read the explanation it prints. `Watch iCloud Drive?`: Enter if you use an iPhone (it defaults to yes when iCloud Drive is found). `Watch OneDrive?` / `Watch Google Drive?` default to no — with Android, type **y** for Google Drive. For each one you watch, press Enter for the folder (its own `_WikiBox`) and Enter again if asked whether to create it. You can pick more than one, at least one; the others are not watched |
| `[Voiceprint sync folder] Did you do step 7 of the guide (share voiceprints and the name-correction table between phone and computer)?` | Enter (**n**) unless you did step 7. If you did: **y**, then Enter to accept the suggested `_ScribeSync` next to `_WikiBox`, or paste the folder you created. A folder inside `_WikiBox`, the originals folder or the knowledge base is refused |
| (no answer needed) `✓ Created CLAUDE.md, Wiki_Pages/index.md` | (Shown only for a new knowledge base) The installer writes the standard rules file `CLAUDE.md` and the table of contents `index.md` in the language you picked, without using your Claude quota. To change the rules later, edit `CLAUDE.md` directly |
| `Add a section at the end of CLAUDE.md saying "version history is managed by wiki-feeder; don't run git yourself"?` | (Asked only when you already had a `CLAUDE.md`) Enter (yes). Your existing rules are not changed; one section is added at the end |
| `[Knowledge base name] Name shown in the summary email` | Press Enter (`Knowledge base`), or type a name you like |
| `[Transcription] …` | If Scribe2MD is already there it says `Found Scribe2MD …` and moves on. Otherwise it asks `[Transcription] Download and install Scribe2MD?`: **y** downloads it (about 1 GB, progress shown); **press Enter (n) to skip** |
| `[Summary email] …` then `Sending Gmail address` | Defaults to the Gmail you signed in to Claude with; type another address to use a different one; type `-` if you don't want emails |
| `Gmail app password (16 characters, not shown as you type)` | Paste the 16 letters from step 4 (**nothing is shown while you type** — just paste and press Enter). A test email is sent; if it arrives on your phone, it worked |
| `=== Can the inbox be read? (in Terminal) ===` | Automatic. Every inbox you picked should say `readable` (for example `iCloud	readable`, `Google Drive	readable`) |
| `=== Installing the schedule (one round per minute) ===` | Automatic. You'll see three lines ending in `: installed` (the third is a light watchdog every 3 minutes: it puts a stuck round or a schedule that isn't running into the summary email, and restarts iCloud when it gets stuck) |

### 5-3. Allow reading (required)

The schedule runs in the background, and macOS asks you to allow it to read the cloud drive your inbox is in. When Terminal says to press Enter when you're ready, press Enter:

1. A window `“wiki-agent” would like to access files in iCloud Drive` appears — click **Allow**. This also lets wiki-agent read iCloud's sync status: every 15 minutes it restarts this Mac's iCloud sync process (a pause of a few seconds) — iCloud on a Mac sometimes gets stuck, the phone has uploaded a file but this Mac never downloads it, and only a restart fixes that
2. If your knowledge base is in Documents or Desktop, it asks once more — click **Allow** again
3. `✓ The inbox can be read under launchd` means you're done. If it can't read, turn the switch on as described under "It can't read the inbox" in *When something goes wrong*, then try again

When you see `✓ Installation complete.` you can close Terminal.

## 6. Check that it really works

1. On the iPhone, open the **Files** app → **iCloud Drive** → **_WikiBox** and drop any file into it (for example, share a recording from Voice Memos, or save a photo of a whiteboard here). With Android: in the Notetaker app → `設定` (Settings) → `送出資料夾` (send folder), pick `_WikiBox` in Google Drive, then send a meeting
2. Wait a few minutes (longer recordings take longer). In Finder, open `LLMWiki/WIKI/Wiki_Pages` in your home folder (or the knowledge base you chose): a new page appears, and the original file is filed into a topic folder under `Raw_Sources`
3. If you set up the summary email, you'll receive one titled `wiki-feeder ingest summary …`

If nothing happens, check the log: in Finder press **⌘ + Shift + G**, paste `~/Library/Application Support/wiki-feeder/logs`, open `feeder.log` and look at the last few lines.

## 7. (Optional) Share voiceprints and the name-correction table between phone and computer

Speakers you have named in the Notetaker iPhone app or in Notetaker Desktop on the Mac are then recognized on the other device too. This is a feature of those two apps — get Notetaker Desktop (會議助手電腦版) from <https://github.com/VincentLiang1/notetaker-desktop/releases/latest>; the Scribe2MD from step 3 doesn't include it — and wiki-agent needs no setup. Just choose **the same folder in iCloud Drive** on every device.

Get the Notetaker phone app: [iPhone (App Store)](https://apps.apple.com/app/id6824144336) · [Android (Google Play)](https://play.google.com/store/apps/details?id=tw.vli.scribe2md).

With Android: replace **iCloud Drive** below with **Google Drive** (top level of "My Drive"), and pick `_ScribeSync` in Google Drive on the phone.

1. Open **iCloud Drive** in Finder and create a folder `_ScribeSync` (for voiceprints and, later, the name-correction table) at the top level (right-click → **New Folder**). ⚠️ **Do not put it inside `_WikiBox`** (files there are sent into the knowledge base, and the voiceprints and real names would go with them)
2. Right-click `_ScribeSync` → **Keep Downloaded** (skip this if the option isn't there)
3. On the Mac, open **Notetaker Desktop** (in Applications) → the **Audio→MD** tab → **People**. At the bottom of the middle column **Voiceprints**, under **Voiceprint sync folder**, click **Choose folder…** and pick the `_ScribeSync` folder. The screen and the folder picker say "a folder in OneDrive", but one in iCloud Drive works too; a folder inside (or containing) `_WikiBox` is refused
4. On the iPhone, open the **Notetaker** app → `設定` (Settings) → under `聲紋與名單` (voiceprints and names), `聲紋同步資料夾` (voiceprint sync folder) → **iCloud Drive** → `_ScribeSync`. If Settings doesn't have this item, the app is still in `只要逐字稿` ("Transcripts only") mode: go to `設定 › 模式切換` (Settings › Switch Mode), choose `收進 LLM Wiki` ("Add to an LLM Wiki"), then `電腦知識庫` ("Desktop LLM Wiki")
5. Tell wiki-agent where the folder is: the installer asks `[Voiceprint sync folder] Did you do step 7 …?` — answer **y** and accept or paste the folder. If wiki-agent is already installed, run the installer again the same way you installed it, answer **n** to keeping the current settings, and fill in the questions again. Until the folder is in the settings, no name-correction table is produced

Once set up, **Last sync** at the bottom of that column on the Mac, and the area under `立即同步` ("sync now") on the phone, show when the other device last made a change.

Once this is set up, the phone also uses a **name-correction table** when it drafts meeting notes, to fix names, companies and terms that speech recognition got wrong. You don't maintain the table yourself: it builds up bit by bit as you correct Claude, and after each ingest round wiki-agent puts it into `_ScribeSync`, where the phone picks it up when it syncs (you can see it under `設定 › 離線 AI 會議草稿識別 › 名詞對照表` (Settings › offline AI meeting draft › name-correction table)). `_ScribeSync` has to be at the top level of iCloud Drive as in step 1 (you can name it differently; use the same name everywhere), and wiki-agent writes the table only into the folder you gave the installer in step 5.

**When you spot a mistake**: there is no file to edit. When a meeting page has a name, company or term wrong, open the Claude desktop app (on your knowledge base folder) and just tell it, for example:

- "On the 10/21 sales weekly page, 'Jon Smyth' should be 'Jon Smith'"
- "The 'Akme' that kept coming up in yesterday's meeting is our client Acme"
- "'Lin Da' is Linda, but only the sales weekly gets it wrong like this"
- "The 'Manager Chang' correction was wrong, remove it"

Claude fixes the page and also records the correction in the knowledge base's name-correction table (`memory/name-corrections.md`), so later meeting drafts and ingests use the right spelling. Two-character Chinese words are only replaced for the meeting series you name, so that common words are not changed in every meeting. (Claude only knows to record these if you agreed during installation to add the "name-correction table" section to CLAUDE.md; if you didn't, run the installation again)

⚠️ When wiki-agent transcribes recordings automatically it does not apply voiceprints; the transcript says `講者1`, `講者2` ("Speaker 1", "Speaker 2"). If you want names, transcribe and name the speakers in the phone app or Notetaker Desktop first, then put the transcript into `_WikiBox`.

## (Optional) Let your phone organize it too: put the wiki on GitHub

From Notetaker app V2 on, you can switch to Mobile LLM Wiki: Claude organizes the same wiki on a schedule, so this computer doesn't have to stay on. To do that, put the wiki in a private GitHub repo of your own:

⚠️ PDFs, photos and recordings placed directly **inside** the wiki folder (`WIKI`) are uploaded too, **including ones you deleted earlier**. If you don't want that, don't start the steps below

1. On the GitHub website, create an **empty private repo** (**don't** tick README, .gitignore or license; otherwise the repo starts with content and the push is rejected)
2. Open Terminal, go to the wiki folder (for example `~/LLMWiki/WIKI`; use your own location) and type, one line at a time, **entering the last line only after `git push` succeeds** (replace `<account>` and `<repo>` with yours):

   ```
   cd ~/LLMWiki/WIKI
   git push https://github.com/<account>/<repo>.git refs/remotes/origin/master:refs/heads/master
   git remote set-url origin https://github.com/<account>/<repo>.git
   ```

   The first time it asks for your GitHub user name and password: paste a GitHub personal access token as the password, and the Mac keeps it in Keychain. ⚠️ Do this with the account you normally log in to this computer with: the background schedule pushes as this account
3. Run the installer again (open **wiki-agent** in Applications; keeping your existing settings is fine). The last step tries reading from and pushing to GitHub the way the background schedule does and tells you what to do if it can't; the "Version history" section in CLAUDE.md switches to the GitHub wording, and within a minute the program pushes it to GitHub by itself (keep the computer on)
4. In the phone app, choose "Yes, use a repo I have" and pick that repo

- After the switch this computer can keep organizing automatically (before each push it first catches up with what is new on GitHub). To stop the computer organizing, remove the schedule as described under "Uninstalling" below
- The local backup the program kept in `wiki-origin.git` is not deleted and doesn't need to be. If `git push` fails, nothing has changed and there is nothing to undo; fix the problem and enter it again
- Originals kept **outside** the wiki folder (by default in `Raw_Sources` next to it) are not uploaded to GitHub and don't move over

### The other way: a wiki the phone has been organizing, now organized by this computer

1. Open Terminal and download the repo with `git clone https://github.com/<account>/<repo>.git` (for example into `~/LLMWiki/WIKI`). ⚠️ Don't use "Download ZIP" on the GitHub website: that has no version history and can't connect back to GitHub. The first time it asks for your GitHub user name and password: paste a GitHub personal access token as the password, and the Mac keeps it in Keychain
2. When installing wiki-agent, answer y to "Do you already have an LLM Wiki" and paste the CLAUDE.md in that folder. The branch is read from GitHub's default branch, and the last step tries a push
3. Originals such as PDFs and photos are not on GitHub and don't come down with `git clone`. If Back Up Originals to iCloud (on Android, to Google Drive) is turned on in the phone app, setup asks "[Originals from your phone] … Copy them to the originals folder on this computer too?" Answer **y** and they are copied automatically to the originals folder next to the wiki (copy only; the cloud copies are never deleted). On Android you choose the originals folder in the app, and the Mac needs Google Drive for desktop. If wiki-agent is already installed, run setup again and answer **n** when it asks whether to keep the existing settings

## Updating

**Normally you don't need to do anything**: once a day the program checks for a new version and installs the newest version once it has been out for a day — it downloads the new wiki-agent and only switches if it is signed by the same developer and notarized by Apple; it waits for the round being processed to finish, then test-reads your inbox and knowledge base in the background, and if they can't be read it switches back to the previous version by itself. The old version is kept as a hidden `.wiki-agent-previous.app` in Applications as a fallback; you can ignore it. Each auto-update sends a separate email (if you set up the summary email):

- `wiki-feeder updated itself to …`: it worked; the email says what changed
- `wiki-feeder … is available: this version needs you to update it yourself`: this version has a step you need to do; update by hand as below
- `🚨 Needs attention | wiki-feeder auto-update failed, rolled back to …`: it went back to the previous version and keeps running; no rush

If the daily summary shows the alert "Auto-update hasn't been able to check for days": on the days this computer was on, it couldn't check for new versions (days it was off or offline don't count), so auto-update itself may be broken. Update by hand once as below.

The log is `~/Library/Application Support/wiki-feeder/logs/update.log`. **To turn auto-update off**: open Terminal, paste `open -e ~/Library/Application\ Support/wiki-feeder/config.toml` and press Enter, add the line `auto_update = false` under `[general]`, and save.

To update right away (or when an email asks you to): repeat steps 1–3 of step 5: download the new zip, drag wiki-agent into Applications (click **Replace** if asked) and double-click it. Terminal puts the new program in place; when it asks whether to keep the current settings, press Enter. The schedule is replaced automatically; if a new version needs one more permission, a window appears during the final test read — click **Allow**. Permissions you already allowed don't need to be redone.

(If you installed with the Terminal command: it updates itself too; to update by hand, open the **wiki-agent** folder in your home folder in Finder → double-click **Update.command**. A version that changes the Python version is not installed automatically — you get an email asking you to update by hand. If it says Python changed version, add the new path it prints to Full Disk Access again.)

## Uninstalling

- **Stop automatic processing only**: in Finder, open the **wiki-agent** folder in your home folder and double-click **Remove-Schedule.command**. Settings, logs and your knowledge base are untouched; to turn it back on, double-click wiki-agent in Applications
- **Remove everything**: do the step above, then move wiki-agent in Applications, the `wiki-agent` folder in your home folder and `~/Library/Application Support/wiki-feeder` (⌘⇧G, paste this path) to the Trash. **Your knowledge base (`WIKI`, `Raw_Sources`) is in none of these places and will not be deleted.** Exception: if you chose to keep a sync folder during install, the knowledge base's version history is in `wiki-git` inside the `wiki-feeder` folder — deleting it loses the history, so move it out first if you want to keep it.

## When something goes wrong

- **The email subject starts with `🚨 Needs attention`**: open Terminal, type `cd ~/wiki-agent && claude`, paste the whole email into Claude and ask it to handle it according to wiki-agent's rules (you can write to Claude in English)
- **The email says Claude Code is not signed in or the sign-in expired**: type `claude` in Terminal and sign in again; the next round picks up where it left off
- **It can't read the inbox**: usually "Don't Allow" was clicked: Apple menu  → **System Settings** → **Privacy & Security** → **Files and Folders** → **wiki-agent**, turn on the cloud drive your inbox is in (iCloud Drive, Google Drive, OneDrive; and Documents/Desktop), then double-click wiki-agent again to re-check (if you installed with the Terminal command, Full Disk Access is missing or switched off)
- **The Notetaker app on Android can't pick Google Drive**: when the phone's Google Drive app is disabled, the folder picker doesn't list Google Drive at all. Go to the phone's Settings → Apps → Drive → **Enable**, then pick again
- **You don't want wiki-agent to restart iCloud sync**: open `~/Library/Application Support/wiki-feeder/config.toml` in TextEdit, add the line `icloud_restart = false` under `[inbox]`, save, and double-click wiki-agent once. The log is `logs/icloud.log` in the same folder
- **Don't run git in the knowledge base yourself** (including asking Claude to commit for you): the program only accepts versions it has verified itself; one extra commit makes it stop and wait for a person
