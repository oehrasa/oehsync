#!/usr/bin/env bash
# oehsync installer: links CLI tools, appends fish snippets, patches kew config.
# Idempotent; backs up every file it modifies to <file>.bak-pre-oehsync-<ts>.
# Env overrides:
#   KEW_CONFIG_DIR   kew config dir (default: auto-detect Flatpak, then native)
#   HOME             standard; used for ~/.local/bin and ~/.config/fish
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TS="$(date +%Y%m%d%H%M%S)"
BACKED_UP=()

backup() {
    local f="$1"
    [ -f "$f" ] || return 0
    for b in "${BACKED_UP[@]:-}"; do [ "$b" = "$f" ] && return 0; done
    cp -a "$f" "$f.bak-pre-oehsync-$TS"
    BACKED_UP+=("$f")
    echo "backup: $f.bak-pre-oehsync-$TS"
}

find_share_file() {
    local name="$1" cand
    for cand in \
        "$HOME"/.local/share/flatpak/app/com.kewplayer.kew/*/active/files/share/kew/"$name" \
        "/home/${USER:-}"/.local/share/flatpak/app/com.kewplayer.kew/*/active/files/share/kew/"$name" \
        "$HOME"/.local/share/flatpak/app/com.kewplayer.kew/*/*/files/share/kew/"$name" \
        /usr/share/kew/"$name"; do
        if [ -f "$cand" ]; then echo "$cand"; return 0; fi
    done
    return 1
}

# ---- locate kew config dir -------------------------------------------------
if [ -n "${KEW_CONFIG_DIR:-}" ]; then
    KEW_DIR="$KEW_CONFIG_DIR"
elif [ -d "$HOME/.var/app/com.kewplayer.kew/config/kew" ]; then
    KEW_DIR="$HOME/.var/app/com.kewplayer.kew/config/kew"
elif [ -d "$HOME/.config/kew" ]; then
    KEW_DIR="$HOME/.config/kew"
else
    echo "error: kew config not found. Install kew first (Flatpak: com.kewplayer.kew)" >&2
    echo "       or set KEW_CONFIG_DIR explicitly." >&2
    exit 1
fi
mkdir -p "$KEW_DIR/themes" "$KEW_DIR/layouts"
echo "kew config dir: $KEW_DIR"

# ---- locate kew state file --------------------------------------------------
STATE=""
for cand in "$KEW_DIR/../../.local/state/kewstaterc" \
            "$HOME/.local/state/kewstaterc" \
            "$HOME/.local/state/kew/kewstaterc"; do
    if [ -f "$cand" ]; then STATE="$cand"; break; fi
done
if [ -z "$STATE" ]; then
    case "$KEW_DIR" in
        */.var/app/com.kewplayer.kew/config/kew) STATE="$KEW_DIR/../../.local/state/kewstaterc" ;;
        *) STATE="$HOME/.local/state/kewstaterc" ;;
    esac
    mkdir -p "$(dirname "$STATE")"
    printf '[colors]\ntheme=albumcolors\ncolorMode=3\n\n[visualizer]\nvisualizerColortype=3\n' > "$STATE"
    echo "created minimal state file: $STATE"
fi
echo "kew state file: $STATE"

# ---- patch kewrc + state, theme file, layout -------------------------------
backup "$KEW_DIR/kewrc"
backup "$STATE"
KEW_DIR="$KEW_DIR" STATE_FILE="$STATE" TS="$TS" python3 - <<'PY'
import os, re, shutil

kew_dir = os.environ["KEW_DIR"]
state = os.environ["STATE_FILE"]
ts = os.environ["TS"]

def backup(p):
    if os.path.exists(p):
        shutil.copy2(p, f"{p}.bak-pre-oehsync-{ts}")

def read_lines(p):
    if not os.path.exists(p):
        return []
    return open(p, encoding="utf-8", errors="ignore").read().splitlines()

def write_lines(p, lines):
    open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")

def section_range(lines, section):
    start = None
    for i, l in enumerate(lines):
        if re.match(rf"\[{re.escape(section)}\]\s*$", l.strip()):
            start = i
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if re.match(r"\[[^\]]+\]\s*$", lines[j].strip()):
            end = j
            break
    return start, end

def set_key(path, section, key, value):
    lines = read_lines(path)
    # if the key already exists anywhere, replace it there (avoids duplicates
    # when the key lives in a different section than expected)
    for i, l in enumerate(lines):
        if re.match(rf"{re.escape(key)}=", l):
            lines[i] = f"{key}={value}"
            write_lines(path, lines)
            return
    if section == "":  # preamble before first section
        head_end = next((i for i, l in enumerate(lines)
                         if re.match(r"\[[^\]]+\]\s*$", l.strip())), len(lines))
        for i in range(head_end):
            if re.match(rf"{re.escape(key)}=", lines[i]):
                lines[i] = f"{key}={value}"
                write_lines(path, lines)
                return
        lines.insert(head_end, f"{key}={value}")
        write_lines(path, lines)
        return
    rng = section_range(lines, section)
    if rng is None:
        lines += ["", f"[{section}]", f"{key}={value}"]
        write_lines(path, lines)
        return
    start, end = rng
    for i in range(start + 1, end):
        if re.match(rf"{re.escape(key)}=", lines[i]):
            lines[i] = f"{key}={value}"
            write_lines(path, lines)
            return
    lines.insert(start + 1, f"{key}={value}")
    write_lines(path, lines)

