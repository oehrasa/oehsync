# kew configuration notes (oehsync)

`install.sh` applies these to your kew config (Flatpak:
`~/.var/app/com.kewplayer.kew/config/kew/`, native: `~/.config/kew/`).
Everything is backed up first (`*.bak-pre-oehsync-<timestamp>`).

## Theme: white lyrics, album-derived everything else

Stock `albumcolors.theme` (colorMode 3) maps components to album-palette
slots 101–104 derived from each cover — including
`trackview.lyrics=101`, which makes lyric colour vary wildly per cover.
Changing that one line to a non-slot value:

```
trackview.lyrics=15        # palette bright white
```

leaves derivation untouched for every other component (visualizer slot
104, title/artist slots 102/103), because derivation only replaces
values in the 101–104 range. A hex value such as `#ffffff` on the lyrics
line gets overridden by derivation when the theme is named
"Album Colors" — palette indices outside 101–104 pass through.

The installer patches your *local* `albumcolors.theme` in place (backing
up the stock copy to `albumcolors.theme.stockbak` on first run) rather
than shipping a modified theme file.

## Alt layout

`alt.layout` (from your kew install's share dir) becomes
`current.layout`: every view gains a `timestamped_lyrics` strip and the
Track view shows the visualizer + current line. The previous default
layout is backed up next to it.

## State file gotchas (`kewstaterc`) — read this before debugging colours

kew persists runtime choices into `kewstaterc` **on exit**, and that
file **overrides `kewrc`** at startup for theme, colorMode and
visualizer colour type. Symptoms: "I changed kewrc but nothing changed"
= stale state file. Recovery (quit kew first):

```bash
sed -i -e 's/^theme=.*/theme=albumcolors/' \
       -e 's/^colorMode=.*/colorMode=3/' \
       -e 's/^visualizerColortype=.*/visualizerColortype=3/' \
  ~/.var/app/com.kewplayer.kew/.local/state/kewstaterc   # Flatpak path
```

Notes discovered empirically:
- With a hex-containing custom theme, kew rewrites `colorMode=2` into
  the state file on exit. Launches from that state still render
  correctly; don't fight it.
- Renaming a theme away from "Album Colors" makes the visualizer slot
  resolve to black in album mode; a fixed hex visualizer re-enables the
  derived gradient. The stock-name + palette-15 approach avoids both.
- `t` cycles themes by default and custom binds *add* to defaults rather
  than replacing them, so `t` is explicitly rebound to `collapseFolder`
  (harmless no-op in Track view) and cycling moved to `F9`.
- `m` (lyrics page) is a static full-text list; use the Track view
  (`F4`, only works while playing) or the bottom strip for synced display.

## Notifications

`allowNotifications=0` disables desktop popups on track change.
Discord RPC (`discordRPCEnabled=0`) is already off by default; leave it.
