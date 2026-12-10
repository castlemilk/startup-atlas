"""Saved JigSpace investor paragraphs are historical leads, never new rounds."""
import unittest

from scripts.company_metadata_funding import saved_results

SIGNAL = 'investor_prior_financing_context'
RAMPERSAND_URL = 'https://rampersand.substack.com/p/rampersand-investment-notes-jigspace-1d5'
RAMPERSAND = (
    'Rampersand first invested in JigSpace in 2018, after the team met Zac and Numa a '
    'year earlier, and went on to lead its seed round in 2020, . I hadn’t yet joined '
    'Rampersand, but I first met them during the Mel18 Startmate cohort (around the same '
    'time) and quickly understood these were founders with unique insight, insatiable '
    'curiosity and deep experience in game development and scientific visualisation — '
    'coupled with a genuine passion for bringing the world’s information to life in 3D.'
)
INVESTIBLE_URL = 'https://www.investible.com/blog/jigspace-raises-5m-investible-rampersand-vulpes'
INVESTIBLE = (
    'Investible’s continued investment in JigSpace follows our Early Stage Fund 1 seed '
    'investment in 2019 and Series A investment in 2021, and is supported by investment '
    'from members of our syndicate, Club Investible. Participating alongside us in this '
    'round is Rampersand and Vulpes Investment Management.'
)
CURRENT_SERIES_A = (
    'As exciting as it is when we find a new gem of a company to invest in, one of my '
    'favourite things is leading a follow on round into a company that is doing '
    'incredible things. JigSpace’s Series A is a huge validation of one of Australia’s '
    'most ambitious companies that is gaining global attention from the likes of Apple '
    'and Snapchat. We couldn’t be more pleased for Zac, Numa and the entire team on their '
    'latest milestone.'
)
PROFILE = (
    'Since our initial investment in the Melbourne-based duo of Zac Duff and Numa '
    'Bertron, the JigSpace team has grown into a market-leading force in the augmented '
    'reality industry. Over the past year, the company has doubled their monthly active '
    'B2B users, with more than 300,000 Jigs (interactive 3D model presentations used for '
    'product visualisation, design, marketing, training, and more) created on the '
    'platform in 83 countries.'
)


def replay(url, excerpt, *, host='www.jig.com', names=('jigspace',), acquisition='page_excerpt', dates=None):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-10')
    if dates:
        capture['dates'] = dates
    doc, = saved_results([capture, capture], host, names)
    row, = doc['observations']
    return doc, row, capture


class JigSpacePriorFinancingTests(unittest.TestCase):
    def test_both_history_paragraphs_are_context_without_inferred_terms(self):
        for url, excerpt, published in (
            (RAMPERSAND_URL, RAMPERSAND, '2021-07-01'),
            (INVESTIBLE_URL, INVESTIBLE, '2023-04-14'),
            (INVESTIBLE_URL.replace('https://www.', 'https://'), INVESTIBLE, '2023-04-14'),
        ):
            with self.subTest(url=url):
                doc, row, original = replay(url, excerpt, dates={'published': published})
                self.assertTrue(doc['review_required'])
                self.assertFalse(doc['on_issuer_host'])
                self.assertEqual(doc['bucket'], 'context')
                self.assertEqual(row, dict(original, dates={'published': {'value': published, 'precision': 'day'}},
                                           bucket='context', signals=[SIGNAL]))

    def test_context_does_not_transfer_to_unreviewed_matches(self):
        for url, excerpt, overrides in (
            (RAMPERSAND_URL, RAMPERSAND, {'host': 'namesake.example'}),
            (RAMPERSAND_URL, RAMPERSAND, {'names': ('jig space tools',)}),
            (RAMPERSAND_URL + '?copy=1', RAMPERSAND, {}),
            (RAMPERSAND_URL, RAMPERSAND.replace('2020', '2022'), {}),
            (RAMPERSAND_URL, RAMPERSAND, {'acquisition': 'search_result'}),
            (INVESTIBLE_URL, INVESTIBLE, {'acquisition': 'reviewer_paraphrase'}),
            (INVESTIBLE_URL, PROFILE, {}),
            (RAMPERSAND_URL, 'I hadn’t' + RAMPERSAND.split('. I hadn’t', 1)[1], {}),
            (INVESTIBLE_URL, INVESTIBLE + ' Update: no round closed.', {}),
            (INVESTIBLE_URL.replace('investible.com', 'namesake.example'), INVESTIBLE, {}),
        ):
            with self.subTest(url=url, overrides=overrides):
                _, row, _ = replay(url, excerpt, **overrides)
                self.assertNotIn(SIGNAL, row['signals'])

    def test_current_series_a_is_still_a_round_lead(self):
        doc, row, _ = replay(RAMPERSAND_URL, CURRENT_SERIES_A)
        self.assertEqual(doc['bucket'], 'round_lead')
        self.assertEqual(row['signals'], ['round_mention'])

    def test_an_independent_issuer_close_still_goes_to_review(self):
        _, row, _ = replay('https://www.jig.com/news/funding', 'JigSpace closed its Series A funding round.')
        self.assertEqual(row['bucket'], 'round_lead')
        self.assertNotIn(SIGNAL, row['signals'])
