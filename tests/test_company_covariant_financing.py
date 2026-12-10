"""Keep reviewed Covariant capital evidence separate from aggregate totals."""
import unittest
from unittest.mock import patch

from scripts import company_metadata_funding as funding


S = 'https://www.amplifypartners.com/blog-posts/building-brains-for-robots'
B = 'https://www.prnewswire.com/news-releases/covariant-raises-40-million-in-series-b-funding-to-bring-ai-robotics-to-new-industries-301053756.html'
C = 'https://www.prnewswire.com/news-releases/covariant-raises-80m-in-series-c-funding-achieves-autonomy-across-industries-301340995.html'
X = 'https://www.indexventures.com/perspectives/congratulations-to-covariant-on-their-75m-series-c/'
EXTENSION = 'The $75 million in additional Series C funds brings Covariant’s total funding to $222 million.'


class CovariantFundingTests(unittest.TestCase):
    def observed(self, url, excerpt, *, acquisition='page_excerpt',
                 host='covariant.ai', names=('covariant',)):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition,
                       retrieved_on='2026-12-10')
        row, = funding.saved_results([capture, capture], host, names)
        observation, = row['observations']
        self.assertTrue(row['review_required'])
        self.assertEqual(set(observation), set(capture) | {'bucket', 'signals'})
        return observation['bucket'], observation['signals']

    def test_original_seed_and_extension_have_separate_roles(self):
        seed = 'Amplify Partners leads $7 million initial funding for covariant.ai.'
        self.assertEqual(self.observed(S, seed),
                         ('early_round_lead', ['round_mention', 'early_stage_mention']))
        self.assertEqual(self.observed(X, EXTENSION), (
            'context', ['round_extension_context', 'cumulative_capital_context']))
        self.assertEqual(self.observed(B, 'bringing its total funding to $67 million.'),
                         ('context', ['cumulative_capital_context']))

    def test_mixed_press_wire_leads_keep_round_and_aggregate_distinct(self):
        # The full saved source passages are replayed independently. Verify
        # each route's dispatch with its pinned digest without copying the wire.
        for url in (B, C):
            pin, = (p for p, (bucket, _) in funding.COVARIANT_FINANCING_EXCERPTS[url].items()
                    if bucket == 'round_lead')
            with self.subTest(url=url), patch.object(funding, 'digest', return_value=pin):
                result = self.observed(url, 'The issuer announced financing.')
                self.assertEqual(result, ('round_lead', ['round_mention', 'cumulative_capital_context']))
                self.assertNotEqual(self.observed(url + '?copy=1', 'The issuer announced financing.'), result)

    def test_corrections_hold_and_unbound_passages_do_not_inherit_review(self):
        correction = EXTENSION + ' Correction: the earlier figure is withdrawn.'
        self.assertEqual(self.observed(X, correction), ('context', ['correction_requires_review']))
        for url, excerpt, options in (
            (X, correction, {'acquisition': 'search_result'}),
            (X, EXTENSION, {'acquisition': 'reviewer_paraphrase'}),
            (X, EXTENSION, {'host': 'other.example'}),
            (X, EXTENSION, {'names': ('another startup',)}),
            (X, EXTENSION.replace('$75 million', '$70 million'), {}),
        ):
            with self.subTest(options=options, excerpt=excerpt):
                self.assertEqual(self.observed(url, excerpt, **options), ('unmatched', []))

    def test_clear_round_nearby_still_uses_general_rule(self):
        self.assertEqual(self.observed(X, 'Covariant raised $80 million in Series C funding.'),
                         ('round_lead', ['round_mention']))
        self.assertEqual(self.observed(B, 'Covariant might raise $20 million in Series A funding.'),
                         ('unmatched', []))
