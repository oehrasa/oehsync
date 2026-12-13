#!/usr/bin/env python3
"""Embed cover art (MusicBrainz-first, YouTube-thumb fallback) + title/artist
tags into ~/Music MP3s. Lossless audio copy; verifies audio streamhash."""
import glob
import hashlib
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "music-cover-regen/1.0 (local library tool; mailto:local@localhost)"}
TMP = "/tmp/opencode/embedtmp"
os.makedirs(TMP, exist_ok=True)

# vid -> (tag_artist, tag_title, mb_artist_or_None, mb_title)
META = {
 "Uoox9fpmDP0": ("Bôa", "Duvet", None, None),
 "KvMY1uzSC1E": ("Rosa Walton", "I Really Want to Stay At Your House", "Rosa Walton", "I Really Want to Stay at Your House"),
 "S8HrvII7gU0": ("Grimes", "Oblivion", None, None),
 "Pw5G-qQyi9w": ("Molchat Doma", "Toska", "Molchat Doma", "Toska"),
 "hzYppoAb_CQ": ("Crayon Case", "Gravits", "Crayon Case", "Gravits"),
 "IMfVJ54bYTU": ("Crayon Case", "because,", "Crayon Case", "because,"),
 "OvUafrp4wk0": ("Nena", "99 Luftballons", "Nena", "99 Luftballons"),
 "RpiI2jlfC90": ("Indonesia 6", "Fatamorgana", "Indonesia 6", "Fatamorgana"),
 "hoKluzn07eQ": ("Arianne", "Komm, susser Tod", "Arianne", "Komm, susser Tod"),
 "-kcOpyM9cBg": ("Ludwig van Beethoven", "Ode to Joy", None, None),
 "EzOXENWtpUE": ("Andronicus", "Make U Whole", "Andronicus", "Make U Whole"),
 "qjv-4YcIFpI": ("Paulie Leparik", "Middy Tiddy", None, None),
 "v_e-qn4jJcc": ("Digigurl", "Missed Kiss", "Digigurl", "Missed Kiss"),
 "lqHSxxZ0wJQ": ("Crayon Case", "Neu Automobile", "Crayon Case", "Neu Automobile"),
 "at911brCVLQ": ("Nightcore", "Another Night", "Nightcore", "Another Night"),
 "gA-fUyj4GHQ": ("Hikaru Utada", "Beautiful World", "Hikaru Utada", "Beautiful World"),
 "W4dYA5Kvn4E": ("Daft Punk", "Aerodynamic", "Daft Punk", "Aerodynamic"),
 "PyF5hqE5raU": ("Yumi Matsutoya", "Voyager - Hizuke no Nai Bohyo", None, None),
 "rmxf50fFst0": ("Yuki no Shingun", "The Snow March", None, None),
 "Ar4JdfPSpM4": ("Yoko Takahashi", "残酷な天使のテーゼ", "高橋洋子", "残酷な天使のテーゼ"),
 "0G3xwKGlfoc": ("LONOWN", "addiction", "LONOWN", "addiction"),
 "RMQFALe3CIA": ("Doja Cat", "4 Morant (Better Luck Next Time)", "Doja Cat", "4 Morant (Better Luck Next Time)"),
 "7Cf9BuOegJQ": ("Виктор Цой", "Пачка сигарет", None, None),
 "fzxQMOzMu18": ("урал гайсин", "священная война", "урал гайсин", "священная война"),
 "iaa4aN3jSLA": ("Cheb Nacer", "Bombom", "Cheb Nacer", "Bombom"),
 "RqSLyvMsfjc": ("Code Red", "18", "Code Red", "18"),
 "wpNCSAkJ_YM": ("Petite Meller, Marlon Hoffstadt", "High Forever", None, None),
}


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def mb_cover(artist, title):
    """Return cover bytes or None. Retries 503s."""
    q = f'artist:"{artist}" AND recording:"{title}"'
    url = "https://musicbrainz.org/ws/2/recording/?" + urllib.parse.urlencode(
        {"query": q, "fmt": "json", "limit": 3})
    data = None
    for attempt in range(3):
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
    rel_id = rels[0]["id"]
    time.sleep(1.2)
    try:
        return fetch(f"https://coverartarchive.org/release/{rel_id}/front-500")
    except Exception:
        return None


