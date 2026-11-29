"""Offline replay: an earlier portfolio investment is not the later round."""
import unittest

from scripts.company_metadata_funding import saved_results
from scripts.stage_early_investments import name_key

RETROSPECTIVE = (
    'https://ventures.uq.edu.au/blog/2026/06/'
    'nextgen-investment-associate-program-launches-applications-2026'
)
EXCERPT = (
    "Blunge was our second ever investment as a fund, and 12 months later they've "
    "raised a substantial pre-seed round to create an AI Design Agent"
)
SIGNAL = 'investor_retrospective_later_round'


def replay(excerpt=EXCERPT, *, url=RETROSPECTIVE, acquisition='page_excerpt',
           name='Blunge', host='www.blunge.ai'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-11-29')
    result, = saved_results([capture], host, [name_key(name)])
    return result


class InvestorRetrospectiveTests(unittest.TestCase):
    def test_blunge_miss_surfaces_only_a_review_lead(self):
        result = replay()
        self.assertEqual(result['bucket'], 'early_round_lead')
        self.assertTrue(result['review_required'])
        self.assertFalse(result['on_issuer_host'])
        observation, = result['observations']
        self.assertEqual(observation['signals'], ['round_mention', 'early_stage_mention', SIGNAL])
        self.assertEqual(set(observation), {
            'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals',
        })

    def test_does_not_bind_another_issuer_or_infer_a_round_from_backing(self):
        for candidate in (
            replay(name='NextGen Ventures'),
            replay(acquisition='search_result'),
            replay(acquisition='reviewer_paraphrase'),
            replay(EXCERPT.replace('Blunge was', 'Blunge and OtherCo were')),
            replay(EXCERPT.replace("they've", "OtherCo says they've")),
            replay(EXCERPT.replace('and 12 months later', 'and after mentoring OtherCo, 12 months later')),
            replay(EXCERPT.replace("they've raised", "they hope to raise")),
            replay(EXCERPT.replace("they've raised", "they haven't raised")),
            replay(EXCERPT.replace("they've raised", "they've closed a first tranche toward")),
            replay(EXCERPT.replace('pre-seed round', 'pre-seed round for another startup')),
            replay(EXCERPT + ' if the financing closes.'),
            replay(EXCERPT + '. The round did not close.'),
            replay(EXCERPT + ' but the funding was never secured.'),
            replay(EXCERPT + ' denied by company founders.'),
            replay(EXCERPT + '?'),
            replay('Blunge was our second ever investment as a fund.'),
        ):
            self.assertNotEqual(candidate['bucket'], 'early_round_lead', candidate)
            self.assertNotIn(SIGNAL, candidate['observations'][0]['signals'])

    def test_primary_positive_and_prize_control_are_unchanged(self):
        positive = replay(
            'TRaCE and Investible have co-invested in CounterCurrent’s $1.2M pre-seed round',
            url='https://countercurrent.ai/news/2026-02-12-preseedround/',
            name='CounterCurrent', host='countercurrent.ai',
        )
        self.assertEqual(positive['bucket'], 'early_round_lead')
        self.assertNotIn(SIGNAL, positive['observations'][0]['signals'])
        prize = replay(
            '1st Place Winner: Blunge',
            url='https://ventures.uq.edu.au/article/2024/10/'
                'blunge-takes-home-top-prize-ilab-accelerator-program',
        )
        self.assertEqual(prize['bucket'], 'unmatched')
