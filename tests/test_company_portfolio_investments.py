"""Offline replay of investor portfolio cards, not funding-round records."""
import unittest

from scripts.company_metadata_funding import saved_results
from scripts.stage_early_investments import name_key

RAINSTICK = 'https://www.mseq.vc/portfolio/rainstick'
EXCERPT = 'Rainstick | Invested | April 2023 | Website | https://rainstick.com.au/'
SIGNAL = 'investor_portfolio_backing'


def replay(excerpt=EXCERPT, *, url=RAINSTICK, name='Rainstick', host='www.rainstick.com.au',
           acquisition='page_excerpt', retrieved_on='2026-11-29'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on=retrieved_on)
    result, = saved_results([capture], host, [name_key(name)])
    return result


class InvestorPortfolioTests(unittest.TestCase):
    def test_rainstick_card_is_review_only_backing_context(self):
        result = replay()
        self.assertTrue(result['review_required'])
        self.assertFalse(result['on_issuer_host'])
        self.assertEqual(result['bucket'], 'context')
        observation, = result['observations']
        self.assertIn(SIGNAL, observation['signals'])
        self.assertEqual(set(observation), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_neighboring_portfolio_card_stays_with_its_own_company(self):
        url = 'https://www.mseq.vc/portfolio/advanced-navigation'
        excerpt = 'Advanced Navigation | Invested | October 2019 | Website | https://www.advancednavigation.com/'
        valid = replay(excerpt, url=url, name='Advanced Navigation', host='www.advancednavigation.com')
        self.assertEqual(valid['bucket'], 'context')
        self.assertIn(SIGNAL, valid['observations'][0]['signals'])
        self.assertNotIn(SIGNAL, replay(excerpt, url=RAINSTICK)['observations'][0]['signals'])
        self.assertNotIn(SIGNAL, replay(EXCERPT, url=url)['observations'][0]['signals'])

    def test_similar_text_does_not_promote_unattributed_or_prospective_evidence(self):
        for candidate in (
            replay(url='https://www.mseq.vc/portfolio'),
            replay(url=RAINSTICK.replace('www.mseq.vc', 'copy.example')),
            replay(url=RAINSTICK + '?company=advanced-navigation'),
            replay(url=RAINSTICK + '#related'),
            replay(host='www.mseq.vc'),
            replay(host='rainstickshower.com'),
            replay(EXCERPT.replace('rainstick.com.au', 'another.example')),
            replay(EXCERPT + 'portfolio/another-company'),
            replay('Rainstick | Invested | April 2023'),
            replay(name='RainStick Showers', host='rainstickshower.com'),
            replay(acquisition='search_result'),
            replay(acquisition='reviewer_paraphrase'),
            replay(EXCERPT.replace('Invested', 'Plans to invest')),
            replay(EXCERPT.replace('Invested', 'Not invested')),
            replay(EXCERPT.replace('April 2023', 'December 2026')),
            replay(EXCERPT.replace('April 2023', 'April 2023 or July 2023')),
            replay(EXCERPT + ' | Advanced Navigation'),
            replay(EXCERPT + ' Relationship denied.'),
        ):
            self.assertNotIn(SIGNAL, candidate['observations'][0]['signals'])
            self.assertNotIn(candidate['bucket'], ('early_round_lead', 'round_lead', 'mixed_financing_lead'))

    def test_normal_announced_funding_still_qualifies(self):
        countercurrent = replay(
            'TRaCE and Investible have co-invested in CounterCurrent’s $1.2M pre-seed round',
            url='https://countercurrent.ai/news/2026-02-12-preseedround/',
            name='CounterCurrent', host='countercurrent.ai',
        )
        self.assertEqual(countercurrent['bucket'], 'early_round_lead')
        self.assertNotIn(SIGNAL, countercurrent['observations'][0]['signals'])
