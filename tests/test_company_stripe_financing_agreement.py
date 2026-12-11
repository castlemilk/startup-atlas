"""Retain a signed equity agreement without claiming a close or counting a tender."""
import unittest
from scripts import company_metadata_funding as funding


NEWS = 'https://stripe.com/newsroom/news/'
SIGNED_URL = NEWS + 'stripe-series-i-employee-liquidity'
TENDER_URL = NEWS + 'stripe-2025-update'
SIGNED = ('has signed agreements for a Series I fundraise of more than $6.5 billion '
          '(€6.15 billion) at a $50B (€47B) valuation.')
TENDER = 'Stripe announces a tender offer at a US$159B valuation.'


class StripeFinancingAgreementTest(unittest.TestCase):
    def observe(self, excerpt, *, url=SIGNED_URL, host='stripe.com',
                names=('stripe',), acquisition='page_excerpt'):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-11')
        report, = funding.saved_results([capture, capture], host, names)
        row, = report['observations']
        self.assertTrue(report['review_required'])
        self.assertEqual(set(row), set(capture) | {'bucket', 'signals'})
        return row['bucket'], row['signals']

    def test_signed_series_is_reviewable_but_not_a_confirmed_close(self):
        self.assertEqual(self.observe(SIGNED), ('round_lead', [
            'round_mention', 'valuation', 'issuer_signed_round_agreement',
        ]))

    def test_secondary_tender_stays_context_and_completed_equity_stays_a_lead(self):
        self.assertEqual(self.observe(TENDER, url=TENDER_URL),
                         ('context', ['valuation', 'debt_or_secondary']))
        self.assertEqual(self.observe('Stripe raised US$600 million in a Series H round.'),
                         ('round_lead', ['round_mention']))

    def test_other_documents_sources_names_and_wording_do_not_inherit_agreement(self):
        for excerpt, opts in (
            (SIGNED, {'url': TENDER_URL}), (SIGNED, {'names': ('other',)}),
            (SIGNED, {'host': 'example.com'}),
            (SIGNED, {'acquisition': 'search_result'}),
            (SIGNED, {'acquisition': 'reviewer_paraphrase'}),
            (SIGNED.replace('has signed', 'hopes to sign'), {}),
            (SIGNED + ' The agreement was terminated.', {}),
        ):
            with self.subTest(excerpt=excerpt, opts=opts):
                self.assertNotIn('issuer_signed_round_agreement', self.observe(excerpt, **opts)[1])
