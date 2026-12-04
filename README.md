# Tarkov Flea Prices

A flea market price website for Escape from Tarkov's **Seasonal** market.
**Open it: https://zskylar-hz.github.io/Tarkov-Overlay/** (nothing to install).

Two tabs:

**Flea**
- **Price search** (left): search any item by name or short name (`ledx`, `gpu`, `m4a1`...).
  Each row shows the item name above its picture and the **current lowest flea price**, with
  how long ago that price was seen.
- **Items I want to keep** (right): tick the box next to any item to add it here. Set how many
  you have (1-25) with the up / down arrows, the arrow keys, or by typing; the price is
  multiplied out and the whole list is totalled. Untick to remove.

**Ammo**
- Every round with the **armor class it pierces** (1-6, plus its penetration value) and its
  **flesh damage** (buckshot shows pellets × damage). Filter by caliber, search, and sort by
  armor pierce, damage or name.
- Tick a round to add it to **Ammo I want to keep**.

"Pierces armor class N" uses the usual rule of thumb: a round reliably goes through class N
armor when its penetration is at least 10 × N.

Everything comes straight from [tarkov.dev](https://tarkov.dev). The page checks for new data
every **60 seconds**; tarkov.dev itself publishes new prices about every **10 minutes**, and
each time only re-prices the items its scanner saw again. The top bar shows when the prices
you're looking at were published. A price that changes while the page is open gets a green ▲
or red ▼ with the old price. Your lists are saved in your browser. The whole
site is the one file `index.html`.

## Removing the old overlay

The Tarkov overlay and the local price website that used to be here are retired. To remove
everything they installed on your PC (background launcher, shortcuts, the app folder with its
Python libraries, settings), open PowerShell and run:

```powershell
irm https://raw.githubusercontent.com/zSkylar-Hz/Tarkov-Overlay/main/uninstall.ps1 | iex
```
