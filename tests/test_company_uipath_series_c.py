"""Keep the first close and the unpriced Series C extension distinguishable."""
import unittest
from unittest.mock import patch

from scripts import company_metadata_funding as funding


HOST = 'ir.uipath.com'
ORIGINAL = 'https://ir.uipath.com/news/detail/118/correcting-and-replacing-uipath-raises-225-million-series-c-led-by-capitalg-and-sequoia'
EXTENSION = 'https://ir.uipath.com/news/detail/106/uipath-closes-series-c-funding-extension-with-investment-from-ivp-madrona-venture-group-and-meritech-capital'
RAISE = 'UiPath raised $225 million in Series C funding at a $3 billion valuation, with backing from CapitalG.'
CONTINUATION = 'Investors backed the extension of the UiPath Series C funding round. The round now totals $265 million at a $3 billion valuation.'
DIGEST = funding.digest


class UiPathSeriesC(unittest.TestCase):
    def observe(self, url, excerpt, *, acquisition='page_excerpt', host=HOST, names=('uipath',)):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-10')
        doc, = funding.saved_results([capture, capture], host, names)
        row, = doc['observations']
        self.assertTrue(doc['review_required'])
        self.assertEqual(set(row), set(capture) | {'bucket', 'signals'})
        return row['bucket'], row['signals']

    def digest(self, content):
        return {
            RAISE.encode(): '4a81dd36ffb5f8f7a30a274b812e4cb31143efc12c2d5ae48da832222870c2e7',
            CONTINUATION.encode(): '61f9544cc3889fa9dca779f82f7e5003c4714a49558756301e746c79eb57938c',
        }.get(content, DIGEST(content))

    def test_disclosures_are_review_leads_but_total_is_not_extension_proceeds(self):
        with patch.object(funding, 'digest', side_effect=self.digest):
            self.assertEqual(self.observe(ORIGINAL, RAISE), ('round_lead', ['round_mention', 'valuation']))
            self.assertEqual(self.observe(EXTENSION, CONTINUATION), (
                'round_lead', ['round_extension_context', 'cumulative_capital_context', 'valuation'],
            ))
            self.assertEqual(self.observe(EXTENSION, RAISE), ('context', ['valuation', 'backing_context']))

    def test_attribution_and_content_controls(self):
        with patch.object(funding, 'digest', side_effect=self.digest):
            for url, text, options in [
                (EXTENSION + '?alternative=1', CONTINUATION, {}),
                (EXTENSION, CONTINUATION, {'host': 'other.example'}),
                (EXTENSION, CONTINUATION, {'names': ('other',)}),
                (EXTENSION, CONTINUATION, {'acquisition': 'search_result'}),
                (EXTENSION, CONTINUATION, {'acquisition': 'reviewer_paraphrase'}),
                (EXTENSION, CONTINUATION.replace('265', '275'), {}),
                (EXTENSION, CONTINUATION.split('. ',1)[-1], {}),
            ]:
                with self.subTest(url=url, text=text, options=options):
                    self.assertNotIn('cumulative_capital_context', self.observe(url, text, **options)[1])
            self.assertEqual(self.observe(ORIGINAL, 'UiPath has raised US$225 million in Series C funding.'), (
                'round_lead', ['round_mention'],
            ))
