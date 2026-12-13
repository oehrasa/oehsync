# oehsync

Synced LRC lyrics for a local music library: download with yt-dlp, fetch
timed lyrics from LRCLIB, and display them in kew (alt layout) or a
big-font follower pane.

## Quickstart (from scratch)

Prerequisites: `fish`, `kitty`, `ffmpeg`/`ffprobe`, `playerctl`, and
[kew](https://github.com/ravachol/kew) (Flatpak `com.kewplayer.kew`
recommended, or native package). `yt-dlp` is used if present.

```bash
git clone <this repo> ~/Projects/oehsync   # or copy the folder
cd ~/Projects/oehsync
chmod +x install.sh
./install.sh        # links CLIs, appends fish snippets, patches kew config
exec fish           # new shell picks up the functions
```

Then:

```fish
ytdl "Artist - Song Title"           # search picker (official sources ranked ★ first)
ytdl https://www.youtube.com/watch?v=VIDEO_ID
kew                                   # browse library (F3), search (F5)
biglyrics                             # second window: big synced lyrics pane
spdl "Artist - Song"                  # or a Spotify URL: see below
```

Search queries in `ytdl` open a picker over the top 5 YouTube results;
Topic/VEVO/soundtrack/official channels are starred and recommended
first (non-interactive shells auto-pick the top-ranked candidate, or use
`--no-picker` / `OEHSYNC_NO_PICKER=1` for blind first-hit behaviour).

### Official-source downloads via spotDL (optional)

