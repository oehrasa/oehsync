import io

from oehsync import download as dl

SAMPLE = (
    "aaa111 ||| Artist - Song (Lyrics Video) ||| RandomFanUploads ||| 180 ||| 9000\n"
    "bbb222 ||| Artist - Song (Official Audio) ||| Artist - Topic ||| 173 ||| 1200000\n"
    "ccc333 ||| Song | Music Video | Netflix ||| SonySoundtracksVEVO ||| 175 ||| 500000\n"
)


def test_parse_search_results():
    cands = dl.parse_search_results(SAMPLE)
    assert len(cands) == 3
    assert cands[0]["id"] == "aaa111"
    assert cands[1]["channel"] == "Artist - Topic"
    assert cands[1]["duration"] == 173.0


def test_official_ranking_prefers_topic():
    cands = dl.parse_search_results(SAMPLE)
    rec = dl.recommended_index(cands, "Artist")
    assert rec == 1  # Topic channel beats the fan upload listed first


def test_pick_noninteractive_uses_ranked():
    cands = dl.parse_search_results(SAMPLE)
    idx = dl.pick_candidate(cands, "Artist - Song", isatty=False, out=io.StringIO())
    assert idx == 1


def test_pick_interactive_choice_and_quit():
    cands = dl.parse_search_results(SAMPLE)
    out = io.StringIO()
    assert dl.pick_candidate(cands, "Artist - Song",
                             input_fn=lambda _p: "3", isatty=True, out=out) == 2
    assert dl.pick_candidate(cands, "Artist - Song",
                             input_fn=lambda _p: "q", isatty=True, out=out) is None
    assert dl.pick_candidate(cands, "Artist - Song",
                             input_fn=lambda _p: "", isatty=True, out=out) == 1


def test_resolve_url_passthrough():
    argv = dl.resolve_argv(["https://www.youtube.com/watch?v=xyz"],
                           picker=True, isatty=False)
    assert argv == ["https://www.youtube.com/watch?v=xyz"]


def test_extract_replace_forms():
    assert dl.extract_replace(["--replace", "KvMY1uzSC1E", "https://youtu.be/x"]) == \
        ("KvMY1uzSC1E", False, ["https://youtu.be/x"])
    assert dl.extract_replace(["https://youtu.be/x", "--old=KvMY1uzSC1E"]) == \
        ("KvMY1uzSC1E", False, ["https://youtu.be/x"])
    assert dl.extract_replace(["--new-art", "https://youtu.be/x"]) == (None, False, ["https://youtu.be/x"])
    assert dl.extract_replace(["--keep-art", "https://youtu.be/x"]) == (None, True, ["https://youtu.be/x"])
    assert dl.extract_replace(["https://youtu.be/x"]) == (None, False, ["https://youtu.be/x"])
    try:
        dl.extract_replace(["--replace"])
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_find_replace_target(tmp_path):
    keep = tmp_path / "Rosa Walton - Stay [KvMY1uzSC1E].mp3"
    keep.touch()
    (tmp_path / "Other - Song [aaaaaaaaaaa].mp3").touch()
    assert dl.find_replace_target("KvMY1uzSC1E", str(tmp_path)) == str(keep)
    assert dl.find_replace_target("https://youtu.be/KvMY1uzSC1E?si=x", str(tmp_path)) == str(keep)
    assert dl.find_replace_target("stay [kvm", str(tmp_path)) == str(keep)  # unique substring, ci
    assert dl.find_replace_target(str(keep), str(tmp_path)) == str(keep)
    for bad in ("missing-id-does-not-exist", ".mp3"):  # none / ambiguous
        try:
            dl.find_replace_target(bad, str(tmp_path))
            raise AssertionError(f"expected ValueError for {bad!r}")
        except ValueError:
            pass


def test_plan_sidecars():
    assert dl.plan_sidecars(0.5, fetch_ok=True) == "preserve"
    assert dl.plan_sidecars(0.5, fetch_ok=False) == "preserve"
    assert dl.plan_sidecars(9.0, fetch_ok=True) == "fresh"
    assert dl.plan_sidecars(9.0, fetch_ok=False) == "abort"
    assert dl.plan_sidecars(None, fetch_ok=True) == "fresh"
    assert dl.plan_sidecars(None, fetch_ok=False) == "abort"
