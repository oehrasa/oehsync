#!/usr/bin/env python3
"""Merge English translations into sidecar .lrc files (Option A).

For each foreign-language track: read <base>.lrc.orig (pristine backup),
machine-translate each line offline with Argos Translate, and write:
  <base>.en.lrc   translation-only sidecar (same timestamps) [future Option C]
  <base>.lrc      merged: [ts] Original (English translation)
MP3 bytes are never modified. Translations are cached in
~/.cache/oehsync/translations.json so re-runs are free.

Usage: translate_merge.py [--only VIDEOID] [--dry-run] [FILE...]
With no files, processes the built-in track list below (by YouTube ID).
"""
import argparse
import glob
import json
import os
import re
import shutil
import sys

TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")
CACHE_PATH = os.path.expanduser("~/.cache/oehsync/translations.json")

# video-id -> Argos source language (uk for Ukrainian-spelled ASR Russian)
TRACKS = {
    "Ar4JdfPSpM4": "ja",   # Cruel Angel's Thesis
    "7Cf9BuOegJQ": "ru",   # Tsoi - Pack of Cigarettes
    "fzxQMOzMu18": "ru",   # Holy War (Ural Gaysin)
    "RqSLyvMsfjc": "uk",   # Code Red (ASR Russian)
    "Pw5G-qQyi9w": "ru",   # Molchat Doma - Toska
    "RpiI2jlfC90": "id",   # Fatamorgana
    "IMfVJ54bYTU": "id",   # Crayon Case - because,
    "hzYppoAb_CQ": "id",   # Crayon Case - Gravits
    "lqHSxxZ0wJQ": "id",   # Crayon Case - Neu Automobile
    "iaa4aN3jSLA": "ar",   # Bombom (Arabic verses)
    "OvUafrp4wk0": "de",   # 99 Luftballons
    "PyF5hqE5raU": "ja",   # Hizuke no Nai Bohyo
    "rmxf50fFst0": "ja",   # Yuki no Shingun (Wikisource text, timed via align)
    "N2tSDKngeoY": "ja",   # Beautiful World (2024 Mix, official channel; replaces AMV gA-fUyj4GHQ)
}

MANUAL = {
    "作词 : Abdennasser El Hasni": "Lyrics: Abdennasser El Hasni",
    "作曲 : Abdennasser El Hasni": "Music: Abdennasser El Hasni",
}


def gate(text, src):
    t = text.strip()
    if not t:
        return False
    if t in MANUAL:
        return True
    if src in ("ru", "uk"):
        return bool(re.search(r"[\u0400-\u04FF]", t))
    if src == "ja":
        return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", t))
    if src == "ar":
        return bool(re.search(r"[\u0600-\u06FF]", t))
    return True  # id/de: Latin script, translate all non-empty


def parse_lrc(path):
    entries = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = TS.match(line.strip())
            if m:
                entries.append((f"[{m.group(1)}:{m.group(2)}]", m.group(3).strip()))
    return entries


PROBES = {"ru": "Привет", "uk": "Привіт", "ja": "こんにちは",
          "id": "Halo dunia", "ar": "مرحبا بالعالم", "de": "Hallo Welt"}


def load_translator(src):
    import argostranslate.package
    import argostranslate.translate as tr

    installed = {l.code for l in tr.get_installed_languages()}
    if src not in installed:
        argostranslate.package.update_package_index()
        for pkg in argostranslate.package.get_available_packages():
            if pkg.from_code == src and pkg.to_code == "en":
                print(f"downloading Argos model {src}->en …", flush=True)
                pkg.install()
                break
    # verify the pair actually translates (a partial/failed install can
    # otherwise leave get_translation() returning None)
    probe = PROBES.get(src, "hello")
    try:
        out = tr.translate(probe, src, "en")
        if not out or out == probe:
            raise RuntimeError("empty/identity translation")
    except Exception as e:
        raise RuntimeError(f"Argos {src}->en not usable after install: {e}") from e
    return tr.translate


def find_mp3(vid):
    needle = f"[{vid}]"
    for f in glob.glob(os.path.expanduser("~/Music/*.mp3")):
        if needle in f:
            return f
    return None


