# Tarkov Flea Prices

A flea market price website for Escape from Tarkov's **Seasonal** market.
**Open it: https://zskylar-hz.github.io/Tarkov-Overlay/** (nothing to install).

- **Price search** (left): search any item by name or short name (`ledx`, `gpu`, `5.45 bs`...).
  Each row shows the item name above its picture and the **current lowest flea price**, with
  how long ago that price was seen.
- **Items I want to keep** (right): tick the box next to any item and it's added to this list,
  with its picture, lowest price and the total of the whole list. Untick it to remove it. The
  list is saved in your browser.

Prices come straight from [tarkov.dev](https://tarkov.dev) and refresh every **3 minutes**
(the page shows a countdown). The whole site is the one file `index.html`.

## Removing the old overlay

The Tarkov overlay and the local price website that used to be here are retired. To remove
everything they installed on your PC (background launcher, shortcuts, the app folder with its
Python libraries, settings), open PowerShell and run:

```powershell
irm https://raw.githubusercontent.com/zSkylar-Hz/Tarkov-Overlay/main/uninstall.ps1 | iex
```
