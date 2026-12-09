"""Keep the proceeds and cumulative total separate in exact issuer evidence."""
import unittest

from scripts.company_metadata_funding import reviewed_round_sources, saved_results

URL = 'https://www.example.com/news/series-b'
HOST = 'www.example.com'
NAME = 'example company'
RECORD = {
    'name': 'Example Company', 'website': 'https://www.example.com/',
    'funding_rounds': [{'stage': 'Series B', 'source': URL}],
}
# Reduced reconstruction of the saved CodeRabbit Series B pattern. Exact
# original sentences were replayed separately from the actual issuer page.
FIRST = ('$60 million Series B round that we announced today.')
OPENING = 'But that shift fueled a year of growth, culminating in the ' + FIRST
LEAD = 'This investment was led by Example Ventures with participation by Other Fund (its investment arm).'
TOTAL = 'With this new funding, our total capital raised is now $88 million.'
EXCERPT = ' '.join((OPENING, LEAD, TOTAL))
SIGNALS = ['round_mention', 'cumulative_capital_context']


def replay(excerpt=EXCERPT, *, url=URL, acquisition='page_excerpt', record=RECORD,
           host=HOST, names=(NAME,), siblings=None, queued=None, twice=False):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')
    rounds, articles = reviewed_round_sources(record, host, {'example': record, **(siblings or {})}, queued or {})
    row, = saved_results([capture] * (2 if twice else 1), host, names,
                         reviewed_rounds=rounds, reviewed_articles=articles)
    return row


class CitedFirstPersonTotalTests(unittest.TestCase):
    def test_reconciles_cited_series_without_writing_terms(self):
        row = replay(twice=True)
        self.assertEqual(row['bucket'], 'mixed_financing_lead')
        self.assertTrue(row['review_required'])
        obs, = row['observations']
        self.assertEqual(obs['signals'], SIGNALS)
        self.assertEqual(set(obs), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_first_person_unbound_scope_stays_in_review(self):
        third_party = {'name': 'Neighbor', 'website': 'https://neighbor.example/',
                       'funding_rounds': [{'source': URL + '#report', 'stage': 'Series B'}]}
        same_host = {'name': 'Neighbor', 'website': 'https://example.com/'}
        no_round = {**RECORD, 'funding_rounds': []}
        other_stage = {**RECORD, 'funding_rounds': [{'stage': 'Series A', 'source': URL}]}
        rejects = [
            ('outside host', EXCERPT, {'url': 'https://outside.example/news/series-b'}),
            ('query variant', EXCERPT, {'url': URL + '?reprint=1'}),
            ('missing citation', EXCERPT, {'record': no_round}),
            ('different stage', EXCERPT, {'record': other_stage}),
            ('different company', EXCERPT, {'names': ('neighbor',)}),
            ('duplicate citation', EXCERPT, {'siblings': {'another': third_party}}),
            ('multiple reviewed companies on host', EXCERPT, {'siblings': {'another': same_host}}),
            ('multiple queued companies on host', EXCERPT, {'queued': {'another': same_host}}),
            ('search result', EXCERPT, {'acquisition': 'search_result'}),
            ('reviewer paraphrase', EXCERPT, {'acquisition': 'reviewer_paraphrase'}),
            ('truncated', OPENING + ' ' + TOTAL, {}),
            ('unrelated middle', OPENING + ' Other Company was acquired. ' + TOTAL, {}),
            ('retraction', EXCERPT + ' Correction: we did not raise the Series B.', {}),
            ('planned', EXCERPT.replace('announced today', 'plan to announce'), {}),
            ('conditional', EXCERPT.replace('a year', 'conditional growth and a year'), {}),
            ('quoted', '"' + EXCERPT + '"', {}),
            ('not total', EXCERPT.replace('total capital', 'new capital'), {}),
        ]
        for label, excerpt, opts in rejects:
            with self.subTest(label=label):
                row = replay(excerpt, **opts)
                item, = row['observations']
                self.assertEqual((item['bucket'], item['signals']), ('unmatched', []))
                self.assertTrue(row['review_required'])
