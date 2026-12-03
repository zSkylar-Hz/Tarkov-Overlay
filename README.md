# Tarkov Flea Prices

A flea market price website that runs on your own PC, for Escape from Tarkov's
**Seasonal** market. Open **Tarkov Flea Prices** on your desktop, or go to
**http://localhost:8787** in any browser.

Two sections, side by side (stacked on a narrow window or phone):

- **Price search**: search any item by name or short name (`ledx`, `gpu`, `5.45 bs`...).
  Each row shows the item name above its picture and the **current lowest flea price**,
  with how long ago tarkov.dev last saw that price. *+ Need* adds the item to your list.
- **Items I need**: search an item and click *Add* (or press Enter) to put it on your list.
  Each item shows its picture and lowest flea price. Set how many you need with − / + and
  the price is multiplied out. The total cost of the whole list is shown at the top. The list
  is saved on your PC (`%APPDATA%\TarkovOverlay\needed.json`), so it's still there after a
  restart.

Prices are downloaded from [tarkov.dev](https://tarkov.dev) every **3 minutes**, and the page
updates itself (it shows a countdown to the next update).

## Install (one time)

Open **PowerShell**, paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/zSkylar-Hz/Tarkov-Overlay/main/install.ps1 | iex
```

That installs Python 3.12 if you don't have it, plus everything else, and sets the price
website to run in the background from Windows login.

**Updates** install by themselves while you're **not** playing Tarkov: at Windows login,
right after Tarkov closes, and once an hour while it isn't running. To update right now,
double-click **Update Tarkov Prices** on your desktop. Updates only ever come from this repo.

To remove everything: `uninstall.bat` (your Items I need list is kept).

## Files

```
install.bat / .ps1     one-time installer (Python, dependencies, background start)
launcher.py            background: keeps the website running, installs updates
website.py             the website (http://localhost:8787); prices refresh every 3 min
update_now.py          'Update Tarkov Prices' desktop button
tarkov_overlay/
  web/index.html       the page
  updater.py           GitHub self-update
```

The overlay that used to be part of this project was retired. The first time the new version
runs, it removes the overlay's files, shortcuts and libraries. Items from the overlay's
Needed list move to Items I need.
