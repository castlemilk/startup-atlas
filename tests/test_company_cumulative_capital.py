"""Saved-review regression for aggregate capital versus a named round."""

import unittest

from scripts.company_metadata_funding import classify, saved_results


# Compact reconstruction of the Arrcus issuer's Feb 9, 2023 opening. Preserve
# dateline, aggregate-capital wording and nearby named stage; no live crawl.
SOURCE = ('https://arrcus.com/news/'
          'arrcus-continues-100-cagr-business-growth-raises-50m-led-by-prosperity7-ventures')
OPENING = (
    'SAN JOSE, Calif. – February 9, 2023 – Arrcus, the networking software company and a leader in core, edge and cloud infrastructure, '
    'today announced the close of a fresh financing round that brings $50 million '
    'in total capital raised since the last venture financing round. '
    'Arrcus announced that it closed the Series D equity round led by Prosperity7 Ventures.'
)
MIXED = ('mixed_financing_lead', ['round_mention', 'cumulative_capital_context'])
ROUND = ('round_lead', ['round_mention'])


class CumulativeCapitalReviewTests(unittest.TestCase):
    def test_saved_issuer_financing_is_mixed_without_extracting_equity_amount(self):
        result = classify(OPENING, ['arrcus'], issuer_source=True)
        self.assertEqual(result, MIXED)
        capture = {
            'url': SOURCE,
            'retrieved_on': '2026-12-07',
            'acquisition': 'page_excerpt',
            'excerpt': OPENING,
        }
        row, = saved_results([capture], 'arrcus.com', ['arrcus'])
        self.assertEqual((row['bucket'], row['observations'][0]['signals']), MIXED)
        self.assertTrue(row['review_required'])
        self.assertNotIn('amount', row['observations'][0])
        self.assertNotIn('currency', row['observations'][0])

    def test_scope_and_nearby_positive_controls(self):
        examples = [
            ('general series B', 'Arrcus announced $30 million in Series B funding.', {}, ROUND),
            ('explicit new round', 'Arrcus announced $50 million in Series D equity funding.', {}, ROUND),
            ('third party', OPENING, {'issuer_source': False}, ROUND),
            ('search result', OPENING, {'search_result': True}, ROUND),
            ('question', OPENING.replace('financing round. Arrcus', 'financing round? Arrcus'), {}, None),
            ('forward looking', OPENING.replace('that brings', 'that may bring'), {}, None),
            ('conditional', OPENING.replace('financing round. Arrcus', 'financing round if approved. Arrcus'), {}, None),
            ('wrong issuer', OPENING.replace('Arrcus,', 'Another Company,') + ' Arrcus is a competitor.', {}, None),
            ('unbound history', 'Arrcus announced $30 million in Series B funding. ' + OPENING, {}, None),
            ('not an aggregate', OPENING.replace('in total capital raised since the last venture financing round',
                                                  'in new equity commitments'), {}, ROUND),
        ]
        for label, wording, change, expected in examples:
            with self.subTest(label=label):
                result = classify(wording, ['arrcus'], **({'issuer_source': True} | change))
                if expected is None:
                    self.assertNotIn('cumulative_capital_context', result[1])
                else:
                    self.assertEqual(result, expected)
