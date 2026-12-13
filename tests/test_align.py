import argparse

import oehsync.align as align


def test_choose_anchors_prefers_unique_lines():
    entries = [(0.0, "unique start line"), (10.0, "chorus repeat"),
               (20.0, "chorus repeat"), (30.0, "unique middle line"),
               (40.0, "chorus repeat"), (50.0, "unique final line")]
    idxs = align.choose_anchors(entries)
    assert 1 not in idxs and 2 not in idxs and 4 not in idxs
    assert 0 in idxs and 5 in idxs


def test_piecewise_interpolation(tmp_path):
    src = tmp_path / "in.lrc"
    src.write_text("[00:00.00] a\n[00:50.00] b\n[01:40.00] c\n[03:00.00] d\n",
                   encoding="utf-8")
    out = tmp_path / "out.lrc"
    args = argparse.Namespace(audio="unused.mp3", lrc=str(src),
                              anchors="0:5,100:130,180:230", out=str(out))
    assert align.cmd_piecewise(args) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    # a: before/at first anchor -> +5 offset; c: at last anchor; d: clamped offset
    assert lines[0].startswith("[00:05.00]")
    assert lines[2].startswith("[02:10.00]") or lines[2].startswith("[02:09.")
    assert lines[3].startswith("[03:50.00]") or lines[3].startswith("[03:49.")
