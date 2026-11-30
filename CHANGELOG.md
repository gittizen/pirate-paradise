# Changelog

Všechny významné změny Pirate Paradise. Formát inspirovaný [Keep a Changelog](https://keepachangelog.com/).

Host balíček sleduje hlavně verzi **Multimedia**. **Game** má vlastní číslo v `mods/registry.py`.

---

## [0.0.8] — 2026-11-25

### Multimedia
- Zarovnání ovládání zvuku (více řádků, nápověda formátu u průběhu stahování)
- Stejné úpravy zvuku (hlasitost / odšumění / gain) i v **Lokální média**
- Odšumění zpět jako jednoduchý checkbox **Odšumit** (mírná úroveň)

---

## [0.0.7] — 2026-11-25

### Multimedia
- Dvě úrovně odšumění v UI (mírně / středně) — později zjednodušeno v 0.0.8

---

## [0.0.6] — 2026-11-24

### Multimedia
- Odšumění řeči (ffmpeg), pořadí: odšumění → srovnání hlasitosti → gain
- Funguje i u „beze změny“ (re-encode)

---

## [0.0.5] — 2026-11-24

### Multimedia
- Konkrétní popisky „beze změny“ (kodek, kbps, mono/stereo, přípona)
- Převod videa do univerzálního **MP4 720p / 1080p** (H.264 + AAC)

---

## [0.0.4] — 2026-11

### Multimedia
- Fronta: náhled / přeuspořádání, draft
- Scroll kolečka, formáty ze zdroje + převody
- Ikona / zástupce, cesty ke složkám

### Game (v0.0.2 → vývoj směrem k 0.0.3)
- Sledované ságy, řazení sloupců
- Epic / Amazon search (CheapShark), GOG catalog

---

## [0.0.3] — instalátor

### Host / Multimedia
- Build `PirateParadise-0.0.3-setup.exe`

### Game v0.0.3
- Battle.net (katalog + search, best-effort)
- Jemnější správa toastů (max položek, obchod/cena/sleva, DLC v oznámení)
- DLC / datadisky pod sledovanými hrami (Steam appdetails, GOG, Battle.net)

---

## [0.0.2] — instalátor

### Host / Multimedia
- Build `PirateParadise-0.0.2-setup.exe`
- Základní stahování, MP3, fronta, lokální média

### Game (raná verze)
- Steam / Epic / GOG / Rockstar deals pipeline
- Plánovač oznámení, watchlist

---

## [0.0.1] — první balíček

- První spustitelný / archivní balíček Pirate Paradise

---

## Poznámky k módům

- **Multimedia** a **Game** jsou rozšíření hosta — zapínají se v Nastavení aplikace.
- Game lze spustit samostatně: `Pirate Paradise.exe --mode deals` nebo `spustit-deals.bat`.
- Oba módy mohou běžet současně v jednom okně (plný režim).
