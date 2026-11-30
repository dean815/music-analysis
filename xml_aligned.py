"""Aligned chord chart: maps every measure to project time AND bounce time.

"Bounce time" is time in your exported audio, which may start partway into the
project: pass --start-bar for the bar it starts on. Tempo and key come from the
score unless --bpm / --key say otherwise; see xml_common.py.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from music21 import converter, harmony, roman

import paths
import xml_common
from analysis_common import PITCHES, banner_with_width

banner = banner_with_width(70)

_parser = argparse.ArgumentParser(description=__doc__)
paths.add_args(_parser, xml=True, needs_out=False)
xml_common.add_args(_parser)
_parser.add_argument(
    "--focus", default=None, metavar="START-END",
    help="Also list every chord event in this bar range, e.g. 17-31",
)
_args = _parser.parse_args()
XML = paths.require(_args.xml, "MUSIC_XML")

score = converter.parse(str(XML))
BPM, _bpm_src = xml_common.score_bpm(score, _args.bpm)
KEY, _key_src = xml_common.score_key(score, _args.key)
ALT_KEY = xml_common.parse_key(_args.alt_key) if _args.alt_key else None
timing = xml_common.Timing(BPM, xml_common.bar_quarters(score), _args.start_bar)

n_bars = len(score.parts[0].getElementsByClass("Measure")) if score.parts else 0
print(f"Score: {n_bars} bars / {score.highestTime * 60 / BPM:.2f}s.")
print(f"Settings: {xml_common.describe(BPM, _bpm_src, KEY, _key_src, timing)}")

chordified = score.chordify()
chord_events = list(chordified.recurse().getElementsByClass("Chord"))

# Group by measure and pick longest-duration chord per measure.
by_measure = defaultdict(list)
for c in chord_events:
    by_measure[c.measureNumber].append(c)


def dominant(chs):
    return max(chs, key=lambda c: c.quarterLength) if chs else None


def rn(c, k):
    try:
        return roman.romanNumeralFromChord(c, k).figure
    except Exception:
        return "?"


def symbol(c):
    try:
        return harmony.chordSymbolFigureFromChord(c)
    except Exception:
        return "?"


key_col = f"RN/{KEY.tonicPitchNameWithCase}"
alt_col = f"RN/{ALT_KEY.tonicPitchNameWithCase}" if ALT_KEY else ""
banner("FULL ALIGNED CHORD CHART (per-measure dominant chord)")
print(f"{'meas':>4}  {'proj':>7}  {'bounce':>7}  {'chord-symbol':<14}  {'pitches':<22}  {key_col:<10}  {alt_col:<10}")
print("-" * 86)
for m_num in sorted(by_measure.keys()):
    c = dominant(by_measure[m_num])
    if c is None or not c.pitches:
        continue
    b_t = timing.bounce(m_num)
    b_t_str = f"{b_t:+.2f}" if b_t < 0 else f"{b_t:.2f}"
    pitches = " ".join(p.name for p in c.pitches[:6])
    alt = rn(c, ALT_KEY) if ALT_KEY else ""
    print(f"{m_num:>4}  {timing.project(m_num):>7.2f}  {b_t_str:>7}  {symbol(c):<14}  {pitches:<22}  {rn(c, KEY):<10}  {alt:<10}")

if _args.focus:
    lo, _, hi = _args.focus.partition("-")
    lo, hi = int(lo), int(hi or lo)
    banner(f"FOCUS — every chord event in measures {lo} through {hi}")
    for m_num in range(lo, hi + 1):
        if m_num not in by_measure:
            continue
        print(f"  m{m_num:>2}  (project {timing.project(m_num):.2f}s = bounce {timing.bounce(m_num):+.2f}s):")
        for c in by_measure[m_num][:8]:  # first 8 events in the measure
            pitches = " ".join(p.nameWithOctave for p in c.pitches)
            print(f"    beat {c.beat:>4.2f}  dur {c.quarterLength:.2f}  {pitches:<28}  {symbol(c)}")


def first_hits(pc):
    """Each measure holding pitch class `pc`, with the first such pitch in it."""
    seen = {}
    for n in score.recurse().notes:
        for p in xml_common.pitches_of(n):
            if p.pitchClass == pc and n.measureNumber not in seen:
                seen[n.measureNumber] = p.nameWithOctave
    return seen


# Natural 4 of the reference key: in a Lydian reading these are the borrowed-chord moments.
four_pc, = xml_common.degree_pcs(KEY, "P4")
banner(f"NATURAL-4 ({PITCHES[four_pc]}) OCCURRENCES relative to {KEY} — borrowed-chord moments")
hits = first_hits(four_pc)
total, _ = xml_common.count_pc(score, four_pc)
print(f"Total {PITCHES[four_pc]} events: {total}")
for m_num in sorted(hits):
    print(f"  m{m_num:>3}  project {timing.project(m_num):6.2f}s  bounce {timing.bounce(m_num):+6.2f}s  {hits[m_num]}")

if ALT_KEY is not None:
    b6_pc, six_pc = xml_common.degree_pcs(ALT_KEY, "m6", "M6")
    banner(f"{PITCHES[b6_pc]} vs {PITCHES[six_pc]} relative to {ALT_KEY} — Dorian commitment")
    n_b6, m_b6 = xml_common.count_pc(score, b6_pc)
    n_six, m_six = xml_common.count_pc(score, six_pc)
    print(f"{PITCHES[b6_pc]} (b6): {n_b6} events in measures {sorted(m_b6)}")
    print(f"{PITCHES[six_pc]} (6):  {n_six} events in measures {sorted(m_six)}")
    print(f"  → {PITCHES[six_pc]} measures in bounce time: ", end="")
    for m in sorted(m_six):
        print(f"{timing.bounce(m):.1f}s ", end="")
    print()
