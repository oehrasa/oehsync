#!/usr/bin/env python3
"""Audit a music library directory for art/tags/lyrics coverage.

Per MP3: embedded art, title/artist tags, .lrc sidecar (+ .en.lrc for
foreign-language lyrics), and timing sanity (first-line delay, largest
gap, last-line vs duration). Language is detected per line by script
(majority of non-credit lines).

Usage: audit.py [DIR]   (default ~/Music)   Exit code 1 with --strict
when NO_LRC / NO_EN / NO_ART / NO_TAGS flags are present.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")
CREDIT = re.compile(r"^(作词|作曲|Lyrics|Music by|Produced by)\b", re.I)


def probe(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries",
         "format=duration:format_tags=title,artist:stream=codec_type",
         "-of", "json", path], text=True)
    d = json.loads(out)
    tags = (d.get("format", {}) or {}).get("tags", {}) or {}
    pic = any(s.get("codec_type") == "video" for s in d.get("streams", []))
    return float(d["format"]["duration"]), bool(tags.get("title")), \
        bool(tags.get("artist")), pic


def parse_lrc(path):
    entries = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = TS.match(line.strip())
            if m:
                entries.append((int(m.group(1)) * 60 + float(m.group(2)),
                                m.group(3).strip()))
    return entries


def dominant_lang(entries):
    counts = {"JA": 0, "RU": 0, "AR": 0, "Latin": 0}
    n = 0
    for _t, text in entries:
        if not text.strip() or CREDIT.match(text.strip()):
            continue
        n += 1
        if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text):
            counts["JA"] += 1
        elif re.search(r"[\u0400-\u04ff]", text):
            counts["RU"] += 1
        elif re.search(r"[\u0600-\u06ff]", text):
            counts["AR"] += 1
        else:
            counts["Latin"] += 1
    if n == 0:
        return "none", 0.0
    lang, cnt = max(counts.items(), key=lambda kv: kv[1])
    return lang, cnt / n


def audit_file(path):
    base = os.path.splitext(path)[0]
    dur, has_title, has_artist, pic = probe(path)
    flags = []
    if not pic:
        flags.append("NO_ART")
    if not (has_title and has_artist):
        flags.append("NO_TAGS")
    info = f"dur={dur:.0f}s"
    lrc = base + ".lrc"
    if not os.path.exists(lrc):
        flags.append("NO_LRC")
        return flags, info + " lang=-"
    entries = parse_lrc(lrc)
    nonempty = [e for e in entries if e[1]]
    lang, share = dominant_lang(entries)
    foreign = lang != "Latin" and share >= 0.3
    if foreign and not os.path.exists(base + ".en.lrc"):
        flags.append("NO_EN")
    if entries:
        if entries[0][0] > 40:
            flags.append(f"FIRST@{entries[0][0]:.0f}s")
        gaps = [entries[i + 1][0] - entries[i][0] for i in range(len(entries) - 1)]
        if gaps and max(gaps) > 25:
            flags.append(f"GAP{max(gaps):.0f}s")
        if entries[-1][0] > dur + 2:
            flags.append("LAST>dur")
        if entries[-1][0] < dur * 0.5:
            flags.append("EARLY_END")
        info += f" lang={lang}({share:.0%}) lines={len(nonempty)} last={entries[-1][0]:.0f}s"
    return flags, info


def main():
    ap = argparse.ArgumentParser(description="Audit library art/tags/lyrics coverage")
    ap.add_argument("directory", nargs="?", default=os.path.expanduser("~/Music"))
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 if any NO_LRC/NO_EN/NO_ART/NO_TAGS flags")
    args = ap.parse_args()
    files = sorted(glob.glob(os.path.join(args.directory, "*.mp3")))
    strict_bad = False
    for f in files:
        flags, info = audit_file(f)
        if any(fl in flags for fl in ("NO_LRC", "NO_EN", "NO_ART", "NO_TAGS")):
            strict_bad = True
        print(f"{os.path.basename(f)[:58]:58s} {','.join(flags) if flags else '-':24s} {info}")
    print(f"\ntotal={len(files)}")
    return 1 if (args.strict and strict_bad) else 0


if __name__ == "__main__":
    sys.exit(main())
