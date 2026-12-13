#!/usr/bin/env python3
"""Synced terminal lyrics viewer.

Plays an audio file with mpv (headless video, IPC-controlled) and
highlights the current line from a sidecar .lrc file.

Usage:
  lyrics-sync FILE.mp3 [--lrc FILE.lrc] [--start SECONDS]
  lyrics-sync FILE.mp3 --demo-seconds N     (non-interactive test)
  lyrics-sync --mpris [--player NAME]       (follow an MPRIS player,
                                             e.g. kew/vlc, via playerctl)

Keys (interactive): space=pause/resume  n/p=seek +/-5s  q=quit
"""
import argparse
import curses
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import termios
import textwrap
import unicodedata
import time
import tty
import urllib.parse

TS_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")


def parse_lrc(path):
    entries = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = TS_RE.match(line.strip())
            if m:
                t = int(m.group(1)) * 60 + float(m.group(2))
                entries.append((t, m.group(3).strip()))
    entries.sort(key=lambda e: e[0])
    return entries


def current_idx(entries, pos):
    idx = -1
    for i, (t, _) in enumerate(entries):
        if t <= pos:
            idx = i
        else:
            break
    return idx


class MpvIpc:
    def __init__(self, sock_path, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.exists(sock_path):
                try:
                    self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    self.s.connect(sock_path)
                    self.f = self.s.makefile("rwb", buffering=0)
                    return
                except OSError:
                    pass
            time.sleep(0.1)
        raise RuntimeError("mpv IPC socket did not appear")

    def cmd(self, *args):
        self.f.write((json.dumps({"command": list(args)}) + "\n").encode())
        self.f.flush()

    def get(self, prop, rid):
        self.f.write((json.dumps({"command": ["get_property", prop], "request_id": rid}) + "\n").encode())
        self.f.flush()
        while True:
            line = self.f.readline()
            if not line:
                return None
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("request_id") == rid:
                return msg.get("data")

    def close(self):
        try:
            self.f.close()
            self.s.close()
        except OSError:
            pass


def render(entries, idx, title, out, centered=False):
    width = shutil.get_terminal_size().columns

    def styled(plain, codes):
        body = f"\033[{codes}m{plain}\033[0m" if codes else plain
        if centered:
            pad = max(0, (width - len(plain)) // 2)
            return " " * pad + body
        return body

    rows = []
    rows.append(styled(title, "1") if centered else f"\033[1m{title}\033[0m")
    rows.append("")
    start = max(0, idx - 2) if idx >= 0 else 0
    win = entries[start:start + 7] if entries else []
    if idx < 0 and entries:
        rows.append(f"  … starts at {entries[0][0]:.1f}s — {entries[0][1]}")
    for j, (t, text) in enumerate(win, start=start):
        if j == idx:
            rows.append(styled(f"> {text}", "1;7") if centered
                        else f"\033[1;7m> {text}\033[0m")
        elif text:
            rows.append(styled(text, "2") if centered else f"  {text}")
        else:
            rows.append("  ·")
    rows.append("")
    rows.append("[space] pause/resume  [n/p] seek  [q] quit")
    out.write("\033[H\033[2J" + "\n".join(rows) + "\n")
    out.flush()


def playerctl(player, *a):
    cmd = ["playerctl"]
    if player:
        cmd.append("--player=" + player)
    cmd += list(a)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def pick_player(preferred):
    listing = playerctl(None, "-l")
    if not listing:
        return None
    names = [n.strip() for n in listing.splitlines() if n.strip()]
    if preferred:
        for n in names:
            if preferred == n or preferred in n:
                return n
    for want in ("kew", "vlc", "cliamp", "spotify", "audacious"):
        for n in names:
            if want in n.lower():
                return n
    for n in names:
        if not any(n.lower().startswith(b) for b in ("firefox", "chromium", "chrome")):
            return n
    return None


def mpris_text_loop(args):
    """Follow an MPRIS player (kew/vlc/...) and show sidecar lyrics synced."""
    interactive = sys.stdin.isatty() and args.demo_seconds <= 0
    old_tty = None
    if interactive:
        old_tty = termios.tcgetattr(sys.stdin.fileno())
        tty.setcbreak(sys.stdin.fileno())
    out = sys.stdout
    if interactive:
        out.write("\033[2J\033[H")
        out.flush()
    selected = args.player or pick_player(None)
    cur_path = None
    entries = []
    missing = False
    last_key = None
    last_idx = None
    started = time.time()
    try:
        while True:
            if selected is None:
                selected = pick_player(args.player)
            url = playerctl(selected, "metadata", "xesam:url") if selected else None
            pos_s = playerctl(selected, "position") if selected else None
            path = None
            if url and url.startswith("file://"):
                path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
            if path != cur_path:
                cur_path = path
                last_idx = None
                entries = []
                missing = False
                if path:
                    lrc = os.path.splitext(path)[0] + ".lrc"
                    if os.path.isfile(lrc):
                        entries = parse_lrc(lrc)
                    else:
                        missing = True
            if selected is None or pos_s is None or path is None:
                key = ("waiting", selected)
                if key != last_key or args.demo_seconds > 0:
                    who = selected or "kew / vlc / cliamp"
                    out.write("\033[H\033[2J")
                    out.write(f"\n\n  ♪ waiting for a player ({who})…\n")
                    out.write("  start kew and play a song — synced lyrics appear here.\n")
                    out.flush()
                    last_key = key
            elif missing or not entries:
                name = os.path.basename(cur_path or "?")
                key = ("missing", cur_path)
                if key != last_key or args.demo_seconds > 0:
                    out.write("\033[H\033[2J")
                    out.write(f"\n\n  ♪ {name}\n\n")
                    out.write("  no synced .lrc sidecar for this track yet.\n")
                    out.flush()
                    last_key = key
            else:
                try:
                    pos = float(pos_s)
                except ValueError:
                    pos = 0.0
                idx = current_idx(entries, pos)
                key = ("playing", cur_path)
                if idx != last_idx or key != last_key or args.demo_seconds > 0:
                    render(entries, idx, os.path.basename(cur_path or ""), out, centered=True)
                    last_idx = idx
                    last_key = key
            if args.demo_seconds > 0 and time.time() - started >= args.demo_seconds:
                break
            if interactive:
                r, _, _ = select.select([sys.stdin], [], [], 0.25)
                if r:
                    key_in = sys.stdin.read(1)
                    if key_in in ("q", "Q"):
                        break
                    elif key_in == " " and selected:
                        playerctl(selected, "play-pause")
                        last_idx = None
                    elif key_in == "n" and selected:
                        playerctl(selected, "seek", "5")
                        last_idx = None
                    elif key_in == "p" and selected:
                        playerctl(selected, "seek", "-5")
                        last_idx = None
            else:
                time.sleep(0.25)
    finally:
        if old_tty is not None:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_tty)
    return 0


def _disp_width(s):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def _truncate_disp(s, maxw):
    """Truncate by terminal display cells (not chars) — wide CJK/fullwidth
    chars count as 2, so len()-based truncation overflows and wraps."""
    out = []
    w = 0
    for c in s:
        cw = 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
        if w + cw > maxw:
            break
        out.append(c)
        w += cw
    return "".join(out)


def _align_lines(lines, width, alignment):
    """Reference (lyrics-in-terminal util.align): 0=center, 1=left, 2=right."""
    if alignment == 1:
        return list(lines)
    if alignment == 0:
        return [line.center(width) for line in lines]
    return [line.rjust(width - 1) for line in lines]


def _build_wrapped(entries, term_width):
    """Word-wrap lyric texts to term_width-5 when too long (reference rule)."""
    if not entries:
        return [], [], 0
    maxlen = max(len(t) for _, t in entries)
    if maxlen > term_width - 5 and term_width > 12:
        wrapped, owners = [], []
        for ei, (_ts, txt) in enumerate(entries):
            for part in (textwrap.wrap(txt, width=max(10, term_width - 5)) or [""]):
                wrapped.append(part)
                owners.append(ei)
    else:
        wrapped = [t for _, t in entries]
        owners = list(range(len(entries)))
    track_width = max((len(x) for x in wrapped), default=0)
    return wrapped, owners, track_width


def _track_info(title, artist, album, width, alignment):
    """Reference titlebar: 3 lines padded to fill width (reverse-video bar)."""
    infos = _align_lines([title, artist, album], width, alignment)
    offset = alignment % 2
    pad = " " * offset
    out = []
    for t in infos:
        t = _truncate_disp(t, max(0, width - offset))
        out.append(pad + t + " " * max(0, width - _disp_width(t) - offset))
    return out


def _mpris_state(player):
    if not player:
        return None
    meta = playerctl(player, "metadata", "--format",
                     "{{title}}\t{{artist}}\t{{album}}\t{{xesam:url}}")
    if meta is None:
        return None
    parts = (meta.split("\t") + ["", "", "", ""])[:4]
    url = parts[3]
    path = None
    if url.startswith("file://"):
        path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
    pos_s = playerctl(player, "position")
    try:
        pos = float(pos_s) if pos_s is not None else None
    except ValueError:
        pos = None
    return {"title": parts[0], "artist": parts[1], "album": parts[2],
            "url": url, "path": path, "pos": pos,
            "status": playerctl(player, "status")}


def mpris_curses_loop(args):
    """Synced follower laid out like lyrics-in-terminal's curses Window:
    3-row reverse titlebar, lyrics viewport rows 4..height-2 (word-wrapped,
    alignment offset by longest line), % statusbar on the last row.
    Auto-scroll puts the current lyric at the top of the viewport (like the
    reference's manual scroll position). Arrow keys scroll by a relative
    delta from the current lyric (playback keeps flowing at that offset);
    after 4s without scrolling (or pressing f) it snaps back to the current
    lyric. j/k/l switch left/center/right alignment (reference bindings)."""
    state = {"player": args.player or pick_player(None), "path": None,
             "entries": [], "wrapped": [], "owners": [], "track_width": 0,
             "alignment": 1, "manual": False, "view": 0, "delta": 0,
             "last_scroll": 0.0, "last_size": None}

    def rebuild(term_width):
        state["wrapped"], state["owners"], state["track_width"] = \
            _build_wrapped(state["entries"], term_width)

    def safe_add(stdscr, y, x, s, attr=0):
        h, w = stdscr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        try:
            stdscr.addstr(y, x, _truncate_disp(s, max(0, w - x - 1)), attr)
        except curses.error:
            pass

    def draw(stdscr, st):
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        if h < 6 or w < 16:
            safe_add(stdscr, 0, 1, "terminal too small — enlarge window")
            stdscr.refresh()
            return
        if st is None or st["pos"] is None or st["path"] is None or st.get("status") == "Stopped":
            name = state["player"] or "kew"
            safe_add(stdscr, 0, 1, f"{name} player is not running!")
            safe_add(stdscr, 2, 1, "start kew and play a song — synced lyrics appear here.")
            stdscr.refresh()
            return
        # titlebar: 3 reverse rows, padded to width-1
        title = st["title"] or os.path.basename(st["path"])
        # w-2 (not w-1): writing into the very last column makes curses wrap
        # the final char onto the next row (stray "A" artifact at narrow widths)
        info = _track_info(title, st["artist"], st["album"], w - 2, state["alignment"])
        safe_add(stdscr, 0, 1, info[0], curses.A_REVERSE)
        safe_add(stdscr, 1, 1, info[1], curses.A_REVERSE | curses.A_BOLD | curses.A_DIM)
        safe_add(stdscr, 2, 1, info[2], curses.A_REVERSE)
        # alignment offset (reference set_offset)
        if state["alignment"] == 0:
            pad_offset = max(0, (w - state["track_width"]) // 2)
        elif state["alignment"] == 1:
            pad_offset = 2
        else:
            pad_offset = max(0, w - state["track_width"])
        if not state["entries"]:
            safe_add(stdscr, 4, pad_offset, "No synced lyrics for this track.")
        else:
            cur_entry = current_idx(state["entries"], st["pos"])
            aligned = _align_lines(state["wrapped"], state["track_width"],
                                   state["alignment"])
            avail = max(0, h - 2 - 4)
            for row in range(avail):
                wi = state["view"] + row
                if wi >= len(aligned):
                    break
                attr = 0
                if state["owners"][wi] == cur_entry and cur_entry >= 0:
                    attr = curses.A_REVERSE | curses.A_BOLD
                safe_add(stdscr, 4 + row, pad_offset, aligned[wi], attr)
            # statusbar: progress % at bottom-right (reference)
            total = max(1, len(state["wrapped"]))
            pct = f" {round(state["view"] * 100 / total) + 1}% "
            if state["manual"]:
                pct = " MANUAL" + pct
            safe_add(stdscr, h - 1, max(0, w - len(pct)), pct, curses.A_DIM)
        stdscr.refresh()

    def run(stdscr):
        curses.curs_set(0)
        stdscr.timeout(200)
        started = time.time()
        while True:
            if state["player"] is None:
                state["player"] = pick_player(args.player)
            st = _mpris_state(state["player"]) if state["player"] else None
            h, w = stdscr.getmaxyx()
            path = st["path"] if st else None
            if path != state["path"]:
                state["path"] = path
                state["entries"] = []
                state["manual"] = False
                state["view"] = 0
                state["delta"] = 0
                state["last_scroll"] = 0.0
                if path:
                    lrc = os.path.splitext(path)[0] + ".lrc"
                    if os.path.isfile(lrc):
                        state["entries"] = parse_lrc(lrc)
                rebuild(w)
            if state["last_size"] != (h, w):
                state["last_size"] = (h, w)
                rebuild(w)
            # auto-follow with relative manual delta + idle snap-back (4s).
            # view is recomputed from the current lyric each poll, so resizes
            # (re-wraps) and playback advance keep the same lyric anchored.
            if st and st["pos"] is not None and state["entries"]:
                if state["manual"] and time.time() - state["last_scroll"] > 4.0:
                    state["manual"] = False
                    state["delta"] = 0
                cur = current_idx(state["entries"], st["pos"])
                cur_w = state["owners"].index(cur) \
                    if cur >= 0 and cur in state["owners"] else 0
                base = cur_w + (state["delta"] if state["manual"] else 0)
                state["view"] = max(0, min(base,
                                           max(0, len(state["wrapped"]) - 1)))
                if state["manual"]:
                    state["delta"] = state["view"] - cur_w
            else:
                state["view"] = max(0, min(state["view"],
                                           max(0, len(state["wrapped"]) - 1)))
            draw(stdscr, st)
            if args.demo_seconds > 0 and time.time() - started >= args.demo_seconds:
                break
            try:
                key = stdscr.getch()
            except curses.error:
                key = -1
            if key == -1:
                continue
            if key in (ord("q"), ord("Q")):
                break
            elif key == ord("j"):
                state["alignment"] = 1
            elif key == ord("k"):
                state["alignment"] = 0
            elif key == ord("l"):
                state["alignment"] = 2
            elif key == curses.KEY_DOWN:
                state["manual"] = True
                state["last_scroll"] = time.time()
                state["delta"] += 1
            elif key == curses.KEY_UP:
                state["manual"] = True
                state["last_scroll"] = time.time()
                state["delta"] -= 1
            elif key == curses.KEY_RIGHT:
                state["manual"] = True
                state["last_scroll"] = time.time()
                state["delta"] += 5
            elif key == curses.KEY_LEFT:
                state["manual"] = True
                state["last_scroll"] = time.time()
                state["delta"] -= 5
            elif key == ord("f"):
                state["manual"] = False
                state["delta"] = 0
            elif key == ord(" ") and state["player"]:
                playerctl(state["player"], "play-pause")
            elif key == ord("n") and state["player"]:
                playerctl(state["player"], "seek", "5")
            elif key == ord("p") and state["player"]:
                playerctl(state["player"], "seek", "-5")

    curses.wrapper(run)
    return 0


def mpris_loop(args):
    if sys.stdout.isatty():
        return mpris_curses_loop(args)
    return mpris_text_loop(args)


def main():
    ap = argparse.ArgumentParser(description="Synced .lrc lyrics in terminal (mpv-backed)")
    ap.add_argument("audio", nargs="?", default=None)
    ap.add_argument("--mpris", action="store_true",
                    help="follow an MPRIS player (kew/vlc/...) instead of playing a file")
    ap.add_argument("--player", default=None, help="preferred playerctl player name")
    ap.add_argument("--lrc", default=None)
    ap.add_argument("--start", type=float, default=0.0, help="start position in seconds")
    ap.add_argument("--demo-seconds", type=float, default=0.0,
                    help="non-interactive: play this many seconds of output, then exit")
    ap.add_argument("--ao", default=os.environ.get("LYRICS_SYNC_AO", "auto"),
                    help="mpv audio output (default: auto, env LYRICS_SYNC_AO)")
    args = ap.parse_args()

    if args.mpris:
        return mpris_loop(args)
    if not args.audio:
        ap.error("an audio file is required unless --mpris is given")
    if not os.path.isfile(args.audio):
        print(f"audio file not found: {args.audio}", file=sys.stderr)
        return 2
    lrc_path = args.lrc or os.path.splitext(args.audio)[0] + ".lrc"
    if not os.path.isfile(lrc_path):
        print(f"no .lrc sidecar found: {lrc_path}", file=sys.stderr)
        print("hint: expected the same basename as the audio file", file=sys.stderr)
        return 2
    entries = parse_lrc(lrc_path)
    if not entries:
        print(f"no timestamped lines in {lrc_path}", file=sys.stderr)
        return 2

    sock = f"/tmp/mpv-lyrics-{os.getpid()}.sock"
    try:
        os.unlink(sock)
    except FileNotFoundError:
        pass

    cmd = ["mpv", "--no-video", "--really-quiet", f"--audio-display=no",
           f"--ao={args.ao}", f"--input-ipc-server={sock}"]
    if args.start > 0:
        cmd.append(f"--start={args.start}")
    cmd.append(args.audio)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    title = os.path.basename(args.audio)

    interactive = sys.stdin.isatty() and args.demo_seconds <= 0
    old_tty = None
    if interactive:
        old_tty = termios.tcgetattr(sys.stdin.fileno())
        tty.setcbreak(sys.stdin.fileno())

    ipc = None
    try:
        ipc = MpvIpc(sock)
        started = time.time()
        rid = 1
        last_idx = None
        out = sys.stdout
        if interactive:
            out.write("\033[2J\033[H")
            out.flush()
        while True:
            pos = ipc.get("time-pos", rid)
            rid += 1
            if pos is None:
                pos = args.start
            idx = current_idx(entries, float(pos))
            if idx != last_idx or args.demo_seconds > 0:
                render(entries, idx, title, out)
                last_idx = idx
            if args.demo_seconds > 0 and time.time() - started >= args.demo_seconds:
                break
            if proc.poll() is not None:
                break
            if interactive:
                r, _, _ = select.select([sys.stdin], [], [], 0.25)
                if r:
                    key = sys.stdin.read(1)
                    if key in ("q", "Q"):
                        break
                    elif key == " ":
                        ipc.cmd("cycle", "pause")
                    elif key == "n":
                        ipc.cmd("seek", 5, "relative")
                    elif key == "p":
                        ipc.cmd("seek", -5, "relative")
            else:
                time.sleep(0.25)
    finally:
        if old_tty is not None:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_tty)
        if ipc is not None:
            try:
                ipc.cmd("quit")
            except OSError:
                pass
            ipc.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            os.unlink(sock)
        except FileNotFoundError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
