"""Keep issuer first-close evidence separate from a complete round."""
import unittest

from scripts.company_metadata_funding import saved_results

URL = ('https://www.carinabiotech.com/carina-biotech-raises-7-5-million-at-first-close-'
       'with-tenmile-as-the-cornerstone-investor/')
TITLE = 'Carina Biotech raises $7.5 million at first close with Tenmile as the cornerstone investor'
CLAUSE = 'raised $7.5 million at first close of its current funding round'
SIGNAL = 'issuer_first_close_context'


def capture(excerpt=TITLE, *, url=URL, acquisition='page_excerpt'):
    return dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')


def controls():
    alternate = URL.replace('www.carinabiotech.com', 'other.example')
    return [
        (capture(url=alternate), 'www.carinabiotech.com', 'carina biotech'),
        (capture(url=URL + '?reprint=1'), 'www.carinabiotech.com', 'carina biotech'),
        (capture(), 'carinabiotech.com', 'carina biotech'),
        (capture(), 'www.carinabiotech.com', 'carina labs'),
        (capture(acquisition='reviewer_paraphrase'), 'www.carinabiotech.com', 'carina biotech'),
        (capture(acquisition='search_result'), 'www.carinabiotech.com', 'carina biotech'),
        (capture('Next — ' + TITLE), 'www.carinabiotech.com', 'carina biotech'),
        (capture('Contact Us — ' + TITLE), 'www.carinabiotech.com', 'carina biotech'),
        (capture(TITLE.replace('$7.5', 'A$7.5')), 'www.carinabiotech.com', 'carina biotech'),
        (capture(TITLE + '. Correction: the first close had not completed.'), 'www.carinabiotech.com', 'carina biotech'),
        (capture(CLAUSE.replace('raised', 'expects to raise')), 'www.carinabiotech.com', 'carina biotech'),
        (capture(CLAUSE.replace('first close', 'final close')), 'www.carinabiotech.com', 'carina biotech'),
        (capture('Carina Biotech closed a Series A funding round.'), 'www.carinabiotech.com', 'carina biotech'),
    ]


class IssuerFirstCloseContextTests(unittest.TestCase):
    def test_exact_headline_and_clause_are_review_only_not_a_round(self):
        row, = saved_results([capture(), capture(), capture(CLAUSE)], 'www.carinabiotech.com', {'carina biotech'})
        self.assertEqual(row['bucket'], 'context')
        self.assertTrue(row['review_required'])
        observations = {x['excerpt']: x for x in row['observations']}
        self.assertEqual(len(observations), 2)
        self.assertEqual(observations[TITLE]['signals'], ['backing_context', SIGNAL])
        self.assertEqual(observations[CLAUSE]['signals'], [SIGNAL])
        for value in observations.values():
            self.assertEqual(value['bucket'], 'context')
            self.assertEqual(set(value), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_provenance_navigation_corrections_and_labelled_round_control(self):
        for evidence, host, name in controls():
            with self.subTest(evidence=evidence, host=host, name=name):
                row, = saved_results([evidence], host, {name})
                self.assertNotIn(SIGNAL, row['observations'][0]['signals'])
        row, = saved_results([controls()[-1][0]], 'www.carinabiotech.com', {'carina biotech'})
        self.assertEqual(row['bucket'], 'round_lead')
        self.assertEqual(row['observations'][0]['signals'], ['round_mention'])
