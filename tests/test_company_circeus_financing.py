"""Keep Circeus's initial Series B separate from its mixed extension total."""
import unittest

from scripts.company_metadata_funding import saved_results

HOST = 'www.circeus.com'
BASE = 'https://www.circeus.com/blogs/acquire/'
INITIAL = BASE + 'series-b-2025'
EXTENSION = BASE + 'series-b-extension'
CLOSE_SPAN = ('today announced the successful closure of its Series B funding round, '
              'securing $60 million in new capital.')
TOTAL_SPAN = ('has announced the extension of its Series B funding round to a total of '
              '$100 million, combining $60 million in equity with strategic financing.')


class CirceusFinancingTests(unittest.TestCase):
    def snapshot(self, url, excerpt, *, acquisition='page_excerpt', host=HOST, names=('circeus',)):
        capture = dict(url=url, excerpt=excerpt, acquisition=acquisition,
                       retrieved_on='2026-12-09')
        row, = saved_results([capture, capture], host, names)
        observation, = row['observations']
        self.assertTrue(row['review_required'])
        self.assertEqual(set(observation), set(capture) | {'bucket', 'signals'})
        self.assertEqual(row['bucket'], observation['bucket'])
        return observation['bucket'], observation['signals']

    def test_exact_initial_round_and_extension_are_distinct(self):
        self.assertEqual(self.snapshot(INITIAL, CLOSE_SPAN), ('round_lead', ['round_mention']))
        self.assertEqual(self.snapshot(EXTENSION, TOTAL_SPAN), (
            'context', ['round_extension_context', 'cumulative_capital_context']))

    def test_copy_partial_prospective_and_wrong_company_do_not_borrow_the_binding(self):
        for url, excerpt in ((INITIAL, CLOSE_SPAN), (EXTENSION, TOTAL_SPAN)):
            for changed_url, text, kwargs in (
                (url, excerpt, {'acquisition': 'search_result'}),
                (url, excerpt, {'acquisition': 'reviewer_paraphrase'}),
                (url, excerpt, {'names': ('another company',)}),
                (url, excerpt, {'host': 'another.test'}),
                (url + '?copy=1', excerpt, {}),
                (INITIAL if url == EXTENSION else EXTENSION, excerpt, {}),
                (url, excerpt.replace('announced', 'could announce'), {}),
                (url, excerpt + ' Correction: this transaction never took place.', {}),
                (url, excerpt.split(' funding ', 1)[0], {}),
            ):
                with self.subTest(url=changed_url, text=text, kwargs=kwargs):
                    self.assertNotIn(self.snapshot(changed_url, text, **kwargs)[0],
                                     ('round_lead', 'mixed_financing_lead', 'early_round_lead'))
                    self.assertNotIn('cumulative_capital_context',
                                     self.snapshot(changed_url, text, **kwargs)[1])

    def test_unbound_clear_round_still_surfaces(self):
        self.assertEqual(self.snapshot(BASE + 'other',
                         'Circeus raised a $20 million Series A round.'),
                         ('round_lead', ['round_mention']))
