"""A closing tranche is not the total of its Series A."""
import unittest

from scripts.company_metadata_funding import saved_results

URL = 'https://www.caristo.com/caristo-diagnostics-completes-series-a-financing/'
CLAUSE = 'it has secured a further £13 million (US$16.3 million) to conclude its Series A financing round.'
SIGNAL = 'issuer_final_tranche_context'


def capture(excerpt=CLAUSE, url=URL, acquisition='page_excerpt'):
    return dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')


def replay(*, source=None, host='www.caristo.com', issuer='caristo diagnostics'):
    row, = saved_results([capture() if source is None else source], host, {issuer})
    return row, row['observations'][0]


class IssuerFinalTrancheContextTest(unittest.TestCase):
    def test_exact_incremental_clause_stays_context_not_a_new_round(self):
        row, observed = replay(source=capture(CLAUSE.replace(' a further ', '  a  further ')))
        self.assertTrue(row['on_issuer_host'])
        self.assertTrue(row['review_required'])
        self.assertEqual((row['bucket'], observed['bucket'], observed['signals']),
                         ('context', 'context', [SIGNAL]))
        self.assertEqual(set(observed), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_same_url_deduplicates_identical_captures(self):
        row, = saved_results([capture(), capture()], 'www.caristo.com', {'caristo diagnostics'})
        self.assertEqual(len(row['observations']), 1)
        self.assertEqual(row['bucket'], 'context')

    def test_changed_source_provenance_or_wording_does_not_get_new_signal(self):
        cases = [
            dict(source=capture(url=URL + '?copy=1')),
            dict(source=capture(url=URL + 'copy/')),
            dict(source=capture(url=URL.replace('www.caristo.com', 'other.example'))),
            dict(source=capture(url=URL.replace('www.caristo.com', 'caristo.com'))),
            dict(host='caristo.com'),
            dict(host='other.example'),
            dict(issuer='another company'),
            dict(source=capture(acquisition='search_result')),
            dict(source=capture(acquisition='reviewer_paraphrase')),
            dict(source=capture(CLAUSE.replace('secured', 'sought'))),
            dict(source=capture(CLAUSE.replace('further', 'combined'))),
            dict(source=capture(CLAUSE.replace('Series A', 'Series B'))),
            dict(source=capture(CLAUSE.replace('£13 million', '£31 million'))),
            dict(source=capture(CLAUSE + ' Correction: the financing did not close.')),
            dict(source=capture('This statement is disputed: ' + CLAUSE)),
        ]
        for options in cases:
            with self.subTest(options=options):
                _, observed = replay(**options)
                self.assertNotIn(SIGNAL, observed['signals'])
                self.assertNotIn('round_extension_amounts', observed)

    def test_nearby_issuer_round_still_routes_normally(self):
        row, observed = replay(source=capture('Caristo Diagnostics closed a Series A round.'))
        self.assertEqual(row['bucket'], 'round_lead')
        self.assertEqual(observed['signals'], ['round_mention'])
