"""Only an exact reviewed founder account is retained as financing context."""
import unittest
from unittest.mock import patch

from scripts.company_metadata_funding import (
    FOUNDER_PRIOR_FINANCING_CONTEXT, digest, saved_results,
)

URL = 'https://www.qantas.com/travelinsider/en/business/jigspace'
SIGNAL = 'founder_prior_financing_context'
# Test routing with a synthetic paragraph. The dated Qantas HTML replay
# separately tests the actual publisher passage against its pinned digest.
BODY = 'An early investor backed us. We found more backing after a product demonstration.'
SALE = 'Our first customer paid $30,000 for a product demo.'


def replay(*, url=URL, excerpt=BODY, host='www.jig.com', names=('jigspace',), acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-11')
    doc, = saved_results([capture, capture], host, names)
    row, = doc['observations']
    return doc, row, capture


class FounderPriorFinancingTests(unittest.TestCase):
    def setUp(self):
        self.pin = patch.dict(FOUNDER_PRIOR_FINANCING_CONTEXT, {
            URL: ('jigspace', 'jig.com', digest(BODY.encode())),
        })
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_context_requires_review_and_adds_no_financing_terms(self):
        for host in ('www.jig.com', 'jig.com'):
            doc, row, capture = replay(host=host)
            self.assertTrue(doc['review_required'])
            self.assertFalse(doc['on_issuer_host'])
            self.assertEqual(doc['bucket'], 'context')
            self.assertEqual(row, dict(capture, bucket='context', signals=[SIGNAL]))

    def test_no_transfer_to_sales_or_unreviewed_copies(self):
        for params in (
            {'excerpt': SALE}, {'excerpt': BODY + ' No investment closed.'},
            {'url': URL + '?copy=1'}, {'url': URL.replace('qantas.com', 'example.com')},
            {'host': 'jigspace.example'}, {'names': ('jig space tools',)},
            {'acquisition': 'search_result'}, {'acquisition': 'reviewer_paraphrase'},
        ):
            with self.subTest(params=params):
                _, row, _ = replay(**params)
                self.assertNotIn(SIGNAL, row['signals'])

    def test_independent_current_financing_still_queues_as_round_lead(self):
        doc, row, _ = replay(url='https://www.jig.com/news/financing',
                             excerpt='JigSpace closed its Series A funding round.')
        self.assertEqual((doc['bucket'], row['signals']), ('round_lead', ['round_mention']))
