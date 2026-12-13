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
