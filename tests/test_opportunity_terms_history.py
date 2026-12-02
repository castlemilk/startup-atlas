"""Tests for the programme terms history / change detection (#86).

The catalogue keeps only current terms, so the history file is the
only dated record of what an opportunity's terms were. These tests
pin the append-only contract (history is never overwritten), the
checked-date dating rule, and the terms-change alert that triggers
re-review.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import opportunity_terms_history as oth  # noqa: E402


def _opp(**overrides):
    opp = {
        'id': 'example-programme',
        'name': 'Example Programme',
        'org': 'Example Org',
        'kind': 'Founder programmes',
        'access': 'Direct',
        'scope': ['AU'],
        'value': 'Up to US$10,000',
        'summary': 'A programme.',
        'eligibility': 'Australian founders.',
        'limits': 'One award per company.',
        'url': 'https://example.com/programme',
        'status': 'Apply directly',
        'checked': '2026-11-20',
        'extra': [],
        'facts': {},
        'status_controlled': 'Apply / verify',
        'deadline': None,
    }
    opp.update(overrides)
    return opp


def _catalogue(*opps):
    return {'updated': '2026-11-20', 'opportunities': list(opps)}


class BuildHistoryTests(unittest.TestCase):
    def test_first_build_records_one_version_per_opportunity(self):
        history = oth.build_history(_catalogue(_opp()))
        entry = history['opportunities']['example-programme']
        self.assertEqual(entry['name'], 'Example Programme')
        self.assertEqual(len(entry['versions']), 1)
        version = entry['versions'][0]
        self.assertEqual(version['recorded_on'], '2026-11-20')
        self.assertEqual(version['terms']['value'], 'Up to US$10,000')
        self.assertEqual(history['updated'], '2026-11-20')

    def test_version_is_dated_by_checked_not_by_a_run_date(self):
        history = oth.build_history(_catalogue(_opp(checked='2026-10-03')))
        version = history['opportunities']['example-programme']['versions'][0]
        self.assertEqual(version['recorded_on'], '2026-10-03')

    def test_unchanged_terms_add_no_version(self):
        first = oth.build_history(_catalogue(_opp()))
        second = oth.build_history(_catalogue(_opp()), first)
        versions = second['opportunities']['example-programme']['versions']
        self.assertEqual(len(versions), 1)

    def test_non_terms_change_adds_no_version(self):
        first = oth.build_history(_catalogue(_opp()))
        changed = _opp(summary='A rewritten summary.', url='https://example.com/new')
        second = oth.build_history(_catalogue(changed), first)
        versions = second['opportunities']['example-programme']['versions']
        self.assertEqual(len(versions), 1)

    def test_terms_change_appends_and_preserves_the_old_version(self):
        first = oth.build_history(_catalogue(_opp()))
        changed = _opp(value='Up to US$25,000', checked='2026-12-01')
        second = oth.build_history(_catalogue(changed), first)
        versions = second['opportunities']['example-programme']['versions']
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0], first['opportunities']
                         ['example-programme']['versions'][0])
        self.assertEqual(versions[0]['terms']['value'], 'Up to US$10,000')
        self.assertEqual(versions[1]['terms']['value'], 'Up to US$25,000')
        self.assertEqual(versions[1]['recorded_on'], '2026-12-01')
        self.assertEqual(second['updated'], '2026-12-01')

    def test_removed_opportunity_keeps_its_history(self):
        first = oth.build_history(_catalogue(_opp()))
        second = oth.build_history(_catalogue(), first)
        entry = second['opportunities']['example-programme']
        self.assertEqual(len(entry['versions']), 1)


class DetectChangesTests(unittest.TestCase):
    def test_current_history_reports_no_changes(self):
        catalogue = _catalogue(_opp())
        history = oth.build_history(catalogue)
        self.assertEqual(oth.detect_changes(catalogue, history), [])

    def test_terms_change_is_reported_with_the_changed_fields(self):
        history = oth.build_history(_catalogue(_opp()))
        changed = _catalogue(_opp(limits='Two awards per company.',
                                   deadline='2027-03-31'))
        changes = oth.detect_changes(changed, history)
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]['id'], 'example-programme')
        self.assertEqual(changes[0]['fields'], ['deadline', 'limits'])
        self.assertFalse(changes[0]['unrecorded'])

    def test_non_terms_change_is_not_an_alert(self):
        history = oth.build_history(_catalogue(_opp()))
        changed = _catalogue(_opp(summary='New summary.', checked='2026-12-01'))
        self.assertEqual(oth.detect_changes(changed, history), [])

    def test_opportunity_without_a_recorded_version_is_flagged(self):
        changes = oth.detect_changes(_catalogue(_opp()), None)
        self.assertEqual(len(changes), 1)
        self.assertTrue(changes[0]['unrecorded'])
        self.assertEqual(changes[0]['fields'], [])


class CommittedHistoryTests(unittest.TestCase):
    def test_committed_history_matches_builder_output(self):
        catalogue = json.loads((ROOT / 'data' / 'catalogue.json')
                               .read_text(encoding='utf-8'))
        committed = json.loads(
            (ROOT / 'data' / 'opportunity-terms-history.json')
            .read_text(encoding='utf-8'))
        rebuilt = oth.build_history(catalogue, copy.deepcopy(committed))
        self.assertEqual(rebuilt, committed)

    def test_committed_history_covers_every_catalogue_opportunity(self):
        catalogue = json.loads((ROOT / 'data' / 'catalogue.json')
                               .read_text(encoding='utf-8'))
        committed = json.loads(
            (ROOT / 'data' / 'opportunity-terms-history.json')
            .read_text(encoding='utf-8'))
        self.assertEqual(oth.detect_changes(catalogue, committed), [])
        self.assertEqual(
            sorted(committed['opportunities']),
            sorted(opp['id'] for opp in catalogue['opportunities']))


if __name__ == '__main__':
    unittest.main()
