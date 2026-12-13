# Changelog

## Unreleased

- `tools/translate_merge.py` (phase 2): Argos machine-translation merge
  into bilingual `.lrc` lines + `.en.lrc` sidecars.
- `tools/align.py` (phase 2): Whisper-anchor retiming for LRCs whose
  source edit differs from the audio file.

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