def ensure_bind(path):
    lines = read_lines(path)
    lines = [l for l in lines if not re.match(
        r"#?bind\s*=\s*(t|F9)\s*,\s*cycleThemes", l.strip()) and not re.match(
        r"#?bind\s*=\s*t\s*,\s*collapseFolder", l.strip())]
    rng = section_range(lines, "key bindings")
    new = ["bind = F9, cycleThemes",
           "bind = t, collapseFolder  # t neutralized: was default cycleThemes"]
    if rng is None:
        lines += ["", "[key bindings]"] + new
    else:
        start, _end = rng
        lines[start + 1:start + 1] = new
    write_lines(path, lines)

kewrc = os.path.join(kew_dir, "kewrc")
if not os.path.exists(kewrc):
    open(kewrc, "w").write("# minimal kewrc created by oehsync installer\n")
backup(kewrc)
set_key(kewrc, "", "allowNotifications", "0")
# play through the queue once, in order: no repeat loop, no shuffle
set_key(kewrc, "", "repeatState", "0")
set_key(kewrc, "", "shuffleEnabled", "0")
set_key(kewrc, "colors", "theme", "albumcolors")
set_key(kewrc, "colors", "colorMode", "3")
set_key(kewrc, "spectrum visualizer", "visualizerColorType", "3")
ensure_bind(kewrc)

if os.path.exists(state):
    backup(state)
    set_key(state, "colors", "theme", "albumcolors")
    set_key(state, "colors", "colorMode", "3")
    set_key(state, "visualizer", "visualizerColortype", "3")
    set_key(state, "", "repeatState", "0")
    set_key(state, "", "shuffleEnabled", "0")
    # allowNotifications lives in [miscellaneous] in the state file; patch if present
    lines = read_lines(state)
    for i, l in enumerate(lines):
        if re.match(r"allowNotifications=", l):
            lines[i] = "allowNotifications=0"
    write_lines(state, lines)
print("patched kewrc + state")
PY

# theme: stock albumcolors with the one-line lyric override (generated locally)
THEME_FILE="$KEW_DIR/themes/albumcolors.theme"
if [ ! -f "$THEME_FILE" ]; then
    SRC_THEME="$(find_share_file themes/albumcolors.theme || true)"
    if [ -n "$SRC_THEME" ]; then
        cp "$SRC_THEME" "$THEME_FILE"
        echo "theme: copied stock albumcolors.theme from $SRC_THEME"
    else
        echo "warning: albumcolors.theme not found in kew share dirs; ensure kew install provides it" >&2
    fi
fi
if [ -f "$THEME_FILE" ]; then
    backup "$THEME_FILE"
    sed -i 's/^trackview\.lyrics=.*/trackview.lyrics=15/' "$THEME_FILE"
    echo "theme: trackview.lyrics=15 (bright white, passes album derivation untouched)"
fi

# layout: alt layout as current (copied from local kew install, not vendored)
SRC_LAYOUT="$(find_share_file layouts/alt.layout || true)"
if [ -n "$SRC_LAYOUT" ]; then
    CUR_LAYOUT="$KEW_DIR/layouts/current.layout"
    if [ -f "$CUR_LAYOUT" ] && ! cmp -s "$CUR_LAYOUT" "$SRC_LAYOUT"; then
        backup "$CUR_LAYOUT"
    fi
    cp "$SRC_LAYOUT" "$CUR_LAYOUT"
    echo "layout: alt.layout installed as current.layout"
else
    echo "warning: alt.layout not found in kew share dirs; skipping layout" >&2
fi

# ---- fish snippets ----------------------------------------------------------
FISH_CONFIG="$HOME/.config/fish/config.fish"
mkdir -p "$(dirname "$FISH_CONFIG")"
touch "$FISH_CONFIG"
if grep -q 'oehsync snippets start' "$FISH_CONFIG"; then
    echo "fish: oehsync snippets already present, skipping"
elif grep -q '^function ytdl' "$FISH_CONFIG"; then
    echo "fish: ytdl already present without oehsync markers, skipping append (remove the old block manually to migrate)"
else
    backup "$FISH_CONFIG"
    cat "$REPO_DIR/fish/snippets.fish" >> "$FISH_CONFIG"
    echo "fish: oehsync snippets appended to $FISH_CONFIG"
fi

# ---- CLI symlinks ------------------------------------------------------------
mkdir -p "$HOME/.local/bin"
for tool in fetch-lyrics lyrics-sync ytdl lyrics-translate lyrics-align lyrics-covers lyrics-audit; do
    chmod +x "$REPO_DIR/bin/$tool"
    target="$HOME/.local/bin/$tool"
    if [ -e "$target" ] && [ ! -L "$target" ]; then
        backup "$target"
    fi
    ln -sf "$REPO_DIR/bin/$tool" "$target"
    echo "linked: $target -> $REPO_DIR/bin/$tool"
done

echo
echo "oehsync installed. Next: open a new fish shell, run 'ytdl <url>' or 'kew'."
echo "Note: quit any running kew first so it does not overwrite the state file on exit."
