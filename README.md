# Lyrical

**Expandable islands and a synced lyrics box for your Windows desktop.**

Lyrical adds small pills to the top of your screen that open when you hover over them, giving quick access to music, the time, system controls, your apps and your clipboard. A separate floating box shows the lyrics of the song you're playing.

**Version 1.3.0**

---

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Running Lyrical](#running-lyrical)
- [Using the app](#using-the-app)
- [Settings](#settings)
- [Project structure](#project-structure)
- [How it works](#how-it-works)
- [Your data and privacy](#your-data-and-privacy)
- [Troubleshooting](#troubleshooting)
- [Contributing and license](#contributing-and-license)

## Features

Only the Music island is enabled on first run. Turn the others on in Settings.

### Music island
- Album art, title and artist
- Seek bar and previous, play/pause and next buttons
- Click the cover to open the music app
- Heart a song to see a dot-matrix animation when it plays again

### Clock island
Nine faces: Digital (24-hour), Analog, Minimal, 12-hour, Date and time, Flip clock, Binary, Neon digital and Pastel dial.

### System island (Control Center)
- A 4-column tile grid: move and resize tiles with **Edit**
- Wi-Fi and Bluetooth controls, with network details
- Volume and display brightness sliders
- Quick tiles: mic mute, stay awake, dark mode, snip, lock, project, Task Manager and Windows Settings
- Battery icon with charging, energy saver and low states

### Shortcuts island
- Launch your apps with one click
- Group them into folders, with an open and close animation
- Rename the island and its folders in place

### Clipboard island
- Up to 20 recent items: text, images and copied files
- Copy an item again, delete it, or clear the history

### Drop Shelf island
- Drag files or text onto the pill, then drag them into another app
- Dragging out always copies; the shelf empties when Lyrical exits

### Performance island
- CPU and memory gauges, CPU history, network speed and uptime
- The busiest apps, battery time, process count and Lyrical's own usage
- The closed pill turns amber or red when CPU or memory stays high

### Lyrics box
- Synced lyrics from [LRCLIB](https://lrclib.net/) when available
- Original, English or romanized lyrics, when LRCLIB has a matching version
- Shows the artist and title while playback is paused
- Shows a music note during instrumental breaks
- Reopens at startup if you left it open
- Drag to move, drag an edge to resize
- Album-color or solid background, adjustable font and opacity
- Click-through mode, so it never blocks your mouse

### Settings app
- Windows 11-style layout with a search box
- Animated live preview of the islands and lyrics box
- Live clock face gallery
- Heart animation previews and a favorite songs list
- Review changes and apply them, or save and close
- Log viewer and reset to defaults

## Requirements

| Requirement | Notes |
|-------------|-------|
| Windows 10 or 11 | Uses Windows media, audio and device APIs |
| Python 3.13 | Version used by the project's automated check |
| Media player | Must support Windows media controls; Spotify is preferred by default |
| Internet | Needed to download lyrics |

Python packages are listed in [`requirements.txt`](requirements.txt): PySide6, pycaw, comtypes and the WinRT packages.

## Installation

```powershell
git clone https://github.com/AchalTyagi/Lyrical.git
cd Lyrical
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

These commands call the virtual environment's Python directly, so you don't need to activate it.

## Running Lyrical

Double-click `run.vbs` to start without a terminal window.

| Component | Command | Without a terminal |
|-----------|---------|--------------------|
| Main app | `.\.venv\Scripts\python.exe run.py` | `run.vbs` |
| Settings | `.\.venv\Scripts\python.exe run.py settings` | `run.vbs settings` |
| Log viewer | `.\.venv\Scripts\python.exe run.py logs` | `run.vbs logs` |

## Using the app

### Islands
Hover over a pill to open it. It closes shortly after your pointer leaves. Only one island is open at a time.

### Lyrics box
| Action | How |
|--------|-----|
| Move | Drag the box |
| Resize | Drag an edge or corner |
| Open Settings or quit | Right-click the box |

These need click-through to be off. You can switch it from the tray menu.

### Tray icon
Right-click it to open Settings, turn click-through on or off, or quit.

### Control Center
| Action | How |
|--------|-----|
| Arrange tiles | Click **Edit** |
| Move a tile | Drag it |
| Resize a tile | Click the round dot in its corner |
| Save | Click **Done** |
| See Wi-Fi details | Right-click the Wi-Fi tile |

**Dark mode** changes the theme for all of Windows.

### Shortcuts and folders
| Action | How |
|--------|-----|
| Add an app | Click **+**, then **Add app** |
| Create a folder | Click **+**, then **New folder** |
| Add to a folder | Open it and click **+** |
| Move or remove an app | Right-click the app |
| Rename | Click the folder or island title, type, and press **Enter** |
| Cancel renaming | Press **Esc** |
| Close a folder | Click **Back** or an empty area |
| Delete a folder | Right-click it; its apps return to the main view |

## Settings

| Page | What you can change |
|------|---------------------|
| General | Lyrics box, font, background, lyrics language, close confirmation |
| Music Island | Album art, lyrics and lyric width |
| Clock Island | Clock face |
| System Island | Which of Wi-Fi, brightness and volume controls appear |
| Shortcuts Island | Size and appearance |
| Clipboard Island | Size and appearance |
| Media Players | Preferred players, and whether to ignore all others |
| Advanced | Application logs and reset |
| About | App and local data details |

Each island page also has options to enable it and to change its closed size, colors, opacity, corner radius, top gap, animation speed and hide delay.

## Project structure

```
Lyrical/
├── main.py                  # app startup, media watcher, lyrics box, tray
├── run.py, run.vbs          # launchers
├── settings_app.py          # opens Settings on its own
├── log_viewer.py            # log window
├── lyrics.py                # LRCLIB search
├── requirements.txt
├── core/
│   ├── base.py              # shared island behavior and animation
│   ├── manager.py           # creates and positions islands
│   ├── layout.py            # layout shared with the preview
│   ├── controls.py          # Wi-Fi, Bluetooth, audio, brightness, battery
│   ├── quick_actions.py     # Control Center quick tiles
│   ├── child_processes.py   # starts and closes helper windows
│   ├── icons.py
│   └── logging_config.py
├── islands/                 # islands and the Control Center grid
├── settings/
│   ├── settings.py          # load, save and reset
│   ├── default_settings.json
│   └── settings_ui/         # window, preview, clock gallery, theme
├── widgets/                 # clock faces, seek bar, battery and other widgets
└── .github/                 # issue templates and compile check
```

## How it works

1. A background thread reads the current track from the Windows media session.
2. It looks up lyrics on LRCLIB and sends updates to the lyrics box and music island.
3. Settings runs as a separate process and writes `settings.json`.
4. The main app checks that file and applies changes while running.

## Your data and privacy

| Data | Where it goes |
|------|---------------|
| Preferences and shortcut paths | `settings/settings.json` (ignored by Git) |
| Track title and artist | Sent to LRCLIB to find lyrics |
| Clipboard history | Kept in memory; cleared when Lyrical exits |
| Favorite songs | `favorites.json`, next to your settings file (ignored by Git) |
| Logs | `%LOCALAPPDATA%\Lyrical\logs\` |

Logs and shortcut paths can contain your Windows username or file names. Check them before sharing.

## Troubleshooting

| Problem | What to try |
|---------|-------------|
| No track information | Check the player appears in Windows media controls, and add it under **Media Players** |
| No lyrics | Check your connection; not every song has synced lyrics |
| Can't drag or right-click the lyrics box | Turn click-through off from the tray |
| Brightness doesn't change | Many external monitors don't support software brightness control |
| App doesn't start | Run `.\.venv\Scripts\python.exe run.py` to see the error |
| Something else | Open the log viewer from **Settings > Advanced** |

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) before sending changes, and [SECURITY.md](SECURITY.md) to report a security concern.

Released under the [MIT License](LICENSE). Copyright (c) 2026 Lyrical contributors.
