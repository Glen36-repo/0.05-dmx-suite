# Getting started

## Install

Run `0.05-DMX-Suite-Setup-<version>.exe`. It installs the app, asks where to keep your show file (default `OneDrive\Music\0.05 DMX Suite\0.05 shows.dms`), starts a new one from the starter shows, and can connect Claude Desktop (optional). Python isn't needed.

Open **0.05 DMX Suite** from the Start menu. The lights keep running when you close the window; quit from the tray icon.

## Try it without lights

The simulator runs everything with no DMX interface or MIDI devices:

```bash
dmx-suite run --sim
```

Type `help` at the `dmx>` prompt, or open http://localhost:8505/ for the screens.

## What's where

- **Show file (`.dms`):** your fixtures, rigs, scenes, shows, setlists, Override panels and MIDI maps in one file. With **Auto-save** (the default) every change is saved into it about a second after you stop editing (straight away on Save, opening another file or quitting); with **Manual save** (Files page, per laptop) changes wait until **Save** or **Ctrl+S**, the title shows **●** while there are some, and you're asked before opening another file or quitting. Back it up like any document (OneDrive does this for you). The app opens the last show file used on this laptop; if it isn't there (OneDrive not synced yet), it says so and opens the default show folder. Double-click a `.dms` to open it. On the **Files** page: Open, Save as, New from starter show, Download / Upload (from a phone) and recent files, plus undo and redo for every change since the app started, and the backups. Older versions kept a show folder instead; that still works, and Files → Save as makes a `.dms` of it.
- **App data** (`%LOCALAPPDATA%\0.05 DMX Suite`): the log file and where the show was up to, for carrying on after a restart.

## When the app opens

Every launch (v7): **MASTER on**, haze off, and the **Autopilot on at LOW** (with LOW's Darkness), switched on as soon as a DMX output is connected. To carry on with whatever was playing when the laptop stopped instead, pick **Resume what was playing** under Setup › Start-up.

## Finding your way round

The menu on the left is grouped: **Perform** (Live, Autopilot, Override), **Build** (Scenes, Shows, Review, Palettes), **Rig** (Layout, Fixtures, Heads, MIDI) and **System** (Monitor, Setup, Files). ☰ folds it to icons. On a phone it's a bar along the bottom with Live, Autopilot, Override, Scenes and Shows; **More** opens the rest. Folding sections (Addresses, the MIDI mapping table, the generator) stay as you last left them on that screen.

**ⓘ** next to a heading or control explains it in a few lines; tap it again, tap anywhere else or press Esc to close it. **More in the manual** opens the right part of this manual inside the app (a new tab in a browser, a side panel in the desktop window), and works without internet.

## Phones and the PIN

The app only answers the laptop until you allow phones. On the **Setup** page:

1. Type a PIN (4 or more characters) and **Save PIN**.
2. Tick **Phones and other computers can connect**.
3. On a phone on the same Wi-Fi, scan the QR code (or type the address) and sign in with the PIN.

**Which Wi-Fi.** The phone talks to the laptop over plain `http`, so the PIN and everything it sends can be read by anyone else on the same network. Use a network you control: the laptop's own **Mobile hotspot** (Windows Settings › Network & internet) or the band's router. Don't turn phone access on over a venue's guest Wi-Fi.

A phone stays signed in until it's unused for 12 hours (changeable), the PIN changes, or phone access is turned off. Tick **Ask for the PIN on this computer too** to lock the laptop's screen as well.

## Updates

With internet, the app looks for a new version shortly after it opens, then every four hours while it's open. If there is one, **Update to …** appears beside the status strip and on **Setup**. It never updates by itself.

1. Press **BLACKOUT**. It won't update while lights are on, or with gig lock on.
2. Press **Update to …** and confirm. Say **Yes** when Windows asks.
3. The app closes, updates and opens again on the same show file, the way it always starts, so the lights may come on.

If the download fails or you say No to Windows, nothing changes and the app stays open. If you use Claude Desktop with the 0.05 tools, restart it afterwards.

Show files from an older version are upgraded automatically the first time the new version runs, and the originals are kept in `.backups`.

## Connect to Claude (optional)

Claude Desktop or Claude Code on the laptop can read and change your show in plain words ("make a slow blue scene with the heads on the kit", "five moody scenes for the slow songs"). Everything Claude changes is checked against the rules like your own changes, backed up and undoable, and gig lock stops it.

On the **Setup** page, **Connect to Claude** shows a checklist for a new laptop:

1. Install 0.05 DMX Suite (the Claude tools come with it)
2. Install Claude Desktop or Claude Code and open it once
3. Press **Connect**
4. Restart Claude: 0.05 DMX Suite then shows in its connectors list

Under the checklist, each Claude app on the laptop says whether it's connected to this show. **Update** points it at the show you have open now; **Disconnect** takes the 0.05 tools out again. Your other Claude settings are kept, and the previous settings file is saved next to it as `.bak`. The **Claude** light in the status strip shows whether Claude is connected and when it last checked in; tap it to open this section. Once Claude is connected the section is folded; tap its heading to open it. Connecting can only be done on the laptop itself, not from a phone, and Claude can't connect or disconnect itself.

The installer's Claude option and `dmx-suite claude-setup` connect Claude Desktop the same way.

**Which show Claude changes.** While the app is running, Claude works on the show the app has open, even if Claude was connected to a different file: it follows the app (and says so in the log). Ask Claude for `get_status` to see both. With the app closed, Claude edits the show file it's connected to. Each change Claude saves ends **(live)** (the running app has it) or **(file only)** (written to the file; the app picks it up when it opens). Claude never starts the lights or opens a USB port, so it can't fight the app for the node or the Open DMX. Keep one show file for gigs (the band's is `OneDrive\Music\0.05 DMX studio\0.05 GIG.dms`) and point the app and Claude at it with **Update**.

