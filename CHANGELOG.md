# Changelog

## Unreleased

- `tools/translate_merge.py`: Argos machine-translation merge into
  bilingual `.lrc` lines + `.en.lrc` sidecars (per-language gating).
- `tools/align.py`: Whisper-anchor retiming (`shift` / `piecewise` /
  `verify`) for LRCs whose source edit differs from your file.
- `tools/embed_covers.py`: generalised MusicBrainz-first cover/tag
  embedder for arbitrary files.
- `spdl` fish wrapper for spotDL (Spotify-sourced downloads).
- fetch: two-pass strong/trailer matching, junk-segment filtering,
  fuzzy-match validation, `--retag`.

## 0.1.0

- `fetch-lyrics`: LRCLIB synced-sidecar fetcher with messy-title candidate
  generation (pipe segments, reversed Title–Artist, parenthetical artist
  extraction), validated matching, trailer tolerance, `--offset`,
  `--rename` (with variant-qualifier preservation) and `--retag`.
- `lyrics-sync`: mpv-backed synced display plus MPRIS follower with a
  reference-style curses layout (titlebar, wrapped viewport, delta scroll
  with idle snap-back).
- `ytdl`/`spdl`/`biglyrics`/`playmusic` fish wrappers; kew alt-layout +
  white-lyrics theme patch installer.
