# Pirate Paradise

Windows aplikace pro stahování a úpravu médií a hlídání herních slev.  
Jeden program, **rozšiřitelný módy (mods)** — každý mód funguje **sám** nebo **spolu** v jednom okně.

| | |
|---|---|
| **Host** | Pirate Paradise |
| **Multimedia mod** | v0.0.8 |
| **Game mod** | v0.0.3 |
| **Platforma** | Windows 10+ |
| **Jazyk** | čeština / angličtina |

---

## Jak to funguje

Pirate Paradise je **host** (obal). Do něj se zapínají módy:

| Mód | Co dělá | Samostatně | Dohromady |
|-----|---------|------------|-----------|
| **Multimedia** | Stahování (YouTube aj.), formáty, odšumění, hlasitost, lokální štítky, převody | ano (`spustit.bat` / plná aplikace) | ano |
| **Game** | Hry ve slevě (Steam, Epic, GOG, Rockstar, Battle.net…), sledované, toast oznámení | ano (`spustit-deals.bat` / `--mode deals`) | ano |

V **Nastavení aplikace** můžeš módy zapnout nebo vypnout.  
Oba módy běží jako **rozšíření jednoho programu**, ne jako dvě oddělené aplikace — sdílí vzhled, jazyk a okno.

```text
Pirate Paradise (host)
├── Multimedia mod  →  Stáhnout, Lokální média
└── Game mod        →  Hry ve slevě, Nastavení her
```

---

## Instalace / stažení

### Windows instalátor (doporučeno)

1. Otevři [**Releases**](https://github.com/gittizen/pirate-paradise/releases)
2. Stáhni `PirateParadise-*-setup.exe`
3. Spusť instalátor (nevyžaduje admin — instaluje do uživatelského profilu)

Po instalaci vzniknou zástupci:

- **Pirate Paradise** — plná aplikace (oba módy podle nastavení)
- **Pirate Paradise — Game** — jen herní mód (`--mode deals`)

### Ze zdrojového kódu

1. Nainstaluj [Python 3](https://www.python.org/downloads/)
2. Stáhni nebo naklonuj tento repozitář
3. Spusť `spustit.bat` (Multimedia + host) nebo `spustit-deals.bat` (jen Game)

```bat
spustit.bat
spustit-deals.bat
```

Potřebné knihovny se doinstalují z `requirements.txt`. Pro převody zvuku/videa je potřeba **ffmpeg** (`winget install Gyan.FFmpeg`).

---

## Multimedia mod

- Stahování skladeb / alb / audioknih (yt-dlp)
- Formáty: MP3, beze změny (s detaily kodeku), MP4 720p/1080p, MKV…
- **Srovnat hlasitost**, **Odšumit**, gain
- Fronta stahování, obaly, štítky
- **Lokální média** — úprava tagů a stejné úpravy zvuku

## Game mod

- Slevy a sledované hry (Steam, Epic, GOG, Rockstar, Ubisoft/Amazon best-effort, Battle.net katalog)
- Filtry, plánovaná oznámení (Windows toast)
- DLC pod sledovanými hrami (volitelně)

---

## Verze

Přehled změn: [CHANGELOG.md](CHANGELOG.md)  
Stažení starších i aktuálních buildů: [Releases](https://github.com/gittizen/pirate-paradise/releases)

---

## Licence / autor

Soukromý studentský projekt — Filip.
