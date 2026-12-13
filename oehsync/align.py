#!/usr/bin/env python3
"""Retime an .lrc to a different audio edit using Whisper anchor windows.

The reference lyrics are known; Whisper is prompted with the expected
lines near a guessed position and the acoustic onset of distinctive
words is measured. Three modes:

  shift     FILE --lrc REF.lrc [--out OUT]
            Measure offsets at first/mid/last anchors; if consistent
            (spread <= 3s), apply the median constant shift.
  piecewise FILE --lrc REF.lrc --anchors REF:FILE[,REF:FILE...] [--out OUT]
            Interpolate timestamps piecewise-linearly through anchors
            (anchors can come from `verify` on another edit). FILE is
            accepted for symmetry/logging; positions come from --anchors.
  verify    FILE --lrc CAND.lrc
            Report per-anchor offsets of a candidate .lrc (no write).

Requires: faster-whisper (pip install -e '.[align]'), ffmpeg.
Prompted ASR on singing is approximate (±1–2s); verify by ear.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
import wave

TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")


def parse_lrc(path):
    entries = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = TS.match(line.strip())
            if m:
                entries.append((int(m.group(1)) * 60 + float(m.group(2)),
                                m.group(3).strip()))
    entries.sort(key=lambda e: e[0])
    return entries


def fmt_ts(t):
    mm = int(t // 60)
    return f"[{mm:02d}:{t - mm * 60:05.2f}]"


def write_lrc(path, entries):
    with open(path, "w", encoding="utf-8") as f:
        for t, txt in entries:
            f.write(f"{fmt_ts(t)} {txt}\n" if txt else f"{fmt_ts(t)}\n")


def ffprobe_dur(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], text=True).strip())


def load_wav(path):
    import numpy as np

    w = wave.open(path)
    n = w.getnframes()
    data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close()
    return data


def extract_window(audio_path, start, dur, tmpdir):
    out = os.path.join(tmpdir, f"w{int(start)}.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(start),
                    "-t", str(dur), "-i", audio_path, "-vn", "-ar", "16000",
                    "-ac", "1", out], check=True)
    return load_wav(out)


def norm_tokens(text):
    return re.findall(r"[a-z0-9]+|[\u3040-\u30ff\u4e00-\u9fff\u0400-\u04ff]+",
                      text.lower())


def find_onset(words, anchor_text, win_start):
    """First onset (absolute s) of the anchor line's first two tokens."""
    atoks = norm_tokens(anchor_text)
    if not atoks:
        return None
    stream = [(win_start + w.start, norm_tokens(w.word)) for w in words]
    flat = []
    for t, toks in stream:
        for tok in toks:
            flat.append((t, tok))
    for i in range(len(flat)):
        if flat[i][1] == atoks[0] or flat[i][1].startswith(atoks[0][:4]):
            if len(atoks) == 1:
                return flat[i][0]
            for j in range(i + 1, min(i + 3, len(flat))):
                if flat[j][1] == atoks[1] or flat[j][1].startswith(atoks[1][:4]):
                    return flat[i][0]
    return None


