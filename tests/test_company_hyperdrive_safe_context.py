"""Replays publisher terms and member heading without creating a financing event."""

import unittest

from scripts.company_metadata_funding import saved_results

URL = 'https://moonshotspace.co/2018/10/mission-accomplished-hyperdrive-cohort-1/'
TERMS = 'Each of these companies received investment of $75,000 AUD in the form of a SAFE note.'


def observed(excerpt, **fields):
    return dict(url=URL, excerpt=excerpt, acquisition='page_excerpt', retrieved_on='2026-12-11') | fields


def replay(captures, *, host='www.jig.com', name='jigspace'):
    return saved_results(captures, host, {name})


class HyperdriveSafeContextTests(unittest.TestCase):
    def test_cited_terms_and_heading_recover_one_context_observation(self):
        result, = replay([observed(TERMS), observed('JigSpace')])
        self.assertTrue(result['review_required'])
        self.assertFalse(result['on_issuer_host'])
        self.assertEqual(result['bucket'], 'context')
        terms, heading = result['observations']
        self.assertEqual(terms['signals'], ['accelerator_cohort_safe_context'])
        self.assertEqual(heading['bucket'], 'unmatched')
        self.assertEqual(terms['excerpt'], TERMS)
        self.assertEqual(set(terms), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_unbound_or_changed_excerpts_do_not_recover_context(self):
        terms = observed(TERMS)
        heading = observed('JigSpace')
        for captures, args in (
            ([terms], {}),
            ([heading], {}),
            ([terms, observed('Swoop Aerospace')], {}),
            ([terms, observed('JigSpace is not in the cohort')], {}),
            ([terms, observed('JigSpace', url=URL + '?copy=1')], {}),
            ([terms, observed('JigSpace', retrieved_on='2026-12-10')], {}),
            ([terms, observed('JigSpace', acquisition='search_result')], {}),
            ([terms, observed('JigSpace', acquisition='reviewer_paraphrase')], {}),
            ([observed(TERMS, url=URL + '#terms'), heading], {}),
            ([observed(TERMS, acquisition='search_result'), heading], {}),
            ([observed(TERMS.replace('$75,000', '$750,000')), heading], {}),
            ([observed(TERMS.replace('received', 'would receive')), heading], {}),
            ([terms, heading], {'name': 'swoop aerospace'}),
            ([terms, heading], {'host': 'other.example'}),
        ):
            with self.subTest(captures=captures, args=args):
                signals = [s for document in replay(captures, **args)
                           for o in document['observations'] for s in o['signals']]
                self.assertNotIn('accelerator_cohort_safe_context', signals)

    def test_issuer_series_a_and_other_reviewed_cohort_cues_still_classify(self):
        series, = replay([observed(
            'JigSpace has raised AUD$6 million in a Series A funding round.',
            url='https://www.jig.com/blog/announcing-our-aud-6-million-series-a-funding',
        )])
        self.assertEqual(series['bucket'], 'round_lead')
        self.assertEqual(series['observations'][0]['signals'], ['round_mention'])
        cohort, = replay([observed(
            'FounderLab’s first round of scale-ups includes JigSpace and Bright Labs. '
            'Each participating company will receive a minimum of $50,000 in capital as part of a six-month accelerator programme.',
            url='https://other.example/first-cohort',
        )])
        self.assertEqual(cohort['bucket'], 'context')
        self.assertEqual(cohort['observations'][0]['signals'], ['programme_capital_commitment'])
