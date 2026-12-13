#!/usr/bin/env python3
"""Embed cover art + title/artist tags into MP3 files (lossless audio copy).

Art source priority: MusicBrainz Cover Art Archive (by artist/title,
score >= 95) -> YouTube thumbnail by [VIDEOID] in the filename.
Files that already have art and title/artist tags are skipped unless
--force-art. Originals are backed up before replacement; the audio
stream must be bit-identical (streamhash) or the file is left untouched.

Usage: embed_covers.py [--force-art] [--backup-dir DIR] [FILE...]
Default files: ~/Music/*.mp3
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import oehsync.fetch as fx  # noqa: E402

UA = {"User-Agent": "oehsync-cover-embed/1.0 (local library tool)"}
TMP = os.path.join(tempfile.gettempdir(), "oehsync-embedtmp")


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def probe(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries",
         "stream=codec_type,width,height:format_tags=title,artist",
         "-of", "json", path], text=True)
    d = json.loads(out)
    pic = None
    for s in d.get("streams", []):
        if s.get("codec_type") == "video":
            pic = f"{s.get('width')}x{s.get('height')}"
    tags = (d.get("format", {}) or {}).get("tags", {}) or {}
    return pic, tags.get("title", "").strip(), tags.get("artist", "").strip()


def streamhash(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a",
                        "-c", "copy", "-f", "streamhash", "-hash", "md5", "-"],
                       capture_output=True, text=True)
    m = re.search(r"MD5=([0-9a-f]+)", r.stdout)
    return m.group(1) if m else None


def mb_cover(artist, title):
    q = f'artist:"{artist}" AND recording:"{title}"'
    url = "https://musicbrainz.org/ws/2/recording/?" + urllib.parse.urlencode(
        {"query": q, "fmt": "json", "limit": 3})
    data = None
    for _ in range(3):
        try:
            data = json.loads(fetch(url))
            break
        except Exception:
            time.sleep(5)
    if not data:
        return None
    recs = data.get("recordings") or []
    if not recs or recs[0].get("score", 0) < 95:
        return None
    rels = recs[0].get("releases") or []
    if not rels:
        return None
    time.sleep(1.2)
    try:
        return fetch(f"https://coverartarchive.org/release/{rels[0]['id']}/front-500")
    except Exception:
        return None


def yt_thumb(vid):
    for q in ("maxresdefault", "hqdefault"):
        try:
            data = fetch(f"https://img.youtube.com/vi/{vid}/{q}.jpg")
        except Exception:
            continue
        p = os.path.join(TMP, "probe.jpg")
        open(p, "wb").write(data)
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", p], capture_output=True, text=True)
        dims = out.stdout.strip().split(",")
        if len(dims) == 2 and dims[0].isdigit() and int(dims[0]) > 120:
            return data
    return None


def derive_metadata(path):
    title, artist = fx.ffprobe_tags(path)
    if title and artist:
        return artist, title
    fa, ft = fx.from_filename(path)
    if ft and not title:
        title = ft
    if not artist:
        artist = fa
    if not title or not artist:
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]", os.path.basename(path))
        if m:
            a2, t2 = fx.from_youtube_id(m.group(1))
            t2 = fx.clean_title(t2)
            if t2 and not title:
                title = t2
            if a2 and a2 != "NA" and not artist:
                artist = a2
            if not artist and " - " in t2:
                artist = t2.split(" - ", 1)[0].strip()
    return artist, title


def process(path, force_art, backup_dir):
    pic, tag_title, tag_artist = probe(path)
    artist, title = derive_metadata(path)
    if pic and tag_title and tag_artist and not force_art:
        print(f"skip (art+tags present): {os.path.basename(path)}")
        return True
    m = re.search(r"\[([A-Za-z0-9_-]{11})\]", os.path.basename(path))
    vid = m.group(1) if m else None
    cover, source = None, None
    if artist and title:
        cover = mb_cover(artist, title)
        if cover:
            source = "musicbrainz"
    if not cover and vid:
        cover = yt_thumb(vid)
        if cover:
            source = "youtube-thumb"
    if cover:
        os.makedirs(TMP, exist_ok=True)
        raw = os.path.join(TMP, "cover.jpg")
        open(raw, "wb").write(cover)
        scaled = os.path.join(TMP, "cover800.jpg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw,
                        "-vf", "scale='min(800,iw)':-2", "-q:v", "3", scaled],
                       check=True)
        cover_path = scaled
    elif pic:
        cover_path, source = None, "keep-existing-art"
    else:
        print(f"FAIL no cover available: {os.path.basename(path)}")
        return False

    orig_hash = streamhash(path)
    out_path = os.path.join(TMP, "out.mp3")
    if cover_path:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", path, "-i", cover_path,
               "-map", "0:a", "-map", "1:v", "-c:a", "copy", "-c:v", "mjpeg",
               "-id3v2_version", "3", "-write_id3v1", "1", "-map_metadata", "-1",
               "-metadata", f"title={title}", "-metadata", f"artist={artist}",
               "-metadata:s:v", "title=Album cover",
               "-metadata:s:v", "comment=Cover", out_path]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", path,
               "-map", "0:a", "-map", "0:v", "-c", "copy",
               "-id3v2_version", "3", "-write_id3v1", "1", "-map_metadata", "-1",
               "-metadata", f"title={title}", "-metadata", f"artist={artist}",
               out_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"FAIL ffmpeg {os.path.basename(path)}: {r.stderr[-200:]}")
        return False
    new_pic, _t, _a = probe(out_path)
    if streamhash(out_path) != orig_hash or not new_pic:
        print(f"FAIL verify: {os.path.basename(path)}")
        return False
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)
        subprocess.run(["cp", "-a", path, os.path.join(backup_dir, os.path.basename(path))],
                       check=True)
    os.replace(out_path, path)
    print(f"OK [{source}] art={new_pic} tags='{artist} - {title}': {os.path.basename(path)}")
    return True


def main():
    ap = argparse.ArgumentParser(description="Embed cover art + tags into MP3s")
    ap.add_argument("files", nargs="*")
    ap.add_argument("--force-art", action="store_true",
                    help="redo art even if embedded art already exists")
    ap.add_argument("--backup-dir", default="",
                    help="copy originals here before replacing (default: ~/.local/share/music-backup/<ts>)")
    args = ap.parse_args()
    files = args.files or sorted(glob.glob(os.path.expanduser("~/Music/*.mp3")))
    if not files:
        print("no files to process")
        return 1
    import datetime
    backup_dir = args.backup_dir or os.path.expanduser(
        f"~/.local/share/music-backup/{datetime.datetime.now():%Y%m%d-%H%M%S}")
    ok = True
    for f in files:
        ok = process(f, args.force_art, backup_dir) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
