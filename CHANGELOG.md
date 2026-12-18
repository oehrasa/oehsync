# Changelog

## Unreleased

- `lyrics-translate`: Argos machine-translation merge into
  bilingual `.lrc` lines + `.en.lrc` sidecars (per-language gating).
- `lyrics-align`: Whisper-anchor retiming (`shift` / `piecewise` /
  `verify`) for LRCs whose source edit differs from your file.
- `lyrics-covers`: generalised MusicBrainz-first cover/tag
  embedder for arbitrary files.
- `lyrics-audit`: library coverage/timing audit tool.
- README gains copy-paste usage for the extra tools.
- `ytdl --replace <OLD> <new URL|search>`: swap in a better source for an
  existing file (staged download; old sidecars carried over when the
  duration matches, fresh lyrics otherwise; thumbnail regenerated unless
  `--keep-art`; old file kept on any failure).
- `ytdl`: artist resolution from the video channel (when it matches a
  credit) or the first credit, including auto-generated descriptions;
  YouTube 403s retry once with the tv_embedded client.
- fetch: retagging keeps the existing album tag.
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
