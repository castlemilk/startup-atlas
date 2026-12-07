"""Saved issuer funding milestones must not become financing events."""
import unittest

from scripts.company_metadata_funding import saved_results


URL = 'https://www.bioptimus.com/news/bioptimus-hits-76m-funding'
HOST = 'www.bioptimus.com'
# Reduced reconstruction of the issuer paragraph; unlike the page headline
# it explicitly distinguishes the milestone from the included funding.
TOTAL = 'Bioptimus announced that it has reached a funding milestone of $76 million.'
INJECTION = 'This total includes a $41 million cash injection, led by Cathay Innovation.'
SIGNALS = ['cumulative_capital_context', 'included_cash_injection_context']


def replay(excerpt, *, url=URL, host=HOST, names=('bioptimus',), acquisition='page_excerpt'):
    result, = saved_results([dict(url=url, excerpt=excerpt, acquisition=acquisition,
                                  retrieved_on='2026-12-07')], host, names)
    observation, = result['observations']
    return result, observation


class FinancingMilestoneTests(unittest.TestCase):
    def test_literal_included_injection_is_context_not_a_round(self):
        for injection in (INJECTION, INJECTION[:-1] + ' with participation from a group of investors.'):
            with self.subTest(injection=injection):
                result, observation = replay(TOTAL + ' ' + injection)
                self.assertEqual(result['bucket'], 'context')
                self.assertEqual(observation['signals'], SIGNALS)
                self.assertTrue(result['review_required'])
                for key in ('amount', 'currency', 'dates', 'stage', 'round_extension_amounts'):
                    self.assertNotIn(key, observation)

    def test_nonmatching_or_ambiguous_sources_do_not_gain_milestone_credit(self):
        pairs = [
            ('headline total only', TOTAL, {}),
            ('injection only', INJECTION, {}),
            ('wrong issuer', TOTAL.replace('Bioptimus', 'Example Corp') + ' ' + INJECTION, {}),
            ('wrong host', TOTAL + ' ' + INJECTION, {'url': 'https://example.com/issuer-release'}),
            ('reviewer paraphrase', TOTAL + ' ' + INJECTION, {'acquisition': 'reviewer_paraphrase'}),
            ('search result', TOTAL + ' ' + INJECTION, {'acquisition': 'search_result'}),
            ('unrelated intervening sentence', TOTAL + ' Example Corp announced news. ' + INJECTION, {}),
            ('roadmap statement', TOTAL.replace('has reached', 'hopes to reach') + ' ' + INJECTION, {}),
            ('conditional close', TOTAL + ' ' + INJECTION[:-1] + ' if the parties approve.', {}),
            ('qualified participant clause', TOTAL + ' ' + INJECTION[:-1] +
             ' with participation from Example Capital subject to diligence.', {}),
            ('question', TOTAL + ' ' + INJECTION[:-1] + '?', {}),
            ('debt', TOTAL + ' ' + INJECTION.replace('cash injection', 'credit facility'), {}),
            ('quoted claim', '“' + TOTAL + ' ' + INJECTION + '”', {}),
        ]
        for case, text, options in pairs:
            with self.subTest(case=case):
                _, observation = replay(text, **options)
                self.assertFalse(set(SIGNALS) & set(observation['signals']))

    def test_distinct_named_series_still_routes_as_round_lead(self):
        result, observation = replay('Bioptimus announced $41 million in Series A funding.')
        self.assertEqual((result['bucket'], observation['signals']), ('round_lead', ['round_mention']))


if __name__ == '__main__':
    unittest.main()
