# Contributing

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/pytest
```

Core (`fetch`, `display`, `download`) is stdlib-only. Audio/network tools
(`ffmpeg`, `yt-dlp`, `playerctl`, `mpv`, `kew`) are external programs
invoked at runtime — do not add them as Python dependencies.
Optional extras: `[align]` (faster-whisper), `[translate]`
(argostranslate — note it pulls torch via stanza; install the CPU wheel
first with `--index-url https://download.pytorch.org/whl/cpu` to avoid
the multi-GB CUDA stack).

## Documentation style (project-wide)

Write like a human talking to a busy reader:

- **Scannable first**: short intro, then bullets, tables, and code blocks.
  If a paragraph runs past ~4 lines, break it up.
- **Code before explanation**: show the command, then one line on what it does.
- **Don't explain the obvious**: no narrating what filenames, flags, or
  directories are for; assume a competent shell user.
- **Keep the README lean** (aim < 200 lines). Move depth into linked docs
  (`kew/README-kew.md`, tool `--help`/docstrings), not the front page.
- **No em dashes in the README**: use a colon, comma, semicolon, or a
  separate sentence instead.
- **No personal paths or secrets** in docs, examples, or code — use
  `$HOME` / placeholders (`VIDEO_ID`, `Artist - Title`).
- Update `CHANGELOG.md` with user-visible changes.

## Code conventions

- One behaviour per module; pure helpers (candidate generation, LRC
  parsing/shifting) stay unit-testable without network or subprocesses.
- Match functions must verify returned metadata before accepting it —
  fuzzy API results are guilty until proven innocent.
- Lossless audio handling only: stream-copy remuxes, verify with
  streamhash before replacing any file, and back up before overwriting
  user config (`*.bak-pre-oehsync-*` convention in the installer).
- Keep `bin/` wrappers thin; real logic lives in `oehsync/`.
