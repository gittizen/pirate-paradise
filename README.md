# Pirate Paradise

Windows desktop app for downloading and tagging media, plus optional game-deal alerts.  
One host process, **modular extensions** — each mod runs **alone** or **together** in the same window.

| | |
|---|---|
| **Host** | Pirate Paradise |
| **Multimedia mod** | v0.0.8 |
| **Game mod** | v0.0.3 |
| **Platform** | Windows 10+ |
| **UI languages** | English / Czech |

---

## How it works

Pirate Paradise is a **host**. Features ship as mods you can enable or disable:

| Mod | Role | Standalone | Combined |
|-----|------|------------|----------|
| **Multimedia** | Download (yt-dlp), formats, denoise / loudness, local tags & convert | Yes (`spustit.bat` / full app) | Yes |
| **Game** | Sale watchers (Steam, Epic, GOG, Rockstar, Battle.net…), watchlist, Windows toasts | Yes (`spustit-deals.bat` / `--mode deals`) | Yes |

Mods are **extensions of one program**, not separate apps. They share theme, language, and the main window.

```text
Pirate Paradise (host)
├── Multimedia mod  →  Download, Local media
└── Game mod        →  Games on sale, Game settings
```

---

## Install / download

### Windows installer (recommended)

1. Open [**Releases**](https://github.com/gittizen/pirate-paradise/releases)
2. Download `PirateParadise-*-setup.exe`
3. Run the installer (no admin required — installs under the user profile)

Shortcuts created:

- **Pirate Paradise** — full app (mods per App settings)
- **Pirate Paradise — Game** — Game mod only (`--mode deals`)

### From source

1. Install [Python 3](https://www.python.org/downloads/)
2. Clone this repository
3. Run `spustit.bat` (host + Multimedia) or `spustit-deals.bat` (Game only)

```bat
spustit.bat
spustit-deals.bat
```

Dependencies install from `requirements.txt`. Audio/video conversion needs **ffmpeg** (`winget install Gyan.FFmpeg`).

---

## Multimedia mod

- Download tracks / albums / audiobooks (yt-dlp)
- Formats: MP3, unchanged source (codec details), MP4 720p/1080p, MKV…
- Loudness match, denoise, gain
- Download queue, covers, tags
- **Local media** — retag files and apply the same audio processing

## Game mod

- Deals & watchlist (Steam, Epic, GOG, Rockstar; Ubisoft/Amazon best-effort; Battle.net catalog)
- Filters and scheduled Windows toast alerts
- Optional DLC / expansions under watched titles

---

## Versions

Changelog: [CHANGELOG.md](CHANGELOG.md)  
Binaries (current and older): [Releases](https://github.com/gittizen/pirate-paradise/releases)

---

## License

See [LICENSE](LICENSE). Built as a personal Windows tooling project — focused on useful workflows and clean UX.