def choose_anchors(entries):
    """Indices of textually-unique lines spread across the song.

    Repeated lines (choruses/outros) make bad anchors — ASR matches them
    anywhere. Falls back to quartile indices if nothing is unique."""
    from collections import Counter

    keys = [" ".join(norm_tokens(t)) for _ts, t in entries]
    counts = Counter(k for k in keys if k)
    uniq = [i for i, k in enumerate(keys) if k and counts[k] == 1]
    if not uniq:
        return sorted({0, len(entries) // 2, len(entries) - 1})
    picks = []
    for q in (0.0, 0.33, 0.66, 1.0):
        target = q * (len(entries) - 1)
        best = min(uniq, key=lambda i: abs(i - target))
        if best not in picks:
            picks.append(best)
    return sorted(picks)


class Aligner:
    def __init__(self, model_name="base"):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model_name, device="cpu", compute_type="int8")
        self.lang = None
        self.tmpdir = tempfile.mkdtemp(prefix="oehsync-align-")

    def measure(self, audio, entries, idxs, file_dur, ref_last):
        """Return list of (ref_t, measured_t, text) anchors.

        Windows are placed sequentially: each guess chains from the
        previous found onset plus the reference delta, so unknown
        scale/offset/drift doesn't compound. Onsets clamped at a
        window edge are rejected as unreliable."""
        out = []
        prev_ref, prev_onset = None, None
        for n, idx in enumerate(idxs):
            ref_t, text = entries[idx]
            guess = ref_t
            if prev_onset is None:
                start = max(0.0, ref_t - 15)
                dur = 50.0
            else:
                guess = prev_onset + (ref_t - prev_ref)
                start = max(0.0, guess - 12)
                dur = 34.0
            prompt_lines = [entries[j][1] for j in range(max(0, idx - 2),
                                                          min(len(entries), idx + 3))
                            if entries[j][1]]
            prompt = " ".join(prompt_lines)
            wav = extract_window(audio, start, dur, self.tmpdir)
            kw = dict(beam_size=3, vad_filter=False, word_timestamps=True,
                      initial_prompt=prompt)
            if self.lang:
                kw["language"] = self.lang
            segs, info = self.model.transcribe(wav, **kw)
            if not self.lang:
                self.lang = info.language
            words = [w for s in segs for w in (s.words or [])]
            onset = find_onset(words, text, start)
            print(f"anchor idx={idx} ref={ref_t:.2f} guess={guess:.2f} "
                  f"onset={onset if onset is None else round(onset, 2)} "
                  f"text={text[:50]!r}", flush=True)
            if onset is not None and start + 1.0 < onset < start + dur - 2.0:
                out.append((ref_t, onset, text))
                prev_ref, prev_onset = ref_t, onset
            else:
                if onset is not None:
                    print(f"  (onset at window edge {onset:.2f}, rejected)")
        return out


def cmd_verify(args):
    aligner = Aligner(args.model)
    entries = [e for e in parse_lrc(args.lrc) if e[1]]
    file_dur = ffprobe_dur(args.audio)
    idxs = choose_anchors(entries)
    anchors = aligner.measure(args.audio, entries, idxs, file_dur, entries[-1][0])
    for ref_t, meas, _txt in anchors:
        print(f"offset at ref {ref_t:.2f}s: {meas - ref_t:+.2f}s")
    if anchors:
        offs = sorted(m - r for r, m, _ in anchors)
        print(f"median offset: {offs[len(offs) // 2]:+.2f}s, "
              f"spread: {offs[-1] - offs[0]:.2f}s")
    return 0


def cmd_shift(args):
    aligner = Aligner(args.model)
    entries = parse_lrc(args.lrc)
    nonempty = [(t, x) for t, x in entries if x]
    file_dur = ffprobe_dur(args.audio)
    idxs = choose_anchors(nonempty)
    # map anchor positions back into full entry list via text identity is
    # unnecessary: measure() works on the nonempty list directly
    anchors = aligner.measure(args.audio, nonempty, idxs, file_dur, nonempty[-1][0])
    if len(anchors) < 2:
        print("shift: fewer than 2 anchors measured — aborting")
        return 1
    offs = sorted(m - r for r, m, _ in anchors)
    median = offs[len(offs) // 2]
    spread = offs[-1] - offs[0]
    print(f"anchors={len(anchors)} offsets={[round(o, 2) for o in offs]} "
          f"median={median:+.2f} spread={spread:.2f}")
    if spread > 3.0:
        print("shift: offsets inconsistent (drift suspected) — "
              "use piecewise with measured anchors instead")
        return 1
    shifted = [(t + median, x) for t, x in entries]
    out = args.out or (os.path.splitext(args.lrc)[0] + ".shifted.lrc")
    write_lrc(out, shifted)
    print(f"wrote {out} (shift {median:+.2f}s)")
    return 0


def cmd_piecewise(args):
    entries = parse_lrc(args.lrc)
    anchors = []
    for part in args.anchors.split(","):
        a, b = part.split(":")
        anchors.append((float(a), float(b)))
    anchors.sort()

    def map_t(t):
        if t <= anchors[0][0]:
            return t + (anchors[0][1] - anchors[0][0])
        if t >= anchors[-1][0]:
            return t + (anchors[-1][1] - anchors[-1][0])
        for (a1, b1), (a2, b2) in zip(anchors, anchors[1:]):
            if a1 <= t <= a2:
                if a2 == a1:
                    return b1
                return b1 + (b2 - b1) * (t - a1) / (a2 - a1)
        return t

    out = args.out or (os.path.splitext(args.lrc)[0] + ".piecewise.lrc")
    write_lrc(out, [(map_t(t), x) for t, x in entries])
    print(f"wrote {out} via {len(anchors)} anchors")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("shift", "verify"):
        p = sub.add_parser(name)
        p.add_argument("audio")
        p.add_argument("--lrc", required=True)
        p.add_argument("--out", default=None)
        p.add_argument("--model", default="base")
    pp = sub.add_parser("piecewise")
    pp.add_argument("audio")
    pp.add_argument("--lrc", required=True)
    pp.add_argument("--anchors", required=True,
                    help="comma list of ref:file second pairs, e.g. 14.65:17.65,97.37:114.77")
    pp.add_argument("--out", default=None)
    args = ap.parse_args()
    return {"shift": cmd_shift, "verify": cmd_verify,
            "piecewise": cmd_piecewise}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