`spdl` wraps [spotDL](https://github.com/spotDL/spotify-downloader)
(`pipx install spotdl`): it searches by Spotify metadata (ISRC/duration),
which avoids most fan-made variants that blind YouTube search hits, and
writes tagged MP3 + square album art + a synced `.lrc` sidecar
(`--generate-lrc`, Musixmatch/synced provider). Audio is sourced from the
best-matching YouTube Music/YouTube/SoundCloud upload — metadata is
official, audio provenance is still YouTube. If a download has no `.lrc`,
run `fetch-lyrics <file>` as the fallback. For purchased originals
(Bandcamp etc.), drop the files into `~/Music` and run `fetch-lyrics`.

## How it works

```
ytdl ──► yt-dlp (MP3 + embedded metadata/thumbnail, [VIDEOID] in filename)
     └─► fetch-lyrics --rename: tags → cleaned filename → YouTube-ID
         candidates, LRCLIB exact/search matched by duration (±5s; exact
         artist+title trailer matches accepted up to 45s with --offset),
         writes "<name>.lrc" sidecar, renames the file to
         "<matched artist> - <matched title> [<id>].mp3" (preserving variant
         qualifiers like sped up/remix from the original title), and rewrites
         title/artist tags from the match (lossless copy, audio hash-verified;
         cover art embedded by yt-dlp is preserved). Use --artist/--title to
         override matching when tags/filename are misleading.
kew (alt layout) ──► Track view: live visualizer + current lyric line;
                     bottom strip in Library/Playlist/Search views.
lyrics-sync --mpris ──► follows kew/VLC via MPRIS (playerctl), renders the
                     sidecar in a reference-style curses layout.
```

## kew configuration (applied by install.sh)

- **Alt layout** as `current.layout` (copied from your local kew install,
  with backup of the previous default).
- **Lyrics white, everything else album-derived:** stock
  `albumcolors.theme` with one line changed — `trackview.lyrics=15`
  (palette bright white). Album derivation only replaces slots 101–104,
  so 15 passes through untouched while the visualizer (slot 104) and
  title/artist keep their per-cover colours.
- `allowNotifications=0`, `visualizerColorType=3` (party).
- Binds: `t` neutralised to `collapseFolder` (the stock default cycles
  themes — a common footgun), theme cycling moved to `F9`.
- **`kewstaterc` overrides `kewrc`** for theme/colorMode/visualizer
  colour type and is rewritten on exit. The installer patches both files;
  quit kew before editing either by hand. See `kew/README-kew.md`.

Keybindings in kew (alt layout): `F3` Library, `F2` Playlist, `F5` Search,
`F4` Track view (**only works while playing**), `Tab`/`Shift+Tab` cycle
views, `Space` play/pause, `h`/`l` prev/next song, `Ctrl+g`
enqueue-and-play, `m` lyrics page (static list — prefer Track view).

## Verification checklist

1. `ytdl` a short CC/free video → MP3 in `~/Music` with embedded tags/art
   and a same-basename `.lrc` (or a clear `FAIL no synced lyrics` report).
2. `kew` → Library lists the track; play it → Track view shows visualizer
   + current lyric line in white; seek and confirm the line follows.
3. `biglyrics` in a second window → follows playback; arrow keys scroll
   with a relative offset, auto-snapping back to the current line after
   4s idle (`f` snaps immediately).
4. Re-run `./install.sh` → idempotent (no duplicate snippets/binds).

## Repository layout

```
bin/            entry-point wrappers (fetch-lyrics, lyrics-sync)
oehsync/        importable modules (fetch.py, display.py) — stdlib only
fish/           snippets appended to config.fish (marker-wrapped)
kew/            kewrc snippet notes + state-file gotchas (no vendored
                kew files: theme/layout are generated from your local
                kew install at install time)
tools/          phase-2 extras (covers, align, translate) — see below
install.sh      idempotent installer with backups
```

## Phase-2 tools (`tools/`, run with the venv python; not installed by install.sh)

- `tools/embed_covers.py` — MusicBrainz-first cover + tag embedder
  (YouTube thumbnail fallback), lossless remux with audio-streamhash
  verification and per-file backups. Generalised: any MP3 paths.
- `tools/align.py` — Whisper-anchor retiming for LRCs whose source edit
  differs from your file: `shift` (constant offset from measured
  anchors), `piecewise` (interpolate through `--anchors ref:file` pairs),
  `verify` (report candidate offsets). Accuracy ±1–2s; verify by ear.
- `tools/translate_merge.py` — offline Argos MT merge: writes
  `<name>.en.lrc` + merged `<name>.lrc` from `<name>.lrc.orig` backups,
  script-gated per language (ru/uk/ja/id/ar/de), translations cached.

## Related tools (and why this exists)

Every piece of this pipeline exists somewhere; no single tool covers
the yt-dlp-collected, tagless, misnamed, alternate-edit reality:

- **lrcget-cli** — excellent batch sidecar downloader for *tagged*
  libraries (parallel, watch mode, optional embed). Tested: it fails
  outright on tagless files (`No title was found`) and has no YouTube-ID
  recovery, trailer tolerance, retag/rename, translation or retiming.
- **spotDL** — Spotify-sourced downloads with embedded tags/art/lyrics
  (our `spdl` wrapper uses it as the official-source alternative).
- **beets** (+ lyrics/lrclib, fetchart, mbsync plugins) — full library
  manager paradigm (MusicBrainz matching, renames/moves your files).
  Powerful if you adopt beets wholesale; heavy for loose singles.
- **syncedlyrics** — provider library (LRCLIB/Musixmatch/Genius) that
  this fetcher's API usage mirrors; no file pipeline of its own.
- **mpv-lrc / lyrics-in-terminal / termusic** — in-player or plain-lyrics
  displays; ours is a synced *sidecar follower* (MPRIS) for kew/VLC.
- **turbo-lyrics / WhisperX** — forced alignment of known lyrics, but
  built around isolated vocal stems + wav2vec2 models; our `align`
  tool (phase 2) uses lightweight Whisper segment anchors instead.

## Related tools (and why this exists)

Every piece of this pipeline exists somewhere; no single tool covers
the yt-dlp-collected, tagless, misnamed, alternate-edit reality:

- **lrcget-cli** — excellent batch sidecar downloader for *tagged*
  libraries (parallel, watch mode, optional embed). Tested: it fails
  outright on tagless files (`No title was found`) and has no YouTube-ID
  recovery, trailer tolerance, retag/rename, translation or retiming.
- **spotDL** — Spotify-sourced downloads with embedded tags/art/lyrics
  (our `spdl` wrapper uses it as the official-source alternative).
- **beets** (+ lyrics/lrclib, fetchart, mbsync plugins) — full library
  manager paradigm (MusicBrainz matching, renames/moves your files).
  Powerful if you adopt beets wholesale; heavy for loose singles.
- **syncedlyrics** — provider library (LRCLIB/Musixmatch/Genius) that
  this fetcher's API usage mirrors; no file pipeline of its own.
- **mpv-lrc / lyrics-in-terminal / termusic** — in-player or plain-lyrics
  displays; ours is a synced *sidecar follower* (MPRIS) for kew/VLC.
- **turbo-lyrics** — forced alignment of known lyrics, but built around
  isolated vocal stems + wav2vec2 models; our `align` tool (phase 2)
  uses lightweight Whisper segment anchors instead.

## Related tools (and why this exists)

Every piece of this pipeline exists somewhere; no single tool covers
the yt-dlp-collected, tagless, misnamed, alternate-edit reality:

- **lrcget-cli** — excellent batch sidecar downloader for *tagged*
  libraries (parallel, watch mode, optional embed). Tested: it fails
  outright on tagless files (`No title was found`) and has no YouTube-ID
  recovery, trailer tolerance, retag/rename, translation or retiming.
- **spotDL** — Spotify-sourced downloads with embedded tags/art/lyrics
  (our `spdl` wrapper uses it as the official-source alternative).
- **beets** (+ lyrics/lrclib, fetchart, mbsync plugins) — full library
  manager paradigm (MusicBrainz matching, renames/moves your files).
  Powerful if you adopt beets wholesale; heavy for loose singles.
- **syncedlyrics** — provider library (LRCLIB/Musixmatch/Genius) that
  this fetcher's API usage mirrors; no file pipeline of its own.
- **mpv-lrc / lyrics-in-terminal / termusic** — in-player or plain-lyrics
  displays; ours is a synced *sidecar follower* (MPRIS) for kew/VLC.
- **turbo-lyrics** — forced alignment of known lyrics, but built around
  isolated vocal stems + wav2vec2 models; our `align` tool uses
  lightweight Whisper segment anchors instead.

## License

GPL-3.0-or-later for this project's own code (see `LICENSE`).
kew, yt-dlp, ffmpeg, Argos etc. are external programs invoked at runtime
and are **not** bundled; kew's theme/layout files are copied from the
user's local kew installation by the installer, never redistributed here.
