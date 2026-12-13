# >>> oehsync snippets start >>>
# Synced-lyrics music workflow: ytdl (download+fetch), kew, biglyrics.
# Requires: yt-dlp, ffmpeg, fetch-lyrics + lyrics-sync on PATH (see install.sh),
# and kew (flatpak com.kewplayer.kew or native) for playmusic.

function playmusic --description "kew player: no args=browse library, args=search-play"
    flatpak run com.kewplayer.kew $argv
end

# Big-font synced lyrics pane (follows kew/vlc via MPRIS): biglyrics [--player NAME]
function biglyrics --description "big-font kitty window running lyrics-sync --mpris"
    kitty --override font_size=22 --start-as=maximized --title "♪ lyrics" $HOME/.local/bin/lyrics-sync --mpris $argv
end

# Download MP3 with embedded metadata + auto-fetch synced .lrc sidecar.
# Search queries go through an interactive picker (official sources ranked
# first); URLs pass through. Falls back to plain yt-dlp if the oehsync
# ytdl binary is not installed.
function ytdl --description "yt-dlp MP3 + synced lyrics sidecar (with search picker)"
    if test -x $HOME/.local/bin/ytdl
        $HOME/.local/bin/ytdl $argv
        return
    end
    set -l files (yt-dlp -x --no-update --audio-format mp3 --embed-metadata --embed-thumbnail -o "$HOME/Music/%(title)s [%(id)s].%(ext)s" --print "after_move:filepath" $argv)
    for f in $files
        if test -f "$f"
            fetch-lyrics --rename --retag "$f"
        end
    end
end
# spotDL: Spotify query/URL -> MP3 with tags + square art + synced .lrc sidecar.
# Audio is matched from YouTube Music/YouTube/SoundCloud by Spotify metadata
# (ISRC/duration), which avoids most fan-made variants. Interactive match
# picker may appear; if a download ends up without a .lrc, run:
#   fetch-lyrics <file>
function spdl --description "spotDL: Spotify -> MP3 + tags + art + .lrc in ~/Music"
    spotdl --generate-lrc --lyrics synced musixmatch --format mp3 --bitrate 320k --audio youtube-music youtube soundcloud --output "$HOME/Music/{artist} - {title}.{output-ext}" download $argv
end
# <<< oehsync snippets end <<<
