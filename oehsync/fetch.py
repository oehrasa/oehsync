#!/usr/bin/env python3
"""Fetch a synced .lrc sidecar for an audio file from LRCLIB.

Usage: fetch-lyrics FILE [FILE...] [--force] [--offset SECONDS] [--rename]
Matching: ID3 tags -> cleaned filename -> YouTube-ID lookup (yt-dlp).
Tag titles are split into per-segment candidates (e.g. trailer titles like
"Show | Song (Artist Remix) | Music Video | Channel"), including an
artist extracted from a trailing "(X Remix)" parenthetical.
Accepts synced lyrics within 5s duration normally; matches with a larger
duration gap (song embedded in a longer video) are accepted as
"trailer" matches and can be shifted with --offset.
--rename renames the audio file to "<matched artist> - <matched title> [<id>].mp3".
"""
import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.parse
import urllib.request

UA = {"User-Agent": "fetch-lyrics/1.0 (local music library tool)"}
JUNK = [
    r"\(official[^)]*\)", r"\[official[^]]*\]", r"\(hd[^)]*\)", r"\[hd[^\]]*\]",
    r"\(lyrics?[^)]*\)", r"\[lyrics?[^\]]*\]", r"\(music video[^)]*\)",
    r"\(audio\)", r"\[amv[^\]]*\]", r"\(sped up[^)]*\)", r"\(slowed[^)]*\)",
    r"\(nightcore[^)]*\)", r"\[nightcore[^\]]*\]",
]
TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")


def ffprobe_tags(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-show_entries",
             "format_tags=title,artist", "-of", "json", path],
            text=True, timeout=30)
        tags = (json.loads(out).get("format", {}) or {}).get("tags", {}) or {}
        return tags.get("title", "").strip(), tags.get("artist", "").strip()
    except Exception:
        return "", ""


