#!/usr/bin/env python3
"""Assign every accepted paper to one of the two poster sessions.

Inputs (all private, never committed):
  * the Google Form export of poster-session preferences (xlsx)
  * _data/accepted_papers.yml (public list written by export_openreview.py)
  * openreview/mathai_triage_output/mathai_submission_fields.csv (authors, primary track)

Rules, in priority order:
  1. Hard constraints ("Cannot attend morning/afternoon") are always honoured.
  2. Stated session preferences are honoured.
  3. Remaining papers (no preference, or no response) balance the two sessions,
     keep papers that share an author in different sessions where possible, and
     keep the primary-track mix similar.

Usage: python _scripts/assign_poster_sessions.py [--force]

Outputs:
  * _data/poster_sessions.yml: public, paper number -> session (1 or 2) only
  * openreview/poster_sessions/assignment_audit.csv: private audit with reasons
"""
import argparse
import ast
import csv
import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MORNING, AFTERNOON = 1, 2


def norm(text):
    return re.sub(r'[^a-z0-9]+', ' ', str(text).lower()).strip()


def similarity(a, b):
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def resolve_paper(row, accepted):
    """Return the accepted paper number a form row refers to, fixing mistyped IDs by title."""
    pid, title = int(row['Paper ID']), row['Paper title']
    if pid in accepted and similarity(title, accepted[pid]['title']) >= 0.6:
        return pid, None
    best = max(accepted.values(), key=lambda p: similarity(title, p['title']))
    score = similarity(title, best['title'])
    if score < 0.9:
        raise ValueError(f'Cannot match form row (ID {pid}, "{title}") to an accepted paper.')
    return best['number'], f'form said ID {pid}; title matches #{best["number"]}'


