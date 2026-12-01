"""Analyze a guitars-only MusicXML: melodic content and the modal questions,
   section by section.

Sections come from --sections (e.g. "intro:1-16,verse:17-32"); without it the
score is cut into 16-bar blocks. The modal tests are natural 4 vs #4 of --key
and, with --alt-key, b6 vs 6 of that key. Tempo and key come from the score
unless --bpm / --key say otherwise; see xml_common.py.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from music21 import converter

import paths
import xml_common
from analysis_common import PITCHES, banner_with_width

banner = banner_with_width(70)

_parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
paths.add_args(_parser, guitars=True, needs_out=False)
xml_common.add_args(_parser)
_parser.add_argument(
    "--sections", default=None, metavar="NAME:START-END,...",
    help='Named bar ranges, e.g. "intro:1-16,bridge:33-48" (default: 16-bar blocks)',
)
_args = _parser.parse_args()
XML = paths.require(_args.guitars_xml, "MUSIC_GUITARS_XML")


def parse_sections(text: str) -> list[tuple[str, int, int]]:
    out = []
    for item in text.split(","):
        name, _, rng = item.rpartition(":")
        lo, _, hi = rng.partition("-")
        out.append((name.strip() or f"m{lo}-{hi}", int(lo), int(hi or lo)))
    return out


score = converter.parse(str(XML))
BPM, _bpm_src = xml_common.score_bpm(score, _args.bpm)
KEY, _key_src = xml_common.score_key(score, _args.key)
ALT_KEY = xml_common.parse_key(_args.alt_key) if _args.alt_key else None
timing = xml_common.Timing(BPM, xml_common.bar_quarters(score), _args.start_bar)
print(f"settings: {xml_common.describe(BPM, _bpm_src, KEY, _key_src, timing)}")

print(f"parts: {len(score.parts)}")
last_bar = 0
for i, p in enumerate(score.parts):
    n_meas = len(p.getElementsByClass('Measure'))
    instr = p.partName or (p.getInstrument().instrumentName if p.getInstrument() else "(unnamed)")
    first = last = None
    for m in p.getElementsByClass('Measure'):
        last_bar = max(last_bar, m.number)
        if any(True for _ in m.recurse().notes):
            if first is None: first = m.number
            last = m.number
    print(f"  part {i} ({instr!r}): {n_meas} measures, sounds m{first}-{last}")

if _args.sections:
    SECTIONS = parse_sections(_args.sections)
else:
    SECTIONS = [(f"bars {lo}-{min(lo + 15, last_bar)}", lo, min(lo + 15, last_bar))
                for lo in range(1, last_bar + 1, 16)]

# Pitch classes worth flagging in the histograms, and what each one means.
four_pc, sharp4_pc = xml_common.degree_pcs(KEY, "P4", "A4")
FLAGS = {four_pc: f"natural 4 of {KEY}", sharp4_pc: f"#4 of {KEY} (Lydian)"}
TESTS = [(f"{PITCHES[four_pc]} (4)", four_pc), (f"{PITCHES[sharp4_pc]} (#4)", sharp4_pc)]
if ALT_KEY is not None:
    b6_pc, six_pc = xml_common.degree_pcs(ALT_KEY, "m6", "M6")
    FLAGS[b6_pc] = f"b6 of {ALT_KEY} (Aeolian)"
    FLAGS[six_pc] = f"6 of {ALT_KEY} (Dorian)"
    TESTS += [(f"{PITCHES[b6_pc]} (b6)", b6_pc), (f"{PITCHES[six_pc]} (6)", six_pc)]

banner("PITCH-CLASS HISTOGRAM PER GUITAR PART, PER SECTION")


def pcs_for_part(part, m_low, m_high):
    out = []
    for m in part.getElementsByClass("Measure"):
        if not (m_low <= m.number <= m_high):
            continue
        for n in m.recurse().notes:
            for p in xml_common.pitches_of(n):
                out.append(p.pitchClass)
    return out


for p_idx, part in enumerate(score.parts):
    print(f"\n--- Guitar part {p_idx + 1} ---")
    for sect_name, m0, m1 in SECTIONS:
        pcs = pcs_for_part(part, m0, m1)
        if not pcs:
            continue
        cnt = Counter(pcs)
        total = sum(cnt.values())
        print(f"\n  {sect_name}  (m{m0}-{m1}, bounce {timing.bounce(m0):.1f}-{timing.bounce(m1+1):.1f}s):")
        ordered = sorted(cnt.items(), key=lambda kv: -kv[1])
        for pc, n in ordered:
            pct = 100*n/total
            bar = "█"*int(pct*0.6)
            flag = f"  ← {FLAGS[pc]}" if pc in FLAGS else ""
            print(f"    {PITCHES[pc]:>2}  {n:>4}  {pct:>5.1f}%  {bar}{flag}")

banner("THE MODAL TESTS — across all guitar parts combined")

pcs_by_measure = defaultdict(list)
for part in score.parts:
    for m in part.getElementsByClass("Measure"):
        for n in m.recurse().notes:
            for p in xml_common.pitches_of(n):
                pcs_by_measure[m.number].append(p.pitchClass)


def count(m_low, m_high, pc):
    total = 0
    measures = set()
    for m_num in range(m_low, m_high+1):
        hits = pcs_by_measure.get(m_num, []).count(pc)
        if hits:
            total += hits
            measures.add(m_num)
    return total, sorted(measures)


for sect_name, m0, m1 in SECTIONS:
    if m1 < timing.start_bar: continue  # before the bounce starts
    print(f"\n{sect_name}  (m{m0}-{m1}):")
    for label, pc in TESTS:
        c, ms = count(m0, m1, pc)
        ms_str = ", ".join(f"m{m}" for m in ms[:10])
        if len(ms) > 10: ms_str += f", … (+{len(ms)-10} more)"
        print(f"  {label:<12}  count {c:>4}  in {len(ms)} measures   [{ms_str}]")

if SECTIONS:
    p_name, p_lo, p_hi = SECTIONS[-1]
    banner(f"MELODIC PROFILE OF '{p_name}' (m{p_lo}-{p_hi}) — what's the lead actually playing?")
    # Most-common pitches with octave info, to see what register the guitar is in
    pitch_oct_count = Counter()
    for part in score.parts:
        for m in part.getElementsByClass("Measure"):
            if not (p_lo <= m.number <= p_hi): continue
            for n in m.recurse().notes:
                for p in xml_common.pitches_of(n):
                    pitch_oct_count[p.nameWithOctave] += 1
    print(f"Top 20 pitches (name+octave) in m{p_lo}-{p_hi} across all guitar parts:")
    for nm, c in pitch_oct_count.most_common(20):
        print(f"  {nm:<6}  {c:>4}")

banner("STARTING NOTES OF EACH SECTION")
for p_idx, part in enumerate(score.parts):
    for sect_name, tgt, _ in SECTIONS:
        m = next((mm for mm in part.getElementsByClass("Measure") if mm.number == tgt), None)
        if m is None: continue
        notes_seq = []
        for n in m.recurse().notes:
            notes_seq.extend(p.nameWithOctave for p in xml_common.pitches_of(n))
            if len(notes_seq) >= 12: break
        if notes_seq:
            print(f"  part {p_idx+1} m{tgt} ({sect_name}): {' '.join(notes_seq[:12])}")
