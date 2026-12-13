import oehsync.fetch as fx


def test_sanitize_component():
    assert fx.sanitize_component("AC/DC") == "AC-DC"
    assert fx.sanitize_component("a/b\\c") == "a-b-c"
    assert fx.sanitize_component("...") == "unknown"
    assert fx.sanitize_component("Normal Title") == "Normal Title"


def test_clean_title_pipe():
    assert fx.clean_title("A | B | C") == "A"
    assert fx.clean_title("[HD] Song (Official Video)") == "Song"


def test_candidates_trailer_title():
    cands = fx.segment_candidates(
        "Cyberpunk: Edgerunners 2 | High Forever (Marlon Hoffstadt Remix) "
        "| Music Video | Netflix", "Netflix")
    assert ("Marlon Hoffstadt", "High Forever") in cands
    assert ("", "High Forever") in cands
    assert all(t != "Music Video" for _a, t in cands)  # junk segment filtered


def test_candidates_reversed_title_artist():
    cands = fx.segment_candidates(
        "In Love With Myself - Petite Meller, Kalman Chodakiewitz, "
        "Eli Shiffman, (Cyberpunk: Edgerunners 2)", "LatinHype")
    assert ("Petite Meller", "In Love With Myself") in cands
    assert ("", "In Love With Myself") in cands


def test_extract_qualifiers():
    q = fx.extract_qualifiers(
        "doja cat - 4morant [ sped up ] [RMQFALe3CIA].mp3",
        "4 Morant (Better Luck Next Time)")
    assert q == ["sped up"]
    # already present in matched title -> not duplicated
    q2 = fx.extract_qualifiers(
        "Song (Marlon Hoffstadt Remix) [abc12345678].mp3",
        "High Forever (Marlon Hoffstadt Remix)")
    assert q2 == []


def test_find_synced_trailer_gate(monkeypatch):
    def fake_lrclib(path, params):
        if path == "get":
            return {"id": 9, "artistName": "Petite Meller",
                    "trackName": "In Love With Myself", "duration": 173.0,
                    "syncedLyrics": "[00:09.15] Looking out from afar"}
        return []

    monkeypatch.setattr(fx, "lrclib", fake_lrclib)
    cands = [("Petite Meller", "In Love With Myself")]
    # duration differs by 19s (trailer): rejected in strong pass, OK in trailer pass
    assert fx.find_synced(cands, 192.0, allow_trailer=False) is None
    hit = fx.find_synced(cands, 192.0, allow_trailer=True)
    assert hit is not None and hit["artist"] == "Petite Meller"
    # empty-artist candidates never trailer-match
    assert fx.find_synced([("", "In Love With Myself")], 192.0,
                          allow_trailer=True) is None


def test_find_synced_search_requires_title_match(monkeypatch):
    # duration-close but wrong-title search results must be rejected;
    # the trailer pass then accepts the exact artist+title match
    def fake_lrclib(path, params):
        if path == "get":
            return None
        if params.get("track_name") == "High Forever":
            return [
                {"id": 1, "artistName": "Zard",
                 "trackName": "心を開いて （Music Video）", "duration": 247.0,
                 "syncedLyrics": "[00:00.58] wrong"},
                {"id": 2, "artistName": "Petite Meller, Marlon Hoffstadt",
                 "trackName": "High Forever", "duration": 229.0,
                 "syncedLyrics": "[00:11.58] I just wanna call you"},
            ]
        return [{"id": 1, "artistName": "Zard",
                 "trackName": "心を開いて （Music Video）", "duration": 247.0,
                 "syncedLyrics": "[00:00.58] wrong"}]

    monkeypatch.setattr(fx, "lrclib", fake_lrclib)
    cands = [("", "Cyberpunk: Edgerunners 2"), ("Marlon Hoffstadt", "High Forever")]
    assert fx.find_synced(cands, 248.0, allow_trailer=False) is None
    hit = fx.find_synced(cands, 248.0, allow_trailer=True)
    assert hit is not None and hit["artist"] == "Petite Meller, Marlon Hoffstadt"


def test_shift_lyrics():
    out = fx.shift_lyrics("[00:50.84]Gumpalan awan\n[01:03.47]Senyuman", 5.4)
    assert out.splitlines()[0].startswith("[00:56.24]")
    assert out.splitlines()[1].startswith("[01:08.87]")


def test_find_synced_rejects_fuzzy_wrong_artist(monkeypatch):
    def fake_lrclib(path, params):
        if path == "get" and params.get("artist_name") == "LatinHype":
            return {"id": 1, "artistName": "Zara Larsson",
                    "trackName": "In Love With Myself", "duration": 166.0,
                    "syncedLyrics": "[00:01.00] wrong song"}
        if path == "get" and params.get("artist_name") == "Petite Meller":
            return {"id": 2, "artistName": "Petite Meller",
                    "trackName": "In Love With Myself", "duration": 173.0,
                    "syncedLyrics": "[00:09.15] Looking out from afar"}
        return []

    monkeypatch.setattr(fx, "lrclib", fake_lrclib)
    cands = [("LatinHype", "In Love With Myself - Petite Meller, Kalman (Cyberpunk: Edgerunners 2)"),
             ("Petite Meller", "In Love With Myself")]
    hit = fx.find_synced(cands, 173.0)
    assert hit is not None
    assert hit["artist"] == "Petite Meller"
    assert "wrong song" not in hit["lyrics"]
