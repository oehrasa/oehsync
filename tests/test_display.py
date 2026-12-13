import oehsync.display as disp


def test_parse_lrc(tmp_path):
    p = tmp_path / "x.lrc"
    p.write_text("[00:01.26] first\nnot a lyric line\n[01:05.50] second\n",
                 encoding="utf-8")
    entries = disp.parse_lrc(str(p))
    assert entries == [(1.26, "first"), (65.5, "second")]


def test_current_idx():
    entries = [(10.0, "a"), (20.0, "b"), (30.0, "c")]
    assert disp.current_idx(entries, 5.0) == -1
    assert disp.current_idx(entries, 10.0) == 0
    assert disp.current_idx(entries, 25.0) == 1
    assert disp.current_idx(entries, 35.0) == 2


def test_build_wrapped():
    entries = [(0.0, "short"), (10.0, "a very long lyric line that exceeds narrow width")]
    wrapped, owners, track_width = disp._build_wrapped(entries, 20)
    assert len(wrapped) > 2
    assert owners[0] == 0
    assert 1 in owners
    assert track_width <= 15


def test_align_lines():
    lines = ["ab", "abcd"]
    assert disp._align_lines(lines, 4, 1) == lines
    assert disp._align_lines(lines, 4, 0) == [" ab ", "abcd"]
    assert disp._align_lines(lines, 4, 2) == [" ab", "abcd"]