def author_keys(raw):
    keys = set()
    for chunk in str(raw).split('; '):
        try:
            entry = ast.literal_eval(chunk)
        except (ValueError, SyntaxError):
            continue
        if entry.get('username'):
            keys.add(entry['username'])
        if entry.get('fullname'):
            keys.add('name:' + norm(entry['fullname']))
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--responses', type=Path,
                        default=ROOT / 'MATH-AI 2026 Poster Session Preferences (Responses).xlsx')
    parser.add_argument('--fields', type=Path,
                        default=ROOT / 'openreview/mathai_triage_output/mathai_submission_fields.csv')
    parser.add_argument('--soft-afternoon', type=int, nargs='*', default=[67],
                        help='Papers without a form response that should lean afternoon, '
                             'based on other correspondence with their authors.')
    parser.add_argument('--force', action='store_true',
                        help='Overwrite an existing _data/poster_sessions.yml. Once assignments are '
                             'published and emailed, edit that file by hand instead of re-solving.')
    args = parser.parse_args()
    if (ROOT / '_data/poster_sessions.yml').exists() and not args.force:
        raise SystemExit('_data/poster_sessions.yml already exists; re-solving may move published papers. '
                         'Pass --force to overwrite.')

    accepted = {p['number']: p for p in json.loads((ROOT / '_data/accepted_papers.yml').read_text())}

    # --- Form responses: fix IDs, keep the latest response per paper. ---
    responses = pd.read_excel(args.responses).sort_values('Timestamp')
    latest, notes = {}, defaultdict(list)
    for _, row in responses.iterrows():
        number, fix = resolve_paper(row, accepted)
        if fix:
            notes[number].append(fix)
        if number in latest and 'duplicate response; latest kept' not in notes[number]:
            notes[number].append('duplicate response; latest kept')
        latest[number] = row

    fixed, reason = {}, {}
    for number, row in latest.items():
        hard = str(row['Hard scheduling constraints'])
        pref = str(row['Preferred poster session'])
        wanted = MORNING if pref.startswith('Morning') else AFTERNOON if pref.startswith('Afternoon') else None
        if 'Cannot attend morning' in hard:
            forced = AFTERNOON
        elif 'Cannot attend afternoon' in hard:
            forced = MORNING
        else:
            forced = None
        if forced and wanted and forced != wanted:
            raise ValueError(f'Paper {number}: hard constraint contradicts stated preference.')
        if forced:
            fixed[number], reason[number] = forced, 'hard constraint'
        elif wanted:
            fixed[number], reason[number] = wanted, 'stated preference'

    # --- Flexible papers: balance sessions, split shared authors, even out tracks. ---
    fields = pd.read_csv(args.fields).set_index('paper_number')
    authors = {n: author_keys(fields.at[n, 'authors']) if n in fields.index else set() for n in accepted}
    track = {n: fields.at[n, 'primary_track'] if n in fields.index else 'unknown' for n in accepted}
    shares = {n: {m for m in accepted if m != n and authors[n] & authors[m]} for n in accepted}

    flexible = sorted(n for n in accepted if n not in fixed)
    lean = {n: AFTERNOON for n in args.soft_afternoon if n in flexible}
    session = dict(fixed)

    def cost(assign):
        sizes = Counter(assign.values())
        balance = abs(sizes[MORNING] - sizes[AFTERNOON])
        clashes = sum(1 for n in assign for m in shares[n] if m in assign and m > n and assign[n] == assign[m])
        per_track = defaultdict(Counter)
        for n, s in assign.items():
            per_track[track[n]][s] += 1
        track_skew = sum(abs(c[MORNING] - c[AFTERNOON]) for c in per_track.values())
        leaning = sum(1 for n, s in lean.items() if assign.get(n) != s)
        return 100 * max(0, balance - 1) + 10 * clashes + 3 * leaning + track_skew

    # Deterministic greedy start, then single-flip / pairwise-swap local search.
    for n in flexible:
        session[n] = min((MORNING, AFTERNOON), key=lambda s: (cost({**session, n: s}), s))
    improved = True
    while improved:
        improved = False
        current = cost(session)
        for n in flexible:
            flipped = {**session, n: 3 - session[n]}
            if cost(flipped) < current:
                session, current, improved = flipped, cost(flipped), True
        for i, a in enumerate(flexible):
            for b in flexible[i + 1:]:
                if session[a] != session[b]:
                    swapped = {**session, a: session[b], b: session[a]}
                    if cost(swapped) < current:
                        session, current, improved = swapped, cost(swapped), True
    for n in flexible:
        reason[n] = 'no preference' if n in latest else 'no form response'

    # --- Outputs. ---
    assert set(session) == set(accepted)
    out = {str(n): session[n] for n in sorted(session)}
    # JSON is valid YAML; this matches the other generated files in _data.
    (ROOT / '_data/poster_sessions.yml').write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')

    audit_dir = ROOT / 'openreview/poster_sessions'
    audit_dir.mkdir(parents=True, exist_ok=True)
    with (audit_dir / 'assignment_audit.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['paper_number', 'session', 'reason', 'stated_preference', 'hard_constraint',
                         'in_person_confirmed', 'contact_email', 'primary_track', 'shares_authors_with', 'notes', 'title'])
        for n in sorted(session):
            row = latest.get(n)
            writer.writerow([
                n, session[n], reason[n],
                '' if row is None else row['Preferred poster session'],
                '' if row is None or pd.isna(row['Hard scheduling constraints']) else row['Hard scheduling constraints'],
                '' if row is None else str(row['In-person attendance confirmation']).startswith('Yes'),
                '' if row is None else row['Contact author email'],
                track[n], ' '.join(str(m) for m in sorted(shares[n])), '; '.join(notes[n]), accepted[n]['title']])

    sizes = Counter(session.values())
    print(f'{len(accepted)} accepted papers; {len(latest)} with a form response; {len(flexible)} flexible.')
    print(f'Session 1 (morning): {sizes[MORNING]}   Session 2 (afternoon): {sizes[AFTERNOON]}')
    print('Reasons:', dict(Counter(reason.values())))
    for n, msgs in sorted(notes.items()):
        if msgs:
            print(f'  #{n}: ' + '; '.join(msgs))
    clashes = sorted((n, m) for n in session for m in shares[n] if m > n and session[n] == session[m])
    print('Same-session papers sharing an author:', clashes or 'none')
    for n, m in clashes:
        print(f'  #{n} ({reason[n]}) & #{m} ({reason[m]})')
    per_track = defaultdict(Counter)
    for n, s in session.items():
        per_track[track[n]][s] += 1
    for t, c in sorted(per_track.items()):
        print(f'  {t}: S1={c[MORNING]} S2={c[AFTERNOON]}')
    print(f'Private audit: {audit_dir / "assignment_audit.csv"}')


if __name__ == '__main__':
    main()
