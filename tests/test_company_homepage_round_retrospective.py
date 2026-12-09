"""Saved evidence replay for an issuer's shorter homepage brand name."""
import unittest

from scripts.company_metadata_funding import saved_results

HOME = 'https://capimoney.com/'
WITNESS = 'In April 2025, Capi raised a $14.5M Series A led by Creandum.'


def replay(excerpt=WITNESS, *, url=HOME, host='capimoney.com',
           issuer='capi money', acquisition='page_excerpt'):
    capture = dict(excerpt=excerpt, url=url, acquisition=acquisition, retrieved_on='2026-12-09')
    result, = saved_results([capture], host, [issuer])
    return result


class IssuerHomepageRoundRetrospective(unittest.TestCase):
    def test_exact_saved_statement_surfaces_review_context_not_round_terms(self):
        result = replay(WITNESS.replace(' raised ', '   raised '))
        self.assertEqual(result['bucket'], 'context')
        self.assertTrue(result['on_issuer_host'])
        self.assertTrue(result['review_required'])
        observation, = result['observations']
        self.assertEqual(observation['signals'], ['issuer_homepage_round_retrospective'])
        self.assertEqual(set(observation), {'excerpt', 'url', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_exact_scope_and_wording_do_not_infer_a_brand_alias(self):
        cases = (
            dict(url=HOME + 'about'),
            dict(url=HOME + '?copy=1'),
            dict(url='https://capimoney.example/'),
            dict(url='https://trust.capimoney.com/'),
            dict(host='example.com'),
            dict(issuer='another company'),
            dict(acquisition='search_result'),
            dict(acquisition='reviewer_paraphrase'),
            dict(excerpt=WITNESS.replace('raised', 'is seeking')),
            dict(excerpt=WITNESS.replace('Series A', 'Series B')),
            dict(excerpt=WITNESS.replace('$14.5M', 'US$14.5M')),
            dict(excerpt=WITNESS + ' Correction: the round did not close.'),
        )
        for options in cases:
            with self.subTest(options=options):
                result = replay(**options)
                self.assertEqual(result['bucket'], 'unmatched')
                self.assertEqual(result['observations'][0]['signals'], [])

    def test_nearby_ordinary_present_tense_issuer_statement_unchanged(self):
        result = replay('Capi Money closed a Series A round.', url=HOME + 'news/series-a')
        self.assertEqual(result['bucket'], 'round_lead')
        self.assertEqual(result['observations'][0]['signals'], ['round_mention'])
