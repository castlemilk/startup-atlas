"""Replay one saved accelerator alumni update without transferring attribution."""

import unittest

from scripts.company_metadata_funding import saved_results

URL = 'https://www.startmate.com/writing/october-2022-monthly-update'
HOST = 'www.amber.com.au'
AMBER = ('Amber (MEL18) has raised $13.4M from NRMA, Commonwealth Bank and '
         'Square Peg to give customers access to real-time wholesale electricity prices.')


def observation(excerpt=AMBER, *, url=URL, source='page_excerpt',
                host=HOST, name='amber electric'):
    result, = saved_results([{
        'url': url, 'excerpt': excerpt, 'acquisition': source, 'retrieved_on': '2026-12-11',
    }], host, {name})
    assert result['review_required']
    return result['observations'][0]


class AcceleratorAlumniFinancingContextTests(unittest.TestCase):
    def test_exact_saved_amber_statement_is_review_context_only(self):
        result = observation(AMBER.replace(' has raised ', '  has raised   '))
        self.assertEqual(result['bucket'], 'context')
        self.assertEqual(result['signals'], ['accelerator_alumni_financing_context'])
        self.assertFalse({'amount', 'currency', 'dates', 'round_extension_amounts', 'participants'} & result.keys())

    def test_cannot_transfer_claim_to_another_cohort_company_or_edited_capture(self):
        for kwargs in (
            {'name': 'clipboard'},
            {'name': 'amber'},
            {'host': 'unrelated.example'},
            {'url': URL + '?copy=1'},
            {'source': 'search_result'},
            {'source': 'reviewer_paraphrase'},
            {'excerpt': AMBER.replace('has raised', 'hopes to raise')},
            {'excerpt': AMBER.replace('$13.4M', 'A$13.4M')},
            {'excerpt': AMBER + ' The proposed round never closed.'},
            {'excerpt': ('Clipboard (SYD20) has raised $3.1M to continue to help '
                         'schools effectively manage extracurricular activities.')},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(observation(**kwargs)['bucket'], 'unmatched')

    def test_independent_issuer_seed_announcement_remains_a_lead(self):
        result = observation('Amber Electric closed an AUD$2.5 million seed round.',
                             url='https://www.amber.com.au/blog/seed')
        self.assertEqual((result['bucket'], result['signals']),
                         ('early_round_lead', ['round_mention', 'early_stage_mention']))
