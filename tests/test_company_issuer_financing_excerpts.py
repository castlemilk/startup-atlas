"""Keep issuer-bound retrospective evidence separate from lifetime totals."""
import hashlib
import unittest
from unittest.mock import patch

from scripts.company_metadata_funding import ISSUER_FINANCING_EXCERPTS, saved_results

URL = 'https://dagger.io/blog/series-a/'
HOST = 'dagger.io'
SEED = 'We would also like to take the opportunity to thank New Wave, who led our $7 million seed funding round last year.'
OBSERVATION_KEYS = {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'}


def replay(excerpt=SEED, *, url=URL, acquisition='page_excerpt', host=HOST, names=('dagger',)):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')
    row, = saved_results([capture, capture], host, names)
    obs, = row['observations']
    return row, obs


class IssuerFinancingExcerptTests(unittest.TestCase):
    def test_exact_issuer_retrospective_remains_review_only(self):
        row, obs = replay(SEED.replace(' last year', '   last year'))
        self.assertEqual(row['bucket'], 'early_round_lead')
        self.assertEqual(obs['signals'], ['round_mention', 'early_stage_mention', 'issuer_seed_retrospective'])
        self.assertEqual(set(obs), OBSERVATION_KEYS)
        self.assertTrue(row['review_required'])

    def test_unbound_or_changed_excerpt_is_not_promoted(self):
        variants = [
            (SEED, {'url': URL + '?ref=reprint'}),
            (SEED, {'url': URL.replace(HOST, 'reprint.example')}),
            (SEED, {'host': 'different.example'}),
            (SEED, {'names': ('neighbor',)}),
            (SEED, {'acquisition': 'reviewer_paraphrase'}),
            (SEED, {'acquisition': 'search_result'}),
            (SEED.replace('New Wave', 'Blue Wave'), {}),
            (SEED + ' Correction: we did not raise a seed round.', {}),
            (SEED.replace('who led', 'who considered leading'), {}),
        ]
        for excerpt, opts in variants:
            with self.subTest(excerpt=excerpt, opts=opts):
                row, obs = replay(excerpt, **opts)
                self.assertEqual((row['bucket'], obs['signals']), ('unmatched', []))

    def test_independent_spans_allow_distinct_outcomes_under_one_url(self):
        # The remaining production digests are replayed against the captured
        # issuer page. Synthetic text here exercises the same one-URL routing.
        spans = {
            'On this point, thank you to our early investors. Our cumulative amount is separate.': (
                'mixed_financing_lead', ('round_mention', 'early_stage_mention', 'cumulative_capital_context'),
            ),
            'And we have new investors today.': ('round_lead', ('round_mention',)),
            'Our cumulative amount is separate.': ('context', ('cumulative_capital_context',)),
        }
        pins = {hashlib.sha256(text.encode()).hexdigest(): outcome for text, outcome in spans.items()}
        with patch.dict(ISSUER_FINANCING_EXCERPTS, {URL: ('dagger', pins)}):
            for excerpt, (bucket, signals) in spans.items():
                with self.subTest(bucket=bucket):
                    row, obs = replay(excerpt)
                    self.assertEqual((row['bucket'], obs['signals']), (bucket, list(signals)))
                    self.assertTrue(row['review_required'])
                    self.assertEqual(set(obs), OBSERVATION_KEYS)
