#!/usr/bin/env python3
"""``ytdl`` — download MP3s with yt-dlp and attach synced .lrc sidecars.

Bare search text (or ytsearchN: queries) goes through an interactive
picker that ranks official-looking sources (Topic / VEVO / soundtrack /
official channels) first; non-interactive runs fall back to the
top-ranked candidate. URLs and yt-dlp options pass through untouched.

Usage: ytdl [yt-dlp options] <URL|search text>...
       ytdl --no-picker <...>   (skip picker; searches use first hit)
"""
import os
import re
import subprocess
import sys

# yt-dlp options that take a separate value argument (picker must not
# mistake the value for a search query)
VALUE_OPTS = {
    "--cookies-from-browser", "--age-limit", "--format", "-f", "--output", "-o",
    "--exec", "--sleep-interval", "--max-downloads", "--playlist-items",
    "--batch-file", "--username", "--password", "--geo-bypass-country",
    "--min-views", "--max-views", "--dateafter", "--datebefore",
    "--match-title", "--reject-title", "--proxy", "--add-header",
    "--config-location", "--embed-metadata",  # safeguard; value-less in practice
}


class AbortDownload(Exception):
    pass


def is_url(a):
    return a.startswith(("http://", "https://")) or "://" in a or \
        a.startswith(("youtube.com/", "music.youtube.com/", "youtu.be/", "www.youtube"))


def parse_search_results(text):
    cands = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("|||")]
        if len(parts) < 5:
            continue
        vid, channel, dur_s, views = parts[0], parts[-3], parts[-2], parts[-1]
        title = "|||".join(parts[1:-3]).strip()
        try:
            dur = float(dur_s)
        except ValueError:
            dur = 0.0
        cands.append({"id": vid, "title": title, "channel": channel,
                      "duration": dur, "views": views})
    return cands


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def official_score(cand, query_artist=""):
    ch = (cand.get("channel") or "").lower()
    ti = (cand.get("title") or "").lower()
    score = 0
    if ch.endswith("topic"):
        score += 3
    if ch.endswith("vevo"):
        score += 3
    if "soundtrack" in ch:
        score += 2
    if "official" in ch:
        score += 2
    if query_artist and _norm(query_artist) and _norm(query_artist) in _norm(ch):
        score += 2
    if "official audio" in ti or "official music video" in ti:
        score += 1
    return score


def recommended_index(cands, query_artist=""):
    return max(range(len(cands)),
              key=lambda i: (official_score(cands[i], query_artist), -i))


def _fmt_dur(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}" if sec < 3600 else \
        f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def pick_candidate(cands, query="", input_fn=input, isatty=True, out=None):
    """Return chosen index, or None on quit. Non-TTY picks the
    official-ranked candidate automatically."""
    out = out or sys.stdout
    qa = query.split(" - ")[0].strip() if " - " in query else ""
    rec = recommended_index(cands, qa)
    for i, c in enumerate(cands):
        badge = "★ " if official_score(c, qa) >= 3 else "  "
        suffix = " (recommended)" if i == rec else ""
        print(f"{badge}{i + 1}. {c['title'][:64]} — {c['channel']} "
              f"[{_fmt_dur(c['duration'])}] views={c['views']}{suffix}", file=out)
    if not isatty:
        print(f"non-interactive: using #{rec + 1} (official-ranked)", file=out)
        return rec
    while True:
        try:
            ans = input_fn(f"Pick 1-{len(cands)} [default {rec + 1}], q=quit: ")
        except EOFError:
            return None
        ans = (ans or "").strip().lower()
        if ans in ("q", "quit"):
            return None
        if ans == "":
            return rec
        if ans.isdigit() and 1 <= int(ans) <= len(cands):
            return int(ans) - 1
        print(f"invalid choice {ans!r} — enter a number 1-{len(cands)} or q", file=out)


def search_candidates(query, n=5):
    tmpl = "%(id)s ||| %(title)s ||| %(channel)s ||| %(duration)s ||| %(view_count)s"
    r = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--no-update", "--print", tmpl,
         f"ytsearch{n}:{query}"],
        capture_output=True, text=True, timeout=180)
    return parse_search_results(r.stdout)


def resolve_argv(argv, picker=True, input_fn=input, isatty=None, search_fn=None):
    """Replace bare search arguments with chosen watch URLs."""
    if isatty is None:
        isatty = sys.stdin.isatty()
    search_fn = search_fn or search_candidates
    out = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            out += argv[i:]
            break
        if a.startswith("-") and a != "-":
            out.append(a)
            if a in VALUE_OPTS and i + 1 < len(argv):
                out.append(argv[i + 1])
                i += 2
                continue
            i += 1
            continue
        if is_url(a):
            out.append(a)
            i += 1
            continue
        # collect consecutive bare words as one query
        words = []
        while i < len(argv) and not argv[i].startswith("-") and not is_url(argv[i]):
            words.append(argv[i])
            i += 1
        query = " ".join(words)
        m = re.match(r"ytsearch(\d*)?:(.*)$", query)
        if m:
            n = int(m.group(1)) if m.group(1) else 5
            qtext = m.group(2).strip()
        else:
            n, qtext = 5, query
        if not picker:
            out.append(f"ytsearch1:{qtext}")
            continue
        cands = search_fn(qtext, n)
        if not cands:
            print(f"no search results for: {qtext}")
            raise AbortDownload
        idx = pick_candidate(cands, qtext, input_fn=input_fn, isatty=isatty)
        if idx is None:
            print("aborted")
            raise AbortDownload
        out.append(f"https://www.youtube.com/watch?v={cands[idx]['id']}")
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    picker = "--no-picker" not in argv and not os.environ.get("OEHSYNC_NO_PICKER")
    argv = [a for a in argv if a != "--no-picker"]
    try:
        resolved = resolve_argv(argv, picker=picker)
    except AbortDownload:
        return 130
    template = os.path.expanduser("~/Music/%(title)s [%(id)s].%(ext)s")
    cmd = ["yt-dlp", "-x", "--no-update", "--audio-format", "mp3",
           "--embed-metadata", "--embed-thumbnail", "-o", template,
           "--print", "after_move:filepath"] + resolved
    files = []
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    for line in proc.stdout:
        print(line, end="")
        p = line.strip()
        if p and os.path.isfile(p):
            files.append(p)
    proc.wait()
    if proc.returncode not in (0, 101):  # 101 = partial playlist errors
        print(f"yt-dlp exited with {proc.returncode}")
        if not files:
            return proc.returncode or 1
    from oehsync.fetch import process as fetch_process
    ok = True
    for f in files:
        ok = fetch_process(f, False, 0.0, True, True) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
