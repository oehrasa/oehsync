# oehsync

**Synced lyrics for your local music library:** download with yt-dlp, fetch
timed `.lrc` sidecars from LRCLIB, and follow along in kew or a big-font
terminal pane. Built for messy, tagless, trailer-named downloads.

![License: GPLv3](https://img.shields.io/badge/license-GPLv3-blue)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)

## ✨ Features

- 🎵 `ytdl`: download MP3 + tags/art + synced `.lrc` in one step, with a
  search **picker that ranks official sources first** (Topic / VEVO / soundtrack)
- 🎯 Smart LRCLIB matching for messy titles: pipe segments, reversed
  `Title - Artist`, `(X Remix)` artists, trailer-embedded songs, with
  fuzzy false-positive guards
- 🏷️ Clean `Artist - Title [id]` filenames + retagging from the match
  (lossless, audio-hash verified; qualifiers like *sped up* preserved)
- 🎤 `spdl`: Spotify-sourced alternative via spotDL (official metadata,
  square art, synced sidecar)
- 🖥️ Display anywhere: kew's alt layout (visualizer + white lyric line) or
  `biglyrics`, a big-font MPRIS follower pane with delta-scroll + snap-back

## 🚀 Quickstart

Needs: `fish`, `kitty`, `ffmpeg`, `playerctl`, and
[kew](https://github.com/ravachol/kew) (Flatpak `com.kewplayer.kew` or native).

```bash
git clone https://github.com/oehrasa/oehsync.git ~/Projects/oehsync
cd ~/Projects/oehsync && ./install.sh
exec fish
```

```fish
ytdl "Artist - Song Title"                 # picker: ★ = official source, Enter = recommended
ytdl https://www.youtube.com/watch?v=...   # exact version, no picker
ytdl --replace <[VIDEOID]|filename substring> <URL|search>
                                           # swap in a better source; old file stays put until the new one checks out (sidecars carried over when durations match; thumbnail regenerated unless --keep-art)
kew                                        # F3 library → play → F4 track view
biglyrics                                  # optional second window: big lyrics pane
spdl "Artist - Song"                       # Spotify source (pipx install spotdl)
```

No picker? `ytdl --no-picker …` or `OEHSYNC_NO_PICKER=1` uses the first hit.
Already have the MP3? `fetch-lyrics file.mp3` adds just the sidecar
(`--force` refetch, `--artist/--title` manual override, `--offset` for
trailer-embedded songs).

## How it works

```
ytdl ─▶ yt-dlp (MP3 + embedded tags/thumbnail, [VIDEOID] in filename)
     └▶ fetch-lyrics ─▶ LRCLIB ─▶ <name>.lrc + clean rename/retag
kew / biglyrics ─▶ read the sidecar, highlight the current line
```

## kew setup (applied by `install.sh`)

- **Alt layout:** visualizer + synced lyric strip in a single window
- **White lyrics, colourful everything else:** stock album-derived theme
  with one line changed (`trackview.lyrics=15`); derivation only touches
  slots 101–104, so 15 passes through while the visualizer stays derived
- Notifications off, `t` neutralised (it cycles themes by default; moved to `F9`)
- **Play through once, in order:** repeat and shuffle pinned off. Enqueue
  songs with `Enter` in Library and playback advances through the queue,
  stopping at the end. Or launch a whole queue at once:

  ```fish
  playmusic play ~/Music/*.mp3   # every file in ~/Music, in order, once
  playmusic all                  # whole library, shuffled
  ```
- ⚠️ kew's **state file overrides kewrc** for theme/colour settings and is
  rewritten on exit. Quit kew before hand-editing either. Details in
  [`kew/README-kew.md`](kew/README-kew.md).

Keybindings: `F3` Library · `F2` Playlist · `F5` Search · `F4` Track view
(while playing) · `Tab` cycle views · `Space` play/pause · `h`/`l` prev/next
· `Enter` enqueue (Library) · `r` repeat (leave off for play-through-once)

## Extra tools (package modules; extras deps)

`lyrics-align` needs the `[align]` extra, `lyrics-translate` the
`[translate]` extra. First run downloads a Whisper model / Argos language
pack; after that everything works offline.

### Audit your library: `lyrics-audit`

```fish
lyrics-audit ~/Music            # one row per MP3: flags + language/line stats
lyrics-audit ~/Music --strict   # exit 1 if any coverage flag appears (scripts/CI)
```

Flags: `NO_ART` no embedded cover · `NO_TAGS` missing title/artist ·
`NO_LRC` no synced sidecar · `NO_EN` foreign-language lyrics without an
`.en.lrc` · `FIRST@Ns` first lyric line starts late · `GAPNs` long gap
between lines · `EARLY_END` last line ends before halfway. `FIRST@` and
`GAP` are often genuine (long intros, instrumental breaks), so verify
with `lyrics-align` before retiming anything.

### Fix out-of-sync lyrics: `lyrics-align`

```fish
lyrics-align verify "song.mp3" --lrc "song.lrc"
lyrics-align shift "song.mp3" --lrc "song.lrc"
lyrics-align piecewise "song.mp3" --lrc "song.lrc" --anchors 14.65:17.65,97.37:114.77
```

- `verify` only measures: prints `median offset` and `spread` (how much
  the offset wanders). Changes nothing.
- `shift` for a constant offset: writes `song.shifted.lrc`. Aborts when
  spread > 3s, because a single shift cannot fix drift.
- `piecewise` for drift (different edit, cuts): `--anchors` takes
  `lyric_time:actual_time` second pairs from the `verify` output
  (`ref`/`onset` columns). Writes `song.piecewise.lrc`.

Outputs are new files; diff by ear, then move the good one over the
`.lrc`. For translated tracks, align against `<name>.lrc.orig` (the
mono-language source) and re-run `lyrics-translate` afterwards.

### Translations: `lyrics-translate`

```fish
lyrics-translate --only VIDEOID   # one track, by the [id] in its filename
lyrics-translate                  # the built-in foreign-language track list
lyrics-translate --dry-run --only VIDEOID
```

Writes `<name>.en.lrc` and merges English into `<name>.lrc`, keeping the
original text as `<name>.lrc.orig`. Human translations override machine
translation: put a JSON map at `~/.cache/oehsync/human-translations.json`
keyed by video ID, each value aligned line-for-line to the non-empty
entries (see `--human-map`).

### Cover art and tags: `lyrics-covers`

```fish
lyrics-covers "song.mp3"                          # embed art + clean tags (skip if present)
lyrics-covers "song.mp3" --force-art              # redo art even if present
lyrics-covers "song.mp3" --backup-dir ~/.cache/oehsync/artbak
```

MusicBrainz art first, YouTube thumbnail fallback. Audio stays lossless
(stream copy, hash-verified).

## Related tools

| Tool | Best for | Gap it leaves |
|---|---|---|
| lrcget-cli | Batch sidecars for *tagged* libraries | Fails on tagless files; no YT-ID/trailer/retag |
| spotDL | Spotify downloads w/ tags, art, lyrics | YouTube-only sources; no local-file fetcher |
| beets | Full library manager + MusicBrainz tagging | Paradigm change; struggles with loose singles |
| syncedlyrics | Provider library (LRCLIB/Musixmatch/…) | No file pipeline |
| mpv-lrc / lyrics-in-terminal / termusic | In-player / plain display | No sidecar sync workflow |
| turbo-lyrics | Forced alignment of known lyrics | Needs vocal stems + heavy models |

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e . pytest
.venv/bin/pytest          # tests, no network needed
```

Layout: `bin/` wrappers · `oehsync/` modules (stdlib-only core; optional
extras for align/translate) · `fish/` snippets · `kew/` notes ·
`install.sh` idempotent installer with backups. See `CONTRIBUTING.md`
for documentation style.

## License

GPL-3.0-or-later for this project's code. kew, yt-dlp, ffmpeg and Argos
are external programs invoked at runtime, never bundled; kew's theme and
layout files are generated from your local kew install, not redistributed.
