"""Symbolic analysis of a MusicXML export: exact notes instead of audio estimates.

Reports tempo and key markings, where sound starts, a chord per measure with
Roman numerals, where the tonal centre moves, and two modal tests: natural 4
vs #4 against --key (the Lydian test) and, when --alt-key is given, b6 vs 6
against it (the Dorian-vs-Aeolian test). Tempo and key come from the score
unless --bpm / --key say otherwise; see xml_common.py.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from music21 import converter, harmony, key, note, pitch, roman, stream, chord as m21chord

import paths
import xml_common
from analysis_common import PITCHES, banner

_parser = argparse.ArgumentParser(description=__doc__)
paths.add_args(_parser, xml=True, needs_out=False)
xml_common.add_args(_parser)
_args = _parser.parse_args()
XML = paths.require(_args.xml, "MUSIC_XML")


# ---------------- Load ----------------
banner("FILE METADATA")
score = converter.parse(str(XML))
BPM, _bpm_src = xml_common.score_bpm(score, _args.bpm)
KEY, _key_src = xml_common.score_key(score, _args.key)
ALT_KEY = xml_common.parse_key(_args.alt_key) if _args.alt_key else None
timing = xml_common.Timing(BPM, xml_common.bar_quarters(score), _args.start_bar)
print(f"settings    : {xml_common.describe(BPM, _bpm_src, KEY, _key_src, timing)}")
print(f"title       : {score.metadata.title if score.metadata else '(none)'}")
print(f"parts       : {len(score.parts)}")
for i, p in enumerate(score.parts):
    print(f"  part {i}: {p.partName!r}")
    print(f"    measures: {len(p.getElementsByClass('Measure'))}")

# Time / key signatures.
ts_list = list(score.recurse().getElementsByClass("TimeSignature"))
ks_list = list(score.recurse().getElementsByClass("KeySignature"))
print(f"time sigs   : {[str(t) for t in ts_list[:5]]}{' ...' if len(ts_list)>5 else ''}")
print(f"key sigs    : {[str(k) for k in ks_list[:5]]}{' ...' if len(ks_list)>5 else ''}")

# Tempo markings.
tempos = list(score.recurse().getElementsByClass("MetronomeMark"))
print(f"tempo marks : {tempos}")

# Total length in quarter notes.
total_ql = score.highestTime
print(f"length      : {total_ql} quarter-notes  =  {total_ql/timing.quarters_per_bar:.1f} bars")
print(f"at {BPM:g} BPM, that's {total_ql * 60 / BPM:.2f} seconds of music")

# ---------------- First-note-onset per measure to find empty leading bars ----
banner("WHEN DOES SOUND ACTUALLY START?")
part0 = score.parts[0]
first_sounding_measure = None
for m in part0.getElementsByClass("Measure"):
    # 'notes' excludes rests; if anything is here, measure has content.
    if any(True for _ in m.recurse().notes):
        first_sounding_measure = m.number
        break
print(f"first measure with any note: {first_sounding_measure}")
if first_sounding_measure:
    onset_sec = timing.project(first_sounding_measure)
    print(f"that's measure {first_sounding_measure} → ~{onset_sec:.2f}s at {BPM:g} BPM")

# ---------------- Chordify: collapse both staves into one chord-per-beat stream
banner("CHORDIFY (vertical sonority per onset)")
chordified = score.chordify()
chord_events = list(chordified.recurse().getElementsByClass("Chord"))
print(f"chord events: {len(chord_events)}")

# Walk through and pretty-print each chord with: measure, beat, pitches, label.
print("\nFirst 40 chord events:")
print(f"  {'meas':>4}  {'beat':>5}  {'duration':>8}  {'pitches':<25}  {'label':<14}")
for c in chord_events[:40]:
    m = c.measureNumber
    b = c.beat
    d = c.quarterLength
    pitches = " ".join(p.nameWithOctave for p in c.pitches)
    # Try a chord-symbol label using music21's heuristic.
    try:
        cs = harmony.chordSymbolFigureFromChord(c)
    except Exception:
        cs = "?"
    print(f"  {m:>4}  {b:>5.2f}  {d:>8.2f}  {pitches:<25}  {cs:<14}")

# ---------------- Per-measure unique pitch classes -----------------
banner("PER-MEASURE PITCH-CLASS CONTENT (unique pitches, ignoring octave)")


def pcs_in_measure(m):
    pcs = set()
    for n in m.recurse().notes:
        if isinstance(n, note.Note):
            pcs.add(n.pitch.pitchClass)
        elif isinstance(n, m21chord.Chord):
            for p in n.pitches:
                pcs.add(p.pitchClass)
    return pcs


measures = part0.getElementsByClass("Measure")
print(f"  {'meas':>4}  {'seconds':>9}  pitch classes")
for m in measures:
    pcs = pcs_in_measure(m)
    if not pcs:
        continue
    pc_names = " ".join(PITCHES[i] for i in sorted(pcs))
    sec_start = timing.project(m.number)
    print(f"  {m.number:>4}  {sec_start:>9.2f}  {pc_names}")

# ---------------- Roman-numeral analysis per measure, relative to KEY -------
banner(f"ROMAN NUMERAL ANALYSIS (relative to {KEY})")

# Group chords by measure: pick the most-prevalent harmony in each measure.
from collections import defaultdict
chords_per_measure = defaultdict(list)
for c in chord_events:
    chords_per_measure[c.measureNumber].append(c)

def dominant_chord_in_measure(measure_chord_list):
    """Pick the chord that occupies the most time in the measure."""
    by_duration = sorted(measure_chord_list,
                          key=lambda c: c.quarterLength, reverse=True)
    return by_duration[0] if by_duration else None


print(f"  {'meas':>4}  {'sec':>6}  {'pitches':<25}  {'label':<14}  {'roman':<14}")
for m_num in sorted(chords_per_measure.keys()):
    c = dominant_chord_in_measure(chords_per_measure[m_num])
    if c is None or not c.pitches:
        continue
    pcs_str = " ".join(p.name for p in c.pitches[:6])
    try:
        cs = harmony.chordSymbolFigureFromChord(c)
    except Exception:
        cs = "?"
    try:
        rn = roman.romanNumeralFromChord(c, KEY).figure
    except Exception:
        rn = "?"
    sec_start = timing.project(m_num)
    print(f"  {m_num:>4}  {sec_start:>6.2f}  {pcs_str:<25}  {cs:<14}  {rn:<14}")

# ---------------- Tonal-center segmentation -----------------
banner("WHEN DOES THE TONAL CENTER SHIFT?")

# Heuristic: a 4-measure rolling window of chord roots; if the most-common root
# changes, we mark a section boundary. Crude but useful.
roots_per_measure = {}
for m_num, chords in chords_per_measure.items():
    c = dominant_chord_in_measure(chords)
    if c is not None and c.pitches:
        try:
            roots_per_measure[m_num] = c.root().name
        except Exception:
            pass

window = 4
sorted_measures = sorted(roots_per_measure.keys())
current_center = None
for i in range(len(sorted_measures) - window + 1):
    window_meas = sorted_measures[i : i + window]
    window_roots = [roots_per_measure[m] for m in window_meas]
    most_common = Counter(window_roots).most_common(1)[0][0]
    if most_common != current_center:
        sec = timing.project(window_meas[0])
        print(f"  measure {window_meas[0]:>3}  (~{sec:>5.2f}s)  → root center: {most_common}")
        current_center = most_common

# ---------------- Lydian II verification (major chords on scale degree 2) --
_ii_name = KEY.tonic.transpose("M2").name
banner(f"LYDIAN II ({_ii_name} major) APPEARANCES")
ii_major_measures = []
for m_num, chords in chords_per_measure.items():
    for c in chords:
        try:
            if c.root().name == _ii_name and c.quality in ("major", "dominant"):
                ii_major_measures.append((m_num, c.quarterLength, c.pitches))
                break
        except Exception:
            pass

print(f"{_ii_name}-rooted major chords found in {len(ii_major_measures)} measures:")
for m_num, ql, pitches in ii_major_measures[:20]:
    sec = timing.project(m_num)
    pcs_str = " ".join(p.name for p in pitches)
    print(f"  measure {m_num:>3}  (~{sec:>5.2f}s)  duration {ql:.2f}  pitches: {pcs_str}")


def _modal_test(title, k, plain_iv, raised_iv, plain_label, raised_label):
    """Count the plain vs raised form of one scale degree of `k`."""
    plain_pc, raised_pc = xml_common.degree_pcs(k, plain_iv, raised_iv)
    plain_name = PITCHES[plain_pc]
    raised_name = PITCHES[raised_pc]
    banner(f"{title}: {plain_name} vs {raised_name} relative to {k}")
    n_plain, m_plain = xml_common.count_pc(score, plain_pc)
    n_raised, m_raised = xml_common.count_pc(score, raised_pc)
    print(f"{plain_name:<3}({plain_label}) notes : {n_plain}  (in {len(m_plain)} measures)")
    print(f"{raised_name:<3}({raised_label}) notes : {n_raised}  (in {len(m_raised)} measures)")
    print(f"{raised_name} / {plain_name} ratio : {n_raised / max(n_plain, 1):.2f}")
    print(f"{plain_name} measures : {sorted(m_plain)[:30]}")
    print(f"{raised_name} measures : {sorted(m_raised)[:30]}")


# The Lydian test: natural 4 vs #4 of the reference key.
_modal_test("LYDIAN #4 TEST", KEY, "P4", "A4", "4", "#4")

# The Dorian-vs-Aeolian test needs a minor key to measure against.
if ALT_KEY is not None:
    _modal_test("DORIAN vs AEOLIAN TEST", ALT_KEY, "m6", "M6", "b6", "6")
else:
    print("\n(pass --alt-key, e.g. \"C# minor\", for the Dorian-vs-Aeolian test)")

print("\nDONE")