def ffprobe_dur(path):
    try:
        return float(subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", path], text=True, timeout=30).strip())
    except Exception:
        return 0.0


def clean_seg(t):
    t = re.sub(r"\[[A-Za-z0-9_-]{11}\]", " ", t)
    for pat in JUNK:
        t = re.sub(pat, " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -–—")


def clean_title(t):
    # first segment before a pipe separator
    t = t.split("｜")[0].split("|")[0]
    return clean_seg(t)


def extract_qualifiers(name, matched_title):
    """Variant qualifiers in parens/brackets of a filename (sped up, slowed,
    remix, ...) normalized to ASCII, excluding any already in matched_title."""
    quals = []
    for qm in re.finditer(r"[\(\[]([^\(\)\[\]]*)[\)\]]", name):
        inner = unicodedata.normalize("NFKD", qm.group(1)).encode(
            "ascii", "ignore").decode().strip()
        if re.search(r"\b(sped up|slowed|nightcore|daycore|remix|live|acoustic|instrumental|reverb|8d|lofi|cover)\b",
                     inner, re.I):
            if inner.lower() not in matched_title.lower() and \
                    inner.lower() not in [q.lower() for q in quals]:
                quals.append(inner)
    return quals


def sanitize_component(s):
    """Make a string safe as one filename component (no path separators)."""
    s = re.sub(r"[/\\\x00-\x1f]", "-", s or "").strip()
    return s.strip(".") or "unknown"


def segment_candidates(title, artist):
    """(artist, title) candidates from a possibly pipe-separated title."""
    out = []

    junk_titles = {"music video", "official audio", "official music video",
                   "lyrics", "lyric video", "mv", "audio", "visualizer",
                   "visualiser", "official lyric video"}

    def add(a, t):
        a, t = (a or "").strip(), clean_seg(t or "")
        if t and norm(t) not in junk_titles and (a, t) not in out:
            out.append((a, t))

    add(artist, clean_title(title))
    for seg in re.split(r"[|｜]", title):
        seg = clean_seg(seg)
        if not seg:
            continue
        m = re.search(r"\(([^()]*)\)\s*$", seg)
        base, paren_artist = seg, ""
        if m:
            inside = m.group(1)
            paren_artist = re.sub(
                r"\b(Remix|Live|Edit|Version|Remaster(?:ed)?)\b.*$", "",
                inside, flags=re.I).strip()
            base = seg[:m.start()].strip()
        if " - " in base:
            a2, t2 = base.split(" - ", 1)
            add(a2, t2)
            # reversed "Title - Artist, credits..." segments (lyric-video titles):
            # try the left side as the title with no artist / first right-side artist
            add("", a2)
            add(re.split(r"[,&]", t2)[0].strip(), a2)
        if paren_artist:
            add(paren_artist, base)
        add("", base)
        add(artist, base)
    return out


def from_filename(path):
    name = clean_title(os.path.splitext(os.path.basename(path))[0])
    if " - " in name:
        artist, title = name.split(" - ", 1)
        return artist.strip(), title.strip()
    return "", name


def from_youtube_id(vid):
    try:
        out = subprocess.check_output(
            ["yt-dlp", "--no-playlist", "--no-update", "--print",
             "%(title)s\t%(artist)s\t%(duration)s",
             f"https://www.youtube.com/watch?v={vid}"],
            text=True, stderr=subprocess.DEVNULL, timeout=60).strip()
        parts = out.split("\t")
        title = parts[0] if parts else ""
        artist = parts[1].strip() if len(parts) > 1 and parts[1] not in ("NA", "") else ""
        return artist, title
    except Exception:
        return "", ""


def lrclib(path, params):
    url = "https://lrclib.net/api/" + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.load(r)
    except Exception:
        return None


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _match_text(req, cand):
    """Loose equality/containment for artist/title matching. Falls back to
    raw string compare when normalization strips everything (e.g. pure
    CJK text norm()s to '')."""
    r = (req or "").strip().lower()
    c = (cand or "").strip().lower()
    if not r:
        return True
    if not c:
        return False
    nr, nc = norm(r), norm(c)
    if nr and nc:
        return nr == nc or nr in nc or nc in nr
    return r == c or r in c or c in r


def find_synced(candidates, dur, allow_trailer=True):
    """Return dict(lyrics, artist, title, cand_dur, how) or None.
    With allow_trailer=False, matches whose duration differs by >5s are
    rejected (weak/trailer matches are tried only in a second pass)."""
    for artist, title in candidates:
        if not title:
            continue
        if dur:
            d = lrclib("get", {"artist_name": artist, "track_name": title,
                               "duration": int(round(dur))})
            if isinstance(d, dict) and d.get("syncedLyrics"):
                # LRCLIB /get is fuzzy and may return a different song with a
                # similar title — only accept if artist/title actually match
                title_ok = _match_text(title, d.get("trackName"))
                artist_ok = (not artist) or _match_text(artist, d.get("artistName"))
                dur_ok = bool(artist) or abs((d.get("duration") or 99999) - dur) <= 5
                if not allow_trailer and abs((d.get("duration") or 99999) - dur) > 5:
                    dur_ok = False
                if title_ok and artist_ok and dur_ok:
                    return {"lyrics": d["syncedLyrics"], "artist": d.get("artistName", artist),
                            "title": d.get("trackName", title), "cand_dur": d.get("duration"),
                            "how": f"exact id={d['id']}"}
        params = {"track_name": title}
        if artist:
            params["artist_name"] = artist
        res = lrclib("search", params)
        if isinstance(res, list):
            cands = [c for c in res if c.get("syncedLyrics")]
            cands.sort(key=lambda c: abs((c.get("duration") or 99999) - dur))
            for c in cands:
                cdur = c.get("duration") or 0
                diff = abs(cdur - dur) if dur else 999
                exact = (_match_text(title, c.get("trackName")) and
                         ((not artist) or _match_text(artist, c.get("artistName"))))
                if diff <= 5 and exact:
                    return {"lyrics": c["syncedLyrics"], "artist": c.get("artistName", artist),
                            "title": c.get("trackName", title), "cand_dur": cdur,
                            "how": f"search id={c['id']} dur={cdur}"}
                if exact and allow_trailer and bool(artist) and diff <= 45:
                    return {"lyrics": c["syncedLyrics"], "artist": c.get("artistName", artist),
                            "title": c.get("trackName", title), "cand_dur": cdur,
                            "how": f"trailer id={c['id']} dur={cdur} diff={diff:.0f}s"}
    return None


def shift_lyrics(text, offset):
    if not offset:
        return text
    out = []
    for line in text.splitlines():
        m = TS.match(line.strip())
        if m:
            t = int(m.group(1)) * 60 + float(m.group(2)) + offset
            mm = int(t // 60)
            out.append(f"[{mm:02d}:{t-mm*60:05.2f}]{m.group(3)}")
        elif line.strip():
            out.append(line)
    return "\n".join(out)


def _streamhash(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a",
                        "-c", "copy", "-f", "streamhash", "-hash", "md5", "-"],
                       capture_output=True, text=True)
    m = re.search(r"MD5=([0-9a-f]+)", r.stdout)
    return m.group(1) if m else None


def retag_file(path, title, artist, album=""):
    """Losslessly rewrite title/artist tags (dropping junk global metadata
    like uploader descriptions). Audio stream must be bit-identical."""
    if not album:
        # keep the existing album tag; retagging should not erase it
        try:
            album = subprocess.check_output(
                ["ffprobe", "-v", "quiet", "-show_entries", "format_tags=album",
                 "-of", "default=nw=1:nk=1", path], text=True, timeout=30).strip()
        except Exception:
            album = ""
    try:
        probe = subprocess.check_output(
            ["ffprobe", "-v", "quiet", "-show_entries", "stream=codec_type",
             "-of", "csv=p=0", path], text=True, timeout=30)
        has_video = "video" in probe
    except Exception:
        has_video = False
    tmp = path + ".retag.mp3"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", path, "-map", "0:a"]
    if has_video:
        cmd += ["-map", "0:v"]
    cmd += ["-c", "copy", "-id3v2_version", "3", "-write_id3v1", "1",
            "-map_metadata", "-1",
            "-metadata", f"title={title}", "-metadata", f"artist={artist}"]
    if album:
        cmd += ["-metadata", f"album={album}"]
    cmd += [tmp]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or _streamhash(tmp) != _streamhash(path):
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False
    os.replace(tmp, path)
    return True


def process(path, force, offset, rename, retag=False, manual_artist="", manual_title="",
            album=""):
    base = os.path.splitext(path)[0]
    lrc = base + ".lrc"
    if os.path.exists(lrc) and not force:
        print(f"skip (exists): {os.path.basename(lrc)}")
        return True
    dur = ffprobe_dur(path)
    title, artist = ffprobe_tags(path)
    sources = []
    if manual_title:
        sources.append(("manual", [(manual_artist, manual_title)]))
    if title:
        sources.append(("tags", segment_candidates(title, artist)))
    fa, ft = from_filename(path)
    if ft:
        sources.append(("filename", [(fa, ft)]))
    def try_sources(src_list, allow_trailer):
        for src_name, cands in src_list:
            hit = find_synced(cands, dur, allow_trailer=allow_trailer)
            if hit:
                return hit, src_name
        return None, ""

    # pass 1: strong matches only (duration within 5s), incl. YouTube-ID source
    hit, source = try_sources(sources, allow_trailer=False)
    yt_cands = None
    if not hit:
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]", os.path.basename(path))
        if m:
            a2, t2 = from_youtube_id(m.group(1))
            if t2:
                yt_cands = segment_candidates(t2, a2)
                hit, source = try_sources([("youtube-id", yt_cands)],
                                          allow_trailer=False)
    # pass 2: trailer-tolerant matches, YouTube-ID candidates first
    if not hit:
        ordered = ([("youtube-id", yt_cands)] if yt_cands else []) + sources
        hit, source = try_sources(ordered, allow_trailer=True)
    if not hit:
        print(f"FAIL no synced lyrics: {os.path.basename(path)} "
              f"(tried {artist} - {title or ft})")
        return False
    # normalize matched title (strip pipe suffixes like
    # "| Cyberpunk: Edgerunners 2 (Original Series Soundtrack)" from
    # soundtrack/VEVO-sourced LRCLIB entries)
    hit["title"] = clean_title(hit["title"]) or hit["title"]
    lyrics = shift_lyrics(hit["lyrics"], offset)
    target_base = base
    if (retag or album) and (album or norm(title) != norm(hit["title"])
                             or norm(artist) != norm(hit["artist"])):
        if retag_file(path, hit["title"], hit["artist"], album):
            print(f"retagged -> {hit['artist']} - {hit['title']}")
        else:
            print(f"WARNING retag failed, keeping original tags: {os.path.basename(path)}")
    if rename:
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]", os.path.basename(path))
        vid = m.group(1) if m else None
        # preserve variant qualifiers (sped up, slowed, remix, ...) from the
        # original filename that aren't already in the matched title
        quals = extract_qualifiers(os.path.basename(path), hit["title"])
        suffix = "".join(f" ({q})" for q in quals)
        artist_name = hit["artist"]
        _parts = [p.strip() for p in artist_name.split(",") if p.strip()]
        if len(_parts) > 3:  # long songwriter-credit strings -> first artist only
            artist_name = _parts[0]
        safe_title = sanitize_component(f"{hit['title']}{suffix}")
        new_name = f"{sanitize_component(artist_name)} - {safe_title}" + \
            (f" [{vid}]" if vid else "") + ".mp3"
        new_base = os.path.join(os.path.dirname(path), new_name)
        if os.path.abspath(new_base) != os.path.abspath(path) and not os.path.exists(new_base):
            os.rename(path, new_base)
            path, target_base = new_base, os.path.splitext(new_base)[0]
            print(f"renamed -> {new_name}")
    with open(target_base + ".lrc", "w", encoding="utf-8") as f:
        f.write(lyrics.rstrip() + "\n")
    print(f"OK [{source}] {hit['artist']} - {hit['title']}: {hit['how']}")
    return True


def main():
    ap = argparse.ArgumentParser(description="Fetch synced .lrc sidecar from LRCLIB")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--force", action="store_true", help="refetch even if .lrc exists")
    ap.add_argument("--offset", type=float, default=0.0,
                    help="shift all lyric timestamps by this many seconds")
    ap.add_argument("--rename", action="store_true",
                    help="rename file to '<artist> - <title> [<id>].mp3' from the match")
    ap.add_argument("--retag", action="store_true",
                    help="rewrite title/artist ID3 tags from the match (lossless)")
    ap.add_argument("--artist", default="", help="override artist for matching")
    ap.add_argument("--title", default="", help="override title for matching")
    ap.add_argument("--album", default="", help="also set album tag when retagging")
    args = ap.parse_args()
    ok = all([process(f, args.force, args.offset, args.rename, args.retag,
                      args.artist, args.title, args.album) for f in args.files])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
