"""Pin the actual missed source clauses without publishing financing terms."""
import json
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from scripts.company_metadata_funding import name_key, reviewed_round_sources, saved_results


CASES = (
    ('Employment Hero', 'employment-hero-2023-series-f', '2023-10-23',
     'It also puts our valuation just shy of $2 billion.', 'valuation_approximate'),
    ('Dovetail', 'dovetail-2022-series-a', '2022-01-20',
     'This funding brings our valuation north of $700M USD', 'valuation_lower_bound'),
)


class CitedValuationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        overlay = Path(__file__).resolve().parents[1] / 'data/startup-research.json'
        cls.catalogue = {row['name']: row for row in json.loads(overlay.read_text())['startups']}

    def replay(self, case, *, record_update=None, extra=None, names=None, **overrides):
        name, round_id, day, excerpt, _ = case
        record = self.catalogue[name]
        event, = (event for event in record['funding_rounds'] if event['id'] == round_id)
        url, host = event['source'], urlsplit(record['website']).hostname
        target = {**record, **(record_update or {})}
        rounds, articles = reviewed_round_sources(target, host, {
            **self.catalogue, name: target, **(extra or {}),
        }, {})
        capture = dict(url=url, excerpt=excerpt, acquisition='page_excerpt',
                       retrieved_on='2026-12-11', dates={'published': day})
        capture.update(overrides)
        row, = saved_results([capture, capture], host, names or [name_key(name)],
                             reviewed_rounds=rounds, reviewed_articles=articles)
        self.assertTrue(row['review_required'])
        obs, = row['observations']
        self.assertEqual(set(obs), set(capture) | {'bucket', 'signals'})
        return obs['bucket'], obs['signals']

    def test_two_exact_source_qualifiers(self):
        for case in CASES:
            with self.subTest(company=case[0]):
                self.assertEqual(self.replay(case), ('context', ['valuation', case[-1]]))

    def test_capture_identity_and_round_binding(self):
        for case in CASES:
            name, round_id, day, excerpt, _ = case
            event, = (item for item in self.catalogue[name]['funding_rounds'] if item['id'] == round_id)
            url = event['source']
            for label, opts in [
                ('shortened', {'excerpt': excerpt[:-1]}),
                ('same day not observed', {'dates': {}}),
                ('different day', {'dates': {'published': '2026-12-11'}}),
                ('close is not publication', {'dates': {'closed': day}}),
                ('wrong identity', {'names': ['neighbor']}),
                ('paraphrase', {'acquisition': 'reviewer_paraphrase'}),
                ('search snippet', {'acquisition': 'search_result', 'dates': {}}),
                ('mirror', {'url': url.replace(urlsplit(url).hostname, 'unrelated.example')}),
                ('unattested URL', {'url': url + '?reprint=1'}),
                ('missing citing round', {'record_update': {'funding_rounds': []}}),
                ('wrong stage', {'record_update': {'funding_rounds': [{**event, 'stage': 'Series B'}]}}),
                ('another round cites the same page', {'record_update': {
                    'funding_rounds': [event, {**event, 'id': 'different-round'}],
                }}),
                ('another company shares the host', {'extra': {
                    'Neighbor': {'name': 'Neighbor', 'website': self.catalogue[name]['website']},
                }}),
            ]:
                with self.subTest(company=name, case=label):
                    self.assertEqual(self.replay(case, **opts), ('unmatched', []))

    def test_no_upgrade_for_other_financing_or_valuation_language(self):
        for case in CASES:
            name, *_ = case
            controls = [
                'This funding leaves our previous valuation unchanged.',
                'Our SAFE has a $20 million valuation cap.',
                'We acquired Example Company at a valuation of $500 million.',
                'Our investor marked its stake at $300 million.',
                'A shareholder sold its stake at an implied $500 million company valuation.',
                'This funding buys investors 20%.',
                'The investment gives Example Company a $500 million valuation.',
                f'{name} closed a $30 million Series B funding round.',
            ]
            for excerpt in controls:
                with self.subTest(company=name, excerpt=excerpt):
                    current = self.replay(case, excerpt=excerpt)
                    self.assertEqual(current, self.replay(case, excerpt=excerpt, dates={}))
                    if excerpt == controls[-1]:
                        self.assertEqual(current, ('round_lead', ['round_mention']))
