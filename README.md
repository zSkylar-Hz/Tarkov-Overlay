# Tarkov Loot Overlay

A transparent, click-through overlay for Escape from Tarkov. It reads item names off
your screen and outlines each item by **your** rules. Only the item's border is colored:

| Color | Meaning |
|---|---|
| **Green** | Value per inventory slot is at or above your threshold (default **15k per slot**) |
| **Red** | Below the threshold |
| **Purple** | On your **Needed** list (control panel → *Needed* tab: search an item, Add) |
| Gray | Ammo you haven't tagged in the Ammo tab (label shows pen / damage) |

You can force any item to always green or always red in the Items tab.

Each item gets a label with its **best sell price** and where to get it (Flea, or the best
trader). Multi-slot items also show per-slot value. Ammo labels show **Pen / Damage**
instead (`P44 D49`, and `D39x8` for buckshot).

Prices, hideout requirements and ammo stats come from the free [tarkov.dev](https://tarkov.dev)
JSON data service (`json.tarkov.dev`), cached and refreshed every 15 minutes. The market is
**Seasonal** by default. *Settings → Market* can switch it to **Regular PvP**. PvE is never used.
If prices can't be loaded, the bottom-left of the panel says so, and the last prices that did
load are kept. Tick *No Flea Market* if your character can't use the flea, to use trader prices only.

## Simple mode (default): vendor price on every item

Every item the overlay recognizes gets a white outline and its best **vendor (trader) sell
price** with the trader's name, e.g. `29k Therapist`. Ammo also shows pen / damage. Your
equipped gear column is skipped. Untick *Settings → Simple mode* to go back to the
green / red / purple rules below.

## Flea market website

A searchable flea market price list runs in the background on your own PC. Open
**Tarkov Flea Prices** on your desktop, or go to **http://localhost:8787** in any browser.

- Search any item by name or short name (`ledx`, `gpu`, `5.45 bs`...).
- Each row shows the item name above its picture and the **current lowest flea price**,
  with how long ago tarkov.dev last saw that price.
- Prices are re-downloaded from tarkov.dev every **3 minutes**, and the page updates
  itself (it shows a countdown). It uses the same market as the overlay (Seasonal).
- The background launcher starts it at Windows login and keeps it running. It doesn't
  depend on Tarkov being open. Item pictures are saved in `%APPDATA%\TarkovOverlay\icons`.

## What gets highlighted

- **The container or body you're looting**: everything in it. Tarkov shows it on the right side
  of the screen. If your layout differs, use *Settings → Set loot area...* and drag a box over it.
- **Your own inventory**: only items you **looted this raid**: an item shows once it has
  been seen in a container/body and then lands in your inventory. Everything you brought in
  is learned as yours the moment it's seen (also when you scroll your backpack into view
  later), so it never gets a label. This memory starts fresh when you're back in your
  **stash** (out of raid), or when you press **F7**. Your stash itself isn't priced unless
  you tick *Also price everything in my stash*.
  (Items picked up straight off the ground never pass through a loot panel, so they don't
  get a label in your bag; they do get one while you hover them.)
- **Hover tooltips / inspect window**: the price appears next to the full item name.

All of these can be switched on/off under *Settings → What to show*.

## Install (one time)

