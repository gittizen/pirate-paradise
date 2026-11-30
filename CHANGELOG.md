# Changelog

Notable changes to Pirate Paradise. Format inspired by [Keep a Changelog](https://keepachangelog.com/).

The host package version tracks **Multimedia**. **Game** has its own version in `mods/registry.py`.

---

## [0.0.8] — 2026-11-25

### Multimedia
- Audio controls laid out in clearer rows; format hint next to download progress
- Same audio processing (loudness / denoise / gain) in **Local media**
- Denoise as a simple **Denoise** checkbox (mild)

---

## [0.0.7] — 2026-11-25

### Multimedia
- Two denoise strengths in the UI (mild / medium) — simplified again in 0.0.8

---

## [0.0.6] — 2026-11-24

### Multimedia
- Speech denoise via ffmpeg; pipeline: denoise → loudness → gain
- Works with “unchanged” downloads (re-encode)

---

## [0.0.5] — 2026-11-24

### Multimedia
- Concrete “unchanged” labels (codec, kbps, mono/stereo, extension)
- Universal video convert: **MP4 720p / 1080p** (H.264 + AAC)

---

## [0.0.4] — 2026-11

### Multimedia
- Queue peek / reorder and draft restore
- Mouse-wheel scrolling; source + convert formats
- Icons, shortcuts, folder paths

### Game (toward v0.0.3)
- Saga watchlist, column sorting
- Epic / Amazon search (CheapShark), GOG catalog

---

## [0.0.3] — installer

### Host / Multimedia
- Build `PirateParadise-0.0.3-setup.exe`

### Game v0.0.3
- Battle.net (catalog + search, best-effort)
- Finer toast controls (item cap, store/price/discount, DLC in alerts)
- DLC under watched parents (Steam appdetails, GOG, Battle.net)

---

## [0.0.2] — installer

### Host / Multimedia
- Build `PirateParadise-0.0.2-setup.exe`
- Core download, MP3, queue, local media

### Game (early)
- Steam / Epic / GOG / Rockstar deals pipeline
- Scheduled alerts, watchlist

---

## [0.0.1] — first package

- First packaged Pirate Paradise build

---

## Mod notes

- **Multimedia** and **Game** are host extensions — toggled in App settings.
- Game-only: `Pirate Paradise.exe --mode deals` or `spustit-deals.bat`.
- Both mods can run in one window (full mode).
