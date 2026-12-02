#!/usr/bin/env python3
"""Dated terms history and terms-change detection for programmes (#86).

The catalogue (``data/catalogue.json``) carries only the current terms
of each opportunity: status, deadline, value, eligibility, limits,
scope, access route and the structured facts. When a source re-check
updates those fields the previous terms are overwritten, so there is
no dated history to inspect or reconcile, and nothing alerts when the
terms — as opposed to any other field — change.

This module keeps that history in ``data/opportunity-terms-history.json``:

- Each opportunity has an append-only list of versions. A version is
  recorded when the terms hash differs from the latest recorded
  version; identical terms never add a version, and an existing
  version is never edited or removed by the builder.
- A version is dated by the opportunity's own ``checked`` date — the
  date its terms were last verified against the source — never by a
  later run date, so a backfill cannot fabricate a fresher version.
- ``detect_changes`` compares the live catalogue against the recorded
  history and reports, per opportunity, which terms fields changed.
  That report is the re-review alert: a terms change means the new
  terms must be re-reviewed before the history is advanced.

Run: ``python3 scripts/opportunity_terms_history.py`` — appends any
new versions and rewrites the history file deterministically.
``python3 scripts/opportunity_terms_history.py --check`` — prints the
terms-change alert and exits 1 when unrecorded terms changes (or
opportunities with no recorded version) exist; exits 0 when the
history is current. ``--check`` never writes.
"""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
CATALOGUE = DATA / 'catalogue.json'
HISTORY = DATA / 'opportunity-terms-history.json'

# The fields that constitute an opportunity's terms: what a founder
# relies on when deciding whether and how to apply. Name/org/url and
# the summary are identity/description, not terms; ``checked`` is the
# verification stamp that dates a version, not a term itself.
TERMS_FIELDS = (
    'status',
    'status_controlled',
    'deadline',
    'value',
    'eligibility',
    'limits',
    'scope',
    'access',
    'facts',
    'extra',
)


def terms_of(opportunity):
    """Return the terms view of one catalogue opportunity."""
    return {field: opportunity.get(field) for field in TERMS_FIELDS}


def terms_hash(terms):
    """Stable hash of a terms view (key order and spacing normalised)."""
    canonical = json.dumps(terms, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def new_version(opportunity):
    terms = terms_of(opportunity)
    return {
        'recorded_on': opportunity.get('checked'),
        'terms_hash': terms_hash(terms),
        'terms': terms,
    }


def build_history(catalogue, existing=None):
    """Return the history document with any new versions appended.

    ``existing`` is the previously committed history (or ``None``).
    Versions already recorded are carried through untouched; a new
    version is appended only for an opportunity whose current terms
    hash differs from its latest recorded version (or which has no
    recorded version yet). Opportunities no longer in the catalogue
    keep their recorded history — removal is not a terms change and
    history is never overwritten.
    """
    prior = {}
    if existing:
        prior = {
            entry_id: [dict(version) for version in entry.get('versions', [])]
            for entry_id, entry in existing.get('opportunities', {}).items()
        }
    opportunities = {}
    for opportunity in catalogue.get('opportunities', []):
        entry_id = opportunity['id']
        versions = prior.pop(entry_id, [])
        version = new_version(opportunity)
        if not versions or versions[-1]['terms_hash'] != version['terms_hash']:
            versions.append(version)
        opportunities[entry_id] = {
            'name': opportunity.get('name'),
            'versions': versions,
        }
    for entry_id, versions in prior.items():
        opportunities[entry_id] = {'name': None, 'versions': versions}
    recorded = [
        version['recorded_on']
        for entry in opportunities.values()
        for version in entry['versions']
        if version.get('recorded_on')
    ]
    return {
        'version': 1,
        'source': 'data/catalogue.json opportunity terms (see '
                  'scripts/opportunity_terms_history.py)',
        'updated': max(recorded) if recorded else None,
        'opportunities': dict(sorted(opportunities.items())),
    }


def detect_changes(catalogue, history):
    """Compare live terms against recorded history.

    Returns a list of ``{'id', 'name', 'fields', 'unrecorded'}``
    entries, one per opportunity whose current terms are not the
    latest recorded version. ``fields`` names the terms fields that
    differ (empty when the opportunity has no recorded version at
    all, flagged by ``unrecorded``). Sorted by id; an empty list
    means the history is current.
    """
    recorded = (history or {}).get('opportunities', {})
    changes = []
    for opportunity in catalogue.get('opportunities', []):
        entry = recorded.get(opportunity['id'])
        current = terms_of(opportunity)
        if not entry or not entry.get('versions'):
            changes.append({
                'id': opportunity['id'],
                'name': opportunity.get('name'),
                'fields': [],
                'unrecorded': True,
            })
            continue
        latest = entry['versions'][-1]
        if latest['terms_hash'] == terms_hash(current):
            continue
        previous = latest.get('terms', {})
        fields = [
            field for field in TERMS_FIELDS
            if previous.get(field) != current.get(field)
        ]
        changes.append({
            'id': opportunity['id'],
            'name': opportunity.get('name'),
            'fields': fields,
            'unrecorded': False,
        })
    return sorted(changes, key=lambda change: change['id'])


def load_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true',
                        help='report unrecorded terms changes and exit 1 '
                             'if any exist; never writes')
    parser.add_argument('--catalogue', type=Path, default=CATALOGUE)
    parser.add_argument('--history', type=Path, default=HISTORY)
    args = parser.parse_args(argv)

    catalogue = load_json(args.catalogue)
    existing = load_json(args.history) if args.history.exists() else None

    if args.check:
        changes = detect_changes(catalogue, existing)
        if not changes:
            print('opportunity terms: history is current — no '
                  'unrecorded terms changes.')
            return 0
        print('TERMS CHANGE ALERT — re-review required before the '
              'history is advanced:')
        for change in changes:
            if change['unrecorded']:
                detail = 'no recorded version'
            else:
                detail = 'changed fields: ' + ', '.join(change['fields'])
            print(f"  {change['id']} ({change['name']}): {detail}")
        return 1

    history = build_history(catalogue, existing)
    args.history.write_text(
        json.dumps(history, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8')
    versions = sum(len(entry['versions'])
                   for entry in history['opportunities'].values())
    print(f"Wrote {args.history}: {len(history['opportunities'])} "
          f"opportunities, {versions} recorded terms versions.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
