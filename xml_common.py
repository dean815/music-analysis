"""Shared settings for the MusicXML scripts: tempo, key, meter and bar timing.

The XML scripts began as a study of one song, with its tempo (135 BPM), keys
(D major / C# minor) and bounce offset (bar 17) written into the code. They now
read each of those from the score, and every one can be overridden on the
command line:

    --bpm 135 --key "D major" --alt-key "C# minor" --start-bar 17

reproduces the original study.
"""
from __future__ import annotations

import argparse
import sys

from music21 import chord as m21chord
from music21 import key as m21key
from music21 import note

DEFAULT_BPM = 120.0


def add_args(parser: argparse.ArgumentParser) -> None:
    """Attach --bpm, --key, --alt-key and --start-bar."""
    parser.add_argument(
        "--bpm", type=float, default=None,
        help="Tempo in BPM (default: the score's first tempo marking, else 120)",
    )
    parser.add_argument(
        "--key", default=None,
        help='Reference key for Roman numerals and the Lydian test, e.g. "D major" '
             "(default: the score's own key, as music21 estimates it)",
    )
    parser.add_argument(
        "--alt-key", dest="alt_key", default=None,
        help='Optional second key, e.g. "C# minor": adds a second Roman-numeral column '
             "and the Dorian-vs-Aeolian test relative to it",
    )
    parser.add_argument(
        "--start-bar", dest="start_bar", type=int, default=1,
        help="Bar where your audio bounce starts, so times can be shown relative to "
             "the bounce as well as the project (default: 1)",
    )


def parse_key(text: str) -> m21key.Key:
    """'D major', 'C# minor', 'Bb' -> music21 Key. Exits with a clear message on junk."""
    parts = text.split()
    tonic = parts[0]
    mode = parts[1].lower() if len(parts) > 1 else "major"
    if mode not in ("major", "minor"):
        sys.exit(f'error: key mode must be "major" or "minor", got {text!r}')
    try:
        return m21key.Key(tonic, mode)
    except Exception:
        sys.exit(f"error: could not read key {text!r}")


def score_bpm(score, override: float | None) -> tuple[float, str]:
    """Tempo to use and where it came from ('flag', 'score' or 'default')."""
    if override is not None:
        return override, "flag"
    for mm in score.recurse().getElementsByClass("MetronomeMark"):
        bpm = mm.getQuarterBPM()
        if bpm:
            return float(bpm), "score"
    return DEFAULT_BPM, "default"


def score_key(score, override: str | None) -> tuple[m21key.Key, str]:
    """Reference key and where it came from ('flag', 'score' or 'estimated').

    A key signature can't tell major from its relative minor, so a signature
    is read as major; pass --key for a minor-key piece.
    """
    if override:
        return parse_key(override), "flag"
    # A written key signature is the composer's statement; prefer it to a guess.
    for ks in score.recurse().getElementsByClass("KeySignature"):
        if isinstance(ks, m21key.Key):
            return ks, "score"
        return ks.asKey("major"), "score"
    return score.analyze("key"), "estimated"


def bar_quarters(score) -> float:
    """Length of one bar in quarter notes, from the first time signature (4/4 if none)."""
    for ts in score.recurse().getElementsByClass("TimeSignature"):
        return float(ts.barDuration.quarterLength)
    return 4.0


class Timing:
    """Converts bar numbers to seconds, from the project start or the bounce start."""

    def __init__(self, bpm: float, quarters_per_bar: float, start_bar: int = 1):
        self.bpm = bpm
        self.quarters_per_bar = quarters_per_bar
        self.start_bar = start_bar
        self.bounce_offset = self.project(start_bar)

    def project(self, measure_num: int, beat: float = 1.0) -> float:
        return ((measure_num - 1) * self.quarters_per_bar + (beat - 1)) * (60 / self.bpm)

    def bounce(self, measure_num: int, beat: float = 1.0) -> float:
        return self.project(measure_num, beat) - self.bounce_offset


def describe(bpm: float, bpm_src: str, ref_key, key_src: str, timing: Timing) -> str:
    """One line saying which settings are in force, so a wrong guess is visible."""
    line = f"tempo {bpm:g} BPM ({bpm_src})  key {ref_key} ({key_src})"
    if timing.start_bar != 1:
        line += f"  bounce starts bar {timing.start_bar} = {timing.bounce_offset:.2f}s"
    return line


def pitches_of(n) -> list:
    """Pitches of a Note or Chord; [] for anything else."""
    if isinstance(n, note.Note):
        return [n.pitch]
    if isinstance(n, m21chord.Chord):
        return list(n.pitches)
    return []


def degree_pcs(k: m21key.Key, *intervals: str) -> list[int]:
    """Pitch classes at the given intervals above the key's tonic, e.g. ('P4', 'A4')."""
    return [k.tonic.transpose(iv).pitchClass for iv in intervals]


def count_pc(score, pc: int) -> tuple[int, set[int]]:
    """How many notes of pitch class `pc` the score has, and in which measures."""
    total, measures = 0, set()
    for n in score.recurse().notes:
        for p in pitches_of(n):
            if p.pitchClass == pc:
                total += 1
                measures.add(n.measureNumber)
    return total, measures