def yt_thumb(vid):
    for q in ("maxresdefault", "hqdefault"):
        try:
            data = fetch(f"https://img.youtube.com/vi/{vid}/{q}.jpg")
        except Exception:
            continue
        # validate dimensions via ffprobe on the bytes
        p = f"{TMP}/probe.jpg"
        open(p, "wb").write(data)
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", p], capture_output=True, text=True)
        dims = out.stdout.strip().split(",")
        if len(dims) == 2 and dims[0].isdigit() and int(dims[0]) > 120:
            return data
    return None


def streamhash(path):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-map", "0:a", "-c", "copy",
         "-f", "streamhash", "-hash", "md5", "-"],
        capture_output=True, text=True)
    m = re.search(r"MD5=([0-9a-f]+)", r.stdout)
    return m.group(1) if m else None


def has_pic(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries", "stream=codec_type,width,height",
         "-of", "json", path], text=True)
    pics = [s for s in json.loads(out).get("streams", []) if s.get("codec_type") == "video"]
    return f"{pics[0]['width']}x{pics[0]['height']}" if pics else None


def main():
    files = {}
    for f in glob.glob("/home/oehrasa/Music/*.mp3"):
        m = re.search(r"\[([A-Za-z0-9_-]{11})\]\.mp3$", f)
        if m:
            files[m.group(1)] = f
    for vid, (tartist, ttitle, mbartist, mbtitle) in META.items():
        path = files.get(vid)
        if not path:
            print(f"{vid} SKIP file not found", flush=True)
            continue
        orig_hash = streamhash(path)
        out_path = f"{TMP}/out.mp3"
        cover_path = f"{TMP}/cover.jpg"
        source = None
        new_pic = None
        if vid == "wpNCSAkJ_YM":
            # retag only, keep existing embedded art
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", path,
                   "-map", "0:a", "-map", "0:v", "-c", "copy",
                   "-id3v2_version", "3", "-write_id3v1", "1",
                   "-metadata", f"title={ttitle}", "-metadata", f"artist={tartist}",
                   out_path]
            source = "keep-existing-art"
        else:
            cover = None
            if mbartist:
                cover = mb_cover(mbartist, mbtitle)
                if cover:
                    source = "musicbrainz"
            if not cover:
                cover = yt_thumb(vid)
                if cover:
                    source = "youtube-thumb"
            if not cover:
                print(f"{vid} FAIL no cover available", flush=True)
                continue
            open(cover_path, "wb").write(cover)
            # normalize: max width 800, jpeg
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", cover_path,
                            "-vf", "scale='min(800,iw)':-2", "-q:v", "3",
                            f"{TMP}/cover800.jpg"], check=True)
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", path, "-i", f"{TMP}/cover800.jpg",
                   "-map", "0:a", "-map", "1:v", "-c:a", "copy", "-c:v", "mjpeg",
                   "-id3v2_version", "3", "-write_id3v1", "1",
                   "-metadata", f"title={ttitle}", "-metadata", f"artist={tartist}",
                   "-metadata:s:v", "title=Album cover",
                   "-metadata:s:v", "comment=Cover", out_path]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"{vid} FAIL ffmpeg: {r.stderr[-200:]}", flush=True)
            continue
        new_hash = streamhash(out_path)
        new_pic = has_pic(out_path)
        if new_hash != orig_hash or not new_pic:
            print(f"{vid} FAIL verify hash={orig_hash} vs {new_hash} pic={new_pic}", flush=True)
            continue
        os.replace(out_path, path)
        print(f"{vid} OK [{source}] art={new_pic} tags='{tartist} - {ttitle}'", flush=True)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
