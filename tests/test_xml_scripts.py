"""The MusicXML scripts read tempo and key from the score, not from constants.

They began as a study of one song at 135 BPM in D major, with those values in
the code. These run each script on a small generated score in G major at 100
BPM and check the score's values come through, and that the flags still
reproduce the original study's settings.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from music21 import chord, key, meter, stream, tempo

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = [("xml_analyze.py", "--xml"), ("xml_aligned.py", "--xml"), ("xml_guitars.py", "--guitars-xml")]


@pytest.fixture(scope="module")
def score_path(tmp_path_factory) -> Path:
    """Two parts, 8 bars of 4/4, G major, 100 BPM; uses both C (4) and C# (#4)."""
    s = stream.Score()
    progression = [["G3", "B3", "D4"], ["C4", "E4", "G4"], ["D4", "F#4", "A4"], ["A3", "C#4", "E4"]] * 2
    for part_no in range(2):
        part = stream.Part()
        part.partName = f"Guitar {part_no + 1}"
        for i, pitches in enumerate(progression, start=1):
            m = stream.Measure(number=i)
            if i == 1:
                m.append(meter.TimeSignature("4/4"))
                m.append(key.KeySignature(1))
                if part_no == 0:
                    m.append(tempo.MetronomeMark(number=100))
            m.append(chord.Chord(pitches, quarterLength=4))
            part.append(m)
        s.append(part)
    path = tmp_path_factory.mktemp("xml") / "fixture.musicxml"
    s.write("musicxml", fp=str(path))
    return path


def run(script: str, *args: str) -> str:
    result = subprocess.run(
        [sys.executable, script, *args], cwd=REPO, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("script,flag", SCRIPTS)
def test_reads_tempo_and_key_from_score(score_path, script, flag):
    out = run(script, flag, str(score_path))
    assert "100 BPM (score)" in out
    assert "G major (score)" in out
    assert "135" not in out
    assert "D major" not in out


@pytest.mark.parametrize("script,flag", SCRIPTS)
def test_flags_override_the_score(score_path, script, flag):
    out = run(script, flag, str(score_path),
              "--bpm", "135", "--key", "D major", "--alt-key", "C# minor", "--start-bar", "3")
    assert "135 BPM (flag)" in out
    assert "D major (flag)" in out
    assert "bounce starts bar 3" in out


def test_lydian_test_counts_relative_to_key(score_path):
    # In G major, the 4 is C and the #4 is C#: one chord of each per bar pair, both parts.
    out = run("xml_analyze.py", "--xml", str(score_path))
    assert "C vs C# relative to G major" in out
    assert "C  (4) notes : 4" in out
    assert "C# (#4) notes : 4" in out