def main():
    ap = argparse.ArgumentParser(description="Merge English translations into .lrc sidecars")
    ap.add_argument("files", nargs="*", help="specific MP3s (default: built-in track list)")
    ap.add_argument("--only", default="", help="only this YouTube video ID")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--human-map", default=os.path.expanduser(
        "~/.cache/oehsync/human-translations.json"),
        help="JSON {video_id: [english lines aligned to non-empty entries]}; "
             "human translations take precedence over MT")
    args = ap.parse_args()

    human_map = {}
    if os.path.exists(args.human_map):
        human_map = json.load(open(args.human_map, encoding="utf-8"))

    cache = {}
    if os.path.exists(CACHE_PATH):
        cache = json.load(open(CACHE_PATH, encoding="utf-8"))
    loaded_srcs = set()
    atr = None

    def do_translate(text, src):
        nonlocal atr
        if atr is None:
            import argostranslate.translate as _atr
            atr = _atr
        if src not in loaded_srcs:
            load_translator(src)  # installs + verifies this pair (once per lang)
            loaded_srcs.add(src)
        key = f"{src}|{text}"
        if not cache.get(key):  # miss or previously-failed empty entry
            try:
                result = atr.translate(text, src, "en").strip()
                if result:
                    cache[key] = result
            except Exception as e:
                print(f"  MT-ERR {src} {text[:40]!r}: {e}", file=sys.stderr)
        return cache.get(key, "")

    targets = []
    if args.files:
        for f in args.files:
            m = re.search(r"\[([A-Za-z0-9_-]{11})\]", f)
            vid = m.group(1) if m else ""
            targets.append((vid, f, TRACKS.get(vid, "ru")))
    else:
        for vid, src in TRACKS.items():
            if args.only and vid != args.only:
                continue
            mp3 = find_mp3(vid)
            if mp3:
                targets.append((vid, mp3, src))
            else:
                print(f"{vid} SKIP mp3 not found")

    for vid, mp3, src in targets:
        base = os.path.splitext(mp3)[0]
        orig = base + ".lrc.orig"
        if not os.path.exists(orig):
            orig = base + ".lrc"
            if os.path.exists(orig) and not args.dry_run:
                shutil.copy2(orig, base + ".lrc.orig")
                print(f"{vid} created .lrc.orig backup before merge")
                orig = base + ".lrc.orig"
        if not os.path.exists(orig):
            print(f"{vid} SKIP no .lrc.orig/.lrc for {os.path.basename(mp3)}")
            continue
        entries = parse_lrc(orig)
        # human translation override (validated line alignment)
        human_lines = human_map.get(vid)
        nonempty = sum(1 for _ts, t in entries if t.strip())
        if human_lines is not None and len(human_lines) != nonempty:
            print(f"{vid} WARNING human-map count {len(human_lines)} != "
                  f"non-empty entries {nonempty}; ignoring human map")
            human_lines = None
        en_lines, merged, n_tr = [], [], 0
        hi = 0
        for ts, text in entries:
            en = ""
            if human_lines is not None and text.strip():
                en = human_lines[hi]
                hi += 1
            elif gate(text, src):
                if text in MANUAL:
                    en = MANUAL[text]
                elif not args.dry_run:
                    en = do_translate(text, src)
            if en and en.lower() != text.lower():
                n_tr += 1
                en_lines.append(f"{ts} {en}")
                merged.append(f"{ts} {text} ({en})")
                continue
            merged.append(f"{ts} {text}" if text else ts)
        print(f"{vid} src={src}: entries={len(entries)} translated={n_tr}", flush=True)
        if not args.dry_run:
            open(base + ".en.lrc", "w", encoding="utf-8").write("\n".join(en_lines) + "\n")
            open(base + ".lrc", "w", encoding="utf-8").write("\n".join(merged) + "\n")

    if not args.dry_run:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        json.dump(cache, open(CACHE_PATH, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(f"cache saved: {len(cache)} entries -> {CACHE_PATH}")


if __name__ == "__main__":
    main()
