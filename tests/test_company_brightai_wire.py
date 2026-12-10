"""Separate new, historical, and cumulative BrightAI press-wire evidence."""
import unittest
from unittest.mock import patch

from scripts import company_metadata_funding as funding


HOST = 'www.bright.ai'
A = 'https://www.webwire.com/ViewPressRel.asp?aId=341426'
SEED = 'https://www.webwire.com/ViewPressRel.asp?aId=329903'
SEED_PIN = '48706780a5940a8bd9609426c7c8f6793b6b4c0c2b7b2feedeb4dfcda4fb61c4'
A_PIN = 'd6b8400ceffb9d41b4aae1731387860704f2e40b012fe919f5ed2a31c6a7f980'
TOTAL = 'this new capital brings BrightAI’s total funding to $78 million.'
TAIL = 'Upfront Ventures led BrightAI’s Seed round, and ' + TOTAL


class BrightAIWireTests(unittest.TestCase):
    def observed(self, url, excerpt, *, acquisition='page_excerpt',
                 names=('brightai',), host=HOST):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition,
                       retrieved_on='2026-12-09')
        row, = funding.saved_results([capture, capture], host, names)
        evidence, = row['observations']
        self.assertEqual(set(evidence), set(capture) | {'bucket', 'signals'})
        self.assertFalse(row['on_issuer_host'])
        self.assertTrue(row['review_required'])
        return evidence['bucket'], evidence['signals']

    def test_exact_historical_and_cumulative_clauses_are_context(self):
        self.assertEqual(self.observed(A, TAIL), (
            'context', ['prior_round_context', 'cumulative_capital_context']))
        self.assertEqual(self.observed(A, TOTAL), (
            'context', ['cumulative_capital_context']))

    def test_labelled_correction_on_exact_opening_holds_for_review(self):
        self.assertEqual(self.observed(A, TAIL + ' Correction: the financing did not occur.'),
                         ('context', ['correction_requires_review']))
        self.assertNotIn('correction_requires_review', self.observed(
            A, TAIL + ' Correction: the financing did not occur.',
            acquisition='reviewer_paraphrase')[1])

    def test_long_capture_bindings_are_distinct_and_source_bound(self):
        # Check dispatch using the exact digests; long excerpts are replayed
        # from the original saved HTML independently rather than republished.
        text = 'BrightAI announced financing.'
        for url, pin, expected in (
            (SEED, SEED_PIN, ('early_round_lead', ['round_mention', 'early_stage_mention'])),
            (A, A_PIN, ('round_lead', [
                'round_mention', 'prior_round_context', 'cumulative_capital_context',
            ])),
        ):
            with self.subTest(url=url), patch.object(funding, 'digest', return_value=pin):
                self.assertEqual(self.observed(url, text), expected)
                for wrong_url, kwargs in (
                    (url + '&copy=1', {}),
                    (url, {'acquisition': 'search_result'}),
                    (url, {'acquisition': 'reviewer_paraphrase'}),
                    (url, {'names': ('unrelated',)}),
                    (url, {'host': 'unrelated.example'}),
                ):
                    self.assertNotEqual(self.observed(wrong_url, text, **kwargs), expected)

    def test_nonidentical_copy_does_not_inherit_cumulative_binding(self):
        for url, span, opts in (
            (A + '&copy=1', TOTAL, {}),
            (A, TOTAL.replace('$78 million', '$87 million'), {}),
            (A, TOTAL, {'acquisition': 'search_result'}),
        ):
            self.assertNotIn('cumulative_capital_context', self.observed(url, span, **opts)[1])

    def test_clear_direct_round_unaffected(self):
        self.assertEqual(self.observed(
            SEED, 'BrightAI raised $20 million in a seed round.'),
            ('early_round_lead', ['round_mention', 'early_stage_mention']))
