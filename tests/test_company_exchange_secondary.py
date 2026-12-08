import unittest

from scripts.company_metadata_funding import saved_results

# Short reconstructed statements in the shape of the saved 2016 Nasdaq releases.
JULY = 'https://view.news.eu.nasdaq.com/view?id=b560b607c70398ebd1feb98f56cd126a6&lang=en'
OCT = 'https://attachment.news.eu.nasdaq.com/a9e39365a72ac363428cf4f0d1488b24a'
OPENING = (
    'Example Capital Ltd. ("Example" or the "Company") today announces that it has entered into '
    'an agreement to acquire secondary shares in travel platform service Comuto SA (“BlaBlaCar”) '
    'in the amount of approximately EUR 40 mln at the same valuation as Example’s initial '
    'investment in BlaBlaCar in September 2015 (the “Transaction” or the “Acquisition”).'
)
DEBT = ['debt_or_secondary', 'secondary_purchase_agreement']


class ExchangeSecondaryTests(unittest.TestCase):
    def test_asserted_purchase_agreements_keep_later_independent_financing(self):
        for url, text, op in (
            (JULY, OPENING, ('context', DEBT)),
            (OCT, OPENING.replace('40 mln', '32 mln').replace('initial', 'previous'), ('context', DEBT)),
            (JULY, OPENING + ' BlaBlaCar announced €25 million in Series D funding.',
             ('mixed_financing_lead', ['round_mention', *DEBT])),
        ):
            with self.subTest(url=url, expected=op):
                row, = saved_results([self.capture(url, text)], 'newsroom.blablacar.com', ['blablacar'])
                obs, = row['observations']
                self.assertEqual((row['bucket'], obs['signals']), op)
                self.assertTrue(row['review_required'])
                self.assertTrue({'amount', 'currency', 'stage', 'dates'}.isdisjoint(obs))

    def test_unsupported_sources_and_claims_do_not_get_a_secondary_agreement(self):
        for url, text, capture_type in (
            ('https://example.com/view', OPENING, 'page_excerpt'),
            (JULY, OPENING, 'search_result'),
            (JULY, OPENING, 'reviewer_paraphrase'),
            (JULY, OPENING.replace('Comuto SA (“BlaBlaCar”)', 'Different Startup'), 'page_excerpt'),
            (JULY, OPENING.replace('as Example’s', 'as Other Buyer’s'), 'page_excerpt'),
            (JULY, OPENING.replace('has entered', 'has not entered'), 'page_excerpt'),
            (JULY, OPENING[:-1] + '?', 'page_excerpt'),
            (JULY, OPENING + ' Correction: it did not enter into the agreement.', 'page_excerpt'),
        ):
            with self.subTest(url=url, text=text, type=capture_type):
                row, = saved_results([self.capture(url, text, capture_type)], 'newsroom.blablacar.com', ['blablacar'])
                self.assertNotIn('secondary_purchase_agreement', row['observations'][0]['signals'])

    @staticmethod
    def capture(url, text, capture_type='page_excerpt'):
        return dict(url=url, excerpt=text, acquisition=capture_type, retrieved_on='2026-12-08')
