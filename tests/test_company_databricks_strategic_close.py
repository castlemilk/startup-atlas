"""Replay a completed strategic deal separately from a term sheet."""
import unittest

from scripts import company_metadata_funding as funding


NEWS = 'https://www.databricks.com/company/newsroom/press-releases/'
CLOSE_URL = NEWS + 'databricks-grows-80-yoy-surpasses-7b-revenue-run-rate-scales'
PLAN_URL = NEWS + 'databricks-raising-strategic-round-funding-188-billion-valuation'
CLOSED = 'Building on this momentum, the company closed a $5 billion strategic funding round at a $190 billion valuation.'
PLANNED = ('The company has signed a term sheet for this round, which it expects to close '
           'later this summer, led by existing investor Coatue.')
SIGNALS = ['round_mention', 'valuation', 'issuer_unnamed_round']


class DatabricksStrategicCloseTests(unittest.TestCase):
    def observe(self, excerpt, *, url=CLOSE_URL, host='www.databricks.com',
                names=('databricks',), acquisition='page_excerpt'):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-11')
        report, = funding.saved_results([capture, capture], host, names)
        row, = report['observations']
        self.assertTrue(report['review_required'])
        self.assertEqual(set(row), set(capture) | {'bucket', 'signals'})
        return row['bucket'], row['signals']

    def test_preserve_completed_round_for_review(self):
        self.assertEqual(self.observe(CLOSED), ('round_lead', SIGNALS))

    def test_term_sheet_and_revenue_are_not_rounds(self):
        self.assertEqual(self.observe(PLANNED, url=PLAN_URL), ('unmatched', []))
        self.assertEqual(self.observe(CLOSED, url=PLAN_URL), ('unmatched', []))
        self.assertEqual(self.observe('Databricks crossed a $7 billion revenue run-rate.'), ('unmatched', []))

    def test_other_hosts_sources_or_modified_excerpts_do_not_inherit_the_lead(self):
        for excerpt, opts in (
            (CLOSED, {'names': ('other',)}),
            (CLOSED, {'host': 'example.com'}),
            (CLOSED, {'url': CLOSE_URL + '?other=1'}),
            (CLOSED, {'acquisition': 'search_result'}),
            (CLOSED, {'acquisition': 'reviewer_paraphrase'}),
            (CLOSED.replace('closed', 'expects to close'), {}),
            (CLOSED + ' It later cancelled this transaction.', {}),
        ):
            with self.subTest(excerpt=excerpt, opts=opts):
                self.assertNotIn('issuer_unnamed_round', self.observe(excerpt, **opts)[1])

    def test_ordinary_series_remains_a_lead(self):
        self.assertEqual(self.observe('Databricks raised US$10 million in a Series A round.'),
                         ('round_lead', ['round_mention']))
