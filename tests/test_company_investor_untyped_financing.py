"""Exact lead-investor memo captures are financing context, not round terms."""
import unittest
from hashlib import sha256
from unittest.mock import patch

from scripts.company_metadata_funding import INVESTOR_UNTYPED_FINANCING_CONTEXT, saved_results

URL = 'https://www.smithpointcapital.com/news/the-intelligence-layer-for-critical-infrastructure'
TEXT = 'We were delighted to lead BrightAI as it scales.'
HOST = 'www.bright.ai'
EXPECTED_KEYS = {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'}


class InvestorUntypedFinancingTests(unittest.TestCase):
    def setUp(self):
        # Separately replayed the exact supplier HTML against the production
        # digests; this fictional sentence exercises provenance boundaries.
        pin = sha256(TEXT.encode()).hexdigest()
        patcher = patch.dict(INVESTOR_UNTYPED_FINANCING_CONTEXT, {URL: ('brightai', HOST, {pin})})
        patcher.start()
        self.addCleanup(patcher.stop)

    def snapshot(self, text=TEXT, *, url=URL, acquisition='page_excerpt', host=HOST, names=('brightai',)):
        capture = dict(url=url, excerpt=text, acquisition=acquisition, retrieved_on='2026-12-09')
        row, = saved_results([capture, capture], host, names)
        observation, = row['observations']
        self.assertEqual(set(observation), EXPECTED_KEYS)
        self.assertTrue(row['review_required'])
        self.assertFalse(row['on_issuer_host'])
        return row['bucket'], observation['signals']

    def test_exact_observation_is_context_only(self):
        self.assertEqual(self.snapshot(TEXT.replace(' were ', '  were ')),
                         ('context', ['investor_untyped_financing_context']))

    def test_unapproved_copy_or_changed_claim_is_not_promoted(self):
        for params in (
            {'acquisition': 'search_result'}, {'acquisition': 'reviewer_paraphrase'},
            {'names': ('other',)}, {'host': 'other.test'},
            {'url': URL + '?copy=1'}, {'url': URL.replace('www.smithpointcapital.com', 'mirror.test')},
            {'text': TEXT.replace('delighted', 'considering whether')},
            {'text': TEXT + ' Correction: the financing did not take place.'},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.snapshot(**params), ('unmatched', []))

    def test_separately_stated_round_remains_a_round(self):
        self.assertEqual(self.snapshot('BrightAI raised a $51 million Series A round.'),
                         ('round_lead', ['round_mention']))
