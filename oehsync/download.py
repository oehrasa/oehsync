#!/usr/bin/env python3
"""``ytdl`` — download MP3s with yt-dlp and attach synced .lrc sidecars.

Bare search text (or ytsearchN: queries) goes through an interactive
picker that ranks official-looking sources (Topic / VEVO / soundtrack /
official channels) first; non-interactive runs fall back to the
top-ranked candidate. URLs and yt-dlp options pass through untouched.

Usage: ytdl [yt-dlp options] <URL|search text>...
       ytdl --no-picker <...>   (skip picker; searches use first hit)
       ytdl --replace <OLD> <URL|search text>...
           Download a new source for an existing library file and swap it
           in. OLD is a path, a [VIDEOID], a URL, or a unique substring of
           the filename in ~/Music. The old file is untouched until the new
           one is downloaded and its lyrics resolved: sidecars (incl.
           translations / hand-retimed .lrc) are carried over when the
           duration matches within 2s, otherwise the freshly fetched .lrc
           is used. The thumbnail is regenerated from the new source by
           default (--keep-art preserves the old embedded cover;
           --new-art explicitly selects the default).
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# yt-dlp options that take a separate value argument (picker must not
# mistake the value for a search query)
VALUE_OPTS = {
    "--cookies-from-browser", "--age-limit", "--format", "-f", "--output", "-o",
    "--exec", "--sleep-interval", "--max-downloads", "--playlist-items",
    "--batch-file", "--username", "--password", "--geo-bypass-country",
    "--min-views", "--max-views", "--dateafter", "--datebefore",
    "--match-title", "--reject-title", "--proxy", "--add-header",
    "--config-location", "--embed-metadata",  # safeguard; value-less in practice
    "--extractor-args",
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


def yt_info(url):
    """Full yt-dlp metadata for one video (no download); {} on failure."""
    try:
        out = subprocess.check_output(
            ["yt-dlp", "--no-playlist", "--no-update", "-J", url],
            text=True, stderr=subprocess.DEVNULL, timeout=180)
        return json.loads(out)
    except Exception:
        return {}


def channel_artist(channel):
    """'Artist - Topic' / 'ArtistVEVO' / 'Artist Official' -> 'Artist'."""
    name = (channel or "").strip()
    name = re.sub(r"\s*-\s*topic\s*$", "", name, flags=re.I)
    name = re.sub(r"\s*vevo\s*$", "", name, flags=re.I)
    name = re.sub(r"\s*official(\s+channel)?\s*$", "", name, flags=re.I)
    return name.strip()


def parse_provided(description):
    """Read the auto-generated 'Track · Artist · Artist…' line.

    YouTube's auto description starts with 'Provided to YouTube by …'
    followed by that line. Returns (track, [artists]); ('', []) if absent.
    """
    lines = [l.strip() for l in (description or "").splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if line.lower().startswith("provided to youtube by"):
            if i + 1 < len(lines) and "·" in lines[i + 1]:
                parts = [p.strip() for p in lines[i + 1].split("·") if p.strip()]
                if len(parts) >= 2:
                    return parts[0], parts[1:]
            break
    return "", []


def resolve_artist_title(info):
    """Primary artist + title from yt-dlp metadata.

    Channel wins only when it matches one of the credits; otherwise the
    first credit is used. Falls back to the channel when there are no
    credits at all.
    """
    credits = []
    for key in ("artist", "creator"):
        for part in re.split(r"[,·]", info.get(key) or ""):
            part = part.strip()
            if part and part not in credits:
                credits.append(part)
    p_title, p_credits = parse_provided(info.get("description"))
    # auto-generated description carries the canonical song title
    title = (info.get("track") or p_title or info.get("title") or "").strip()
    for c in p_credits:
        if c not in credits:
            credits.append(c)
    channel = channel_artist(info.get("channel") or info.get("uploader"))
    key = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    artist = ""
    if channel:
        for c in credits:
            if key(c) == key(channel) or key(channel) in key(c) or key(c) in key(channel):
                artist = c
                break
    if not artist and credits:
        artist = credits[0]
    if not artist and channel:
        artist = channel
    return artist, title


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


REPLACE_TOLERANCE = 2.0  # seconds; within this, old sidecars carry over
SIDECAR_SUFFIXES = (".lrc", ".en.lrc", ".lrc.orig")


def extract_replace(argv):
    """Pull --replace/--old (and art flags) out of argv.

    Returns (spec_or_None, keep_old_art, remaining_argv). The thumbnail is
    regenerated from the new source unless --keep-art is given; --new-art
    explicitly selects that default. Raises ValueError when --replace has
    no OLD argument."""
    spec, keep_old_art, out = None, False, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--replace", "--old"):
            if i + 1 >= len(argv):
                raise ValueError(f"{a} needs an OLD file, [VIDEOID], URL, or filename substring")
            spec = argv[i + 1]
            i += 2
        elif a.startswith("--replace=") or a.startswith("--old="):
            spec = a.split("=", 1)[1]
            if not spec:
                raise ValueError("--replace needs an OLD file, [VIDEOID], URL, or filename substring")
            i += 1
        elif a == "--keep-art":
            keep_old_art = True
            i += 1
        elif a == "--new-art":
            keep_old_art = False
            i += 1
        else:
            out.append(a)
            i += 1
    return spec, keep_old_art, out


def _spec_video_id(spec):
    m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", spec) or \
        re.search(r"youtu\.be/([A-Za-z0-9_-]{11})", spec) or \
        re.search(r"\[([A-Za-z0-9_-]{11})\]", spec)
    if m:
        return m.group(1)
    return spec if re.fullmatch(r"[A-Za-z0-9_-]{11}", spec or "") else None


def find_replace_target(spec, music_dir=None):
    """Resolve OLD (path / [VIDEOID] / URL / unique substring) to one MP3."""
    music_dir = os.path.expanduser(music_dir or "~/Music")
    path = os.path.expanduser(spec)
    if os.path.isfile(path):
        return path
    alt = os.path.join(music_dir, os.path.basename(path))
    if os.path.isfile(alt):
        return alt
    vid = _spec_video_id(spec)
    files = sorted(glob.glob(os.path.join(music_dir, "*.mp3")))
    if vid:
        hits = [f for f in files if f"[{vid}]" in os.path.basename(f)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ValueError(f"ambiguous --replace {spec!r}: " +
                             ", ".join(os.path.basename(h) for h in hits))
    needle = spec.lower()
    hits = [f for f in files if needle in os.path.basename(f).lower()]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise ValueError(f"ambiguous --replace {spec!r} matches: " +
                         ", ".join(os.path.basename(h) for h in hits))
    raise ValueError(f"no MP3 in {music_dir} matches --replace {spec!r}")


def probe_duration(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "json", path], text=True, timeout=60)
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return None


def plan_sidecars(duration_diff, fetch_ok):
    """'preserve' = carry old sidecars; 'fresh' = use fetched .lrc;
    'abort' = no trustworthy lyrics for the new edit."""
    if duration_diff is not None and duration_diff <= REPLACE_TOLERANCE:
        return "preserve"
    return "fresh" if fetch_ok else "abort"


def _has_picture(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-show_entries", "stream=codec_type",
             "-of", "json", path], text=True, timeout=60)
        return any(s.get("codec_type") == "video"
                   for s in json.loads(out).get("streams", []))
    except Exception:
        return False


def preserve_art(old, new, workdir):
    """Copy old embedded cover onto new file (audio stays lossless)."""
    if not _has_picture(old):
        return False
    cover = os.path.join(workdir, "old-cover.jpg")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", old,
                        "-map", "0:v:0", "-frames:v", "1", "-q:v", "3", cover],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(cover):
        return False
    out = new + ".art.mp3"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", new, "-i", cover,
                        "-map", "0:a", "-map", "1:v", "-c:a", "copy",
                        "-c:v", "mjpeg", "-id3v2_version", "3",
                        "-metadata:s:v", "title=Album cover",
                        "-metadata:s:v", "comment=Cover", out],
                       capture_output=True, text=True)
    if r.returncode != 0 or not _has_picture(out):
        return False
    os.replace(out, new)
    return True


TV_EMBEDDED = ["--extractor-args", "youtube:player_client=tv_embedded"]


def should_retry_403(rc, files, resolved):
    """YouTube sometimes refuses the default player client (HTTP 403);
    the tv_embedded client usually still serves the stream."""
    if rc in (0, 101) or files:
        return False
    return any("youtube" in a or "youtu.be" in a for a in resolved)


def _download_once(resolved, template):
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
    return files, proc.returncode


def _download(resolved, template):
    files, rc = _download_once(resolved, template)
    if should_retry_403(rc, files, resolved):
        print("retrying with tv_embedded player client (YouTube 403 workaround)")
        files, rc = _download_once(resolved + TV_EMBEDDED, template)
    return files, rc


def _replace(old_path, resolved, keep_old_art, artist="", title=""):
    """Stage, verify, then swap a replacement download in for old_path."""
    music_dir = os.path.dirname(os.path.abspath(old_path))
    old_base = os.path.splitext(old_path)[0]
    from oehsync.fetch import process as fetch_process

    staging = tempfile.mkdtemp(prefix=".oehsync-replace-", dir=music_dir)
    backup = tempfile.mkdtemp(prefix=".oehsync-backup-", dir=music_dir)
    swapped = False
    try:
        template = os.path.join(staging, "%(title)s [%(id)s].%(ext)s")
        files, rc = _download(resolved, template)
        if rc not in (0, 101) or len(files) != 1:
            print(f"replace aborted: download yielded {len(files)} file(s), yt-dlp rc={rc}")
            return 1
        staged = files[0]
        fetch_ok = fetch_process(staged, False, 0.0, True, True, artist, title)
        staged_files = glob.glob(os.path.join(staging, "*.mp3"))
        if len(staged_files) != 1:
            print("replace aborted: could not identify the downloaded file")
            return 1
        staged = staged_files[0]
        staged_base = os.path.splitext(staged)[0]
        dest = os.path.join(music_dir, os.path.basename(staged))
        if os.path.abspath(dest) != os.path.abspath(old_path) and os.path.exists(dest):
            print(f"replace aborted: destination already exists: {os.path.basename(dest)}")
            return 1
        old_dur, new_dur = probe_duration(old_path), probe_duration(staged)
        diff = (abs(old_dur - new_dur)
                if old_dur is not None and new_dur is not None else None)
        plan = plan_sidecars(diff, fetch_ok)
        if plan == "abort":
            print("replace aborted: no synced lyrics for the new edit "
                  f"(duration differs by {diff}); old file untouched. "
                  "Retry with a closer source or fetch manually.")
            return 1
        carried = []
        if plan == "preserve":
            for suf in SIDECAR_SUFFIXES:
                src = old_base + suf
                if os.path.exists(src):
                    shutil.copy2(src, staged_base + suf)
                    carried.append(suf)
            print(f"keeping old sidecars (duration diff {diff:.2f}s <= "
                  f"{REPLACE_TOLERANCE}s)" + (f": {', '.join(carried)}" if carried else " (none)"))
        elif diff is not None:
            print(f"WARNING duration differs by {diff:.1f}s: using fresh .lrc only; "
                  "old .en.lrc/.lrc.orig not carried (run lyrics-translate/lyrics-align if needed)")
        if keep_old_art and preserve_art(old_path, staged, staging):
            print("preserved embedded cover art from old file")
        elif not _has_picture(staged) and preserve_art(old_path, staged, staging):
            print("new source had no thumbnail; kept old embedded cover art")
        elif not keep_old_art:
            print("thumbnail regenerated from new source")
        # swap: park old (+sidecars), install new, restore on failure
        parked = []
        try:
            for src in [old_path] + [old_base + s for s in SIDECAR_SUFFIXES
                                     if os.path.exists(old_base + s)]:
                dst = os.path.join(backup, os.path.basename(src))
                os.rename(src, dst)
                parked.append((src, dst))
            os.replace(staged, dest)
            dest_base = os.path.splitext(dest)[0]
            for suf in SIDECAR_SUFFIXES:
                s = staged_base + suf
                if os.path.exists(s):
                    os.replace(s, dest_base + suf)
            swapped = True
        except OSError as e:
            print(f"replace FAILED during swap ({e}); restoring old file")
            for src, dst in parked:
                if os.path.exists(dst):
                    os.replace(dst, src)
            return 1
        print(f"replaced -> {os.path.basename(dest)}")
        return 0
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if swapped:
            shutil.rmtree(backup, ignore_errors=True)
        else:
            # failure paths above return before parking (or already
            # restored); remove any parked leftovers' dir only if empty
            try:
                os.rmdir(backup)
            except OSError:
                pass


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    picker = "--no-picker" not in argv and not os.environ.get("OEHSYNC_NO_PICKER")
    argv = [a for a in argv if a != "--no-picker"]
    try:
        replace_spec, keep_old_art, argv = extract_replace(argv)
    except ValueError as e:
        print(f"ytdl: {e}")
        return 2
    old_path = None
    if replace_spec is not None:
        if not argv:
            print("ytdl: --replace needs a new URL/search after OLD")
            return 2
        try:
            old_path = find_replace_target(replace_spec)
        except ValueError as e:
            print(f"ytdl: {e}")
            return 2
        print(f"replace target: {os.path.basename(old_path)}")
    try:
        resolved = resolve_argv(argv, picker=picker)
    except AbortDownload:
        return 130
    if old_path is not None:
        artist, title = ("", "")
        if resolved and is_url(resolved[0]):
            artist, title = resolve_artist_title(yt_info(resolved[0]))
        return _replace(old_path, resolved, keep_old_art, artist, title)
    template = os.path.expanduser("~/Music/%(title)s [%(id)s].%(ext)s")
    files, rc = _download(resolved, template)
    if rc not in (0, 101):  # 101 = partial playlist errors
        print(f"yt-dlp exited with {rc}")
        if not files:
            return rc or 1
    infos = {}
    for a in resolved:
        if is_url(a):
            info = yt_info(a)
            if info.get("id"):
                infos[info["id"]] = resolve_artist_title(info)
    from oehsync.fetch import process as fetch_process
    ok = True
    for f in files:
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]", os.path.basename(f))
        artist, title = infos.get(m.group(1), ("", "")) if m else ("", "")
        ok = fetch_process(f, False, 0.0, True, True, artist, title) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