Open **PowerShell** (Start menu → type "PowerShell" → Enter), paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/zSkylar-Hz/Tarkov-Overlay/main/install.ps1 | iex
```

That installs Python 3.12 if you don't have it, plus everything else, and sets the overlay to
start by itself. (Alternative: download the repo as a ZIP, unzip, double-click `install.bat`.)

In Tarkov, set **Settings → Graphics → Screen mode = Borderless**. Windows can't draw overlays
on top of exclusive fullscreen games.

After that you never have to run anything: **just open Tarkov.** A small background launcher
starts when you log into Windows. When `EscapeFromTarkov.exe` starts, the overlay opens straight
away, and it closes when Tarkov does. The control panel starts minimized: press **F10** to open
it. Log: `%APPDATA%\TarkovOverlay\launcher.log`.

**Update right now:** double-click **Update Tarkov Overlay** on your desktop while Tarkov is
closed. It installs the latest version and anything it needs, then tells you it's done.

**Auto-update:** updates are only checked and installed while you are **not** playing: when
you log into Windows, right after Tarkov closes, and once an hour while the game isn't running.
Nothing is downloaded or restarted while Tarkov is open. A new version is installed by itself,
with any new dependencies. Every start also checks that all dependencies are installed and
repairs any that are missing. Updates only ever come from that
repo, which only its owner can push to.

To remove everything: `uninstall.bat` (your settings and tags in `%APPDATA%\TarkovOverlay` are kept).

OCR uses RapidOCR, which the installer sets up (the Windows OCR engine is a fallback).

## Hotkeys

| Key | Action |
|---|---|
| F7 | New raid: forget looted items (everything in your inventory now counts as yours) |
| F8 | Overlay on/off |
| F9 | Scanning on/off |
| F10 | Show/hide the control panel |

You can change these in `%APPDATA%\TarkovOverlay\settings.json`, using pynput format
such as `"<ctrl>+<f8>"`.

## Control panel

- **Items tab**: search every item (including weapon parts), sort by flea / trader /
  per-slot value. Select rows and mark them *Always green*, *Always red*, or *Add to
  Needed*. *Clear* goes back to the price rule.
- **Needed tab**: your own list of items you need (quests, hideout, crafts). They show
  purple in game. Remove them once you have enough.
- **Ammo tab**: filter by caliber and sort by pen, damage or armor damage. Tag rounds green
  (pick up) or red (drop). There are also quick rules: *Green if pen ≥ N* / *Red if pen < N*
  apply to the rows currently shown, so you can filter one caliber and tag it in two clicks.
- **Settings tab**: green threshold, per-slot vs total value, flea price source (last low or
  24h average), an optional % to subtract for flea fees, the No Flea Market option, what to
  show, loot area, scan rate, monitor, OCR options.

Settings and tags are saved in `%APPDATA%\TarkovOverlay\`.

## How recognition works

The app only works while the inventory is open. It recognizes the inventory by the tab bar
(OVERALL · GEAR · HEALTH ...). The first time it reads the tab bar; after that it
remembers what the bar looks like, so the check takes about 2 ms and labels disappear as
soon as you close the inventory. When the inventory opens it reads the loot panel first
and shows it straight away, then your inventory. After that it only re-reads what changed.

Each read (every 0.25 s, only while Tarkov is the focused window):

1. Screenshots the monitor (`mss`).
2. Runs OCR (RapidOCR) on the part of the screen that changed.
3. Matches the words against every item's **short name**, the text in the top-right corner of
   each tile. It handles common OCR slips (l/I/1, O/0) and does fuzzy matching on longer
   names. Full names in hover tooltips and inspect windows are matched too.
4. Uses the item's size from tarkov.dev and the slot size (63 px at 1080p, scaled to your
   resolution) to draw the outline over the full tile.

The overlay window is excluded from screen capture, so the app never reads its own labels
(Windows 10 2004 or newer).

## Tuning / troubleshooting

- **Outlines are offset or the wrong size**: adjust *Inventory slot size at 1080p*.
  Rotated items get a wrong-shaped box (we can't tell they're rotated from the text alone).
- **Items not detected**: raise *OCR upscale* to 2.5–3. Then click **Save OCR debug
  snapshot** and look at `%APPDATA%\TarkovOverlay\debug\ocr.txt` to see exactly what OCR read.
- **Scans are slow**: lower the upscale or raise the scan interval. The status bar shows the
  time per scan.
- **Short names shared by several items** show a `?` with the highest-value match.
- **Overlay not visible**: make sure the game is in Borderless mode and press F8.
- **Status says "Inventory closed - idle" while it's open**: the status line also shows the
  screen size it captured and what it read at the top of the screen. If the size isn't your
  game's resolution, set *Settings → Monitor* to the screen Tarkov is on (0 = automatic).
  "Screen capture is black" means Tarkov is in Fullscreen: switch it to Borderless. *Save OCR
  debug snapshot* works on this screen too (`debug/capture.png` shows what the app sees).

## Project layout

```
install.bat / .ps1       one-time installer (Python, deps, auto-start)
launcher.py              background: opens overlay with Tarkov, runs updates + website
website.py               flea price website (http://localhost:8787), refreshes every 3 min
main.py                  entry point, hotkeys, wiring
tarkov_overlay/
  data.py                tarkov.dev query, caching, best-price logic
  rules.py               green / purple / red decision + label text
  matcher.py             OCR words -> items -> tile rectangles
  tracker.py             loot area + "new since baseline" filtering
  areapicker.py          drag-a-box loot area picker
  updater.py             GitHub self-update
  ocr.py                 Windows OCR + Tesseract backends
  scanner.py             background capture/OCR loop
  overlay.py             transparent click-through drawing window
  panel.py               Items / Ammo / Settings UI
  config.py              settings + tags persistence
  winutil.py             focus check, capture exclusion, click-through
```
