"""Replay the issuer's amount-free close without treating a filing ceiling as funding."""
import unittest

from scripts import company_metadata_funding as funding


SERIES_E = 'https://www.figma.com/blog/figmas-series-e/'
SERIES_D = 'https://www.figma.com/blog/figmas-series-d-round/'
FORM_D = ('https://www.sec.gov/Archives/edgar/data/1579878/000157987821000003/'
          'xslFormDX08/primary_doc.xml')
CLOSE = 'We have closed a new round of funding led by Durable Capital Partners'
BODY = 'we’ve closed a new round of funding led by Durable Capital Partners'


class FigmaFinancingCloseTest(unittest.TestCase):
    def replay(self, *sources, host='www.figma.com', names=('figma',)):
        captures = [dict(url=url, excerpt=excerpt, acquisition=kind, retrieved_on='2026-12-11')
                    for url, excerpt, kind in sources]
        rows = funding.saved_results(captures + captures, host, names)
        for doc in rows:
            self.assertTrue(doc['review_required'])
            for observation in doc['observations']:
                self.assertEqual(set(observation), set(captures[0]) | {'bucket', 'signals'})
        return {doc['url']: doc for doc in rows}

    def test_amount_free_close_surfaces_once_per_issuer_document(self):
        doc, = self.replay((SERIES_E, CLOSE, 'page_excerpt'),
                           (SERIES_E, BODY, 'page_excerpt')).values()
        self.assertEqual(doc['bucket'], 'round_lead')
        self.assertEqual(len(doc['observations']), 2)
        for row in doc['observations']:
            self.assertEqual(row['bucket'], 'round_lead')
            self.assertEqual(row['signals'], ['round_mention', 'issuer_closed_round_no_amount'])

    def test_filing_ceiling_does_not_become_a_round_and_priced_disclosure_survives(self):
        docs = self.replay(
            (FORM_D, 'Total Offering Amount $ 200,000,000.', 'page_excerpt'),
            (SERIES_D, 'Figma has raised a $50M Series D round of funding', 'page_excerpt'),
        )
        self.assertEqual(docs[FORM_D]['bucket'], 'unmatched')
        self.assertEqual(docs[SERIES_D]['bucket'], 'round_lead')
        self.assertEqual(docs[SERIES_D]['observations'][0]['signals'], ['round_mention'])

    def test_close_signal_is_not_inherited_by_other_documents_names_or_wording(self):
        for url, text, kind, host, names in (
            (SERIES_D, CLOSE, 'page_excerpt', 'www.figma.com', ('figma',)),
            (SERIES_E, CLOSE, 'page_excerpt', 'example.com', ('figma',)),
            (SERIES_E, CLOSE, 'page_excerpt', 'www.figma.com', ('other',)),
            (SERIES_E, CLOSE, 'search_result', 'www.figma.com', ('figma',)),
            (SERIES_E, CLOSE, 'reviewer_paraphrase', 'www.figma.com', ('figma',)),
            (SERIES_E, CLOSE.replace('have closed', 'hope to close'), 'page_excerpt',
             'www.figma.com', ('figma',)),
            (SERIES_E, CLOSE + ' (Correction: the round never closed).', 'page_excerpt',
             'www.figma.com', ('figma',)),
        ):
            with self.subTest(url=url, text=text, kind=kind, host=host, names=names):
                row = self.replay((url, text, kind), host=host, names=names)[url]['observations'][0]
                self.assertNotIn('issuer_closed_round_no_amount', row['signals'])
