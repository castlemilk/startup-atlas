"""Saved evidence replay for Loam Bio's seed retrospective."""
import unittest

from scripts.company_metadata_funding import saved_results
from scripts.stage_early_investments import name_key

ARCHIVE = (
    'https://www.cefc.com.au/media/media-release/'
    'using-microbes-to-accelerate-carbon-removal-loam-bio-raises-aud-40m-series-a/'
)
EXCERPT = ('Since founding in 2019 and raising a AUD $10 million seed round led by '
           'Horizons Ventures in early 2020, Loam has:')
HOST = 'www.loambio.com'
COMPANY = 'Loam Bio'


def replay(excerpt=EXCERPT, *, url=ARCHIVE, source='page_excerpt', name=COMPANY, host=HOST):
    capture = {'url': url, 'excerpt': excerpt, 'acquisition': source,
               'retrieved_on': '2026-11-29'}
    result, = saved_results([capture], host, [name_key(name)])
    return result


class ArchivedFundingRetrospectives(unittest.TestCase):
    def test_verified_archived_issuer_words_surface_a_historical_seed_lead(self):
        result = replay(EXCERPT.replace(' seed ', '   seed '))
        self.assertEqual(result['bucket'], 'early_round_lead')
        self.assertFalse(result['on_issuer_host'])
        self.assertTrue(result['review_required'])
        observation, = result['observations']
        self.assertIn('archived_issuer_retrospective', observation['signals'])
        self.assertNotIn('dates', observation)
        self.assertNotIn('amount', observation)

    def test_no_promotion_for_wrong_source_identity_or_changed_words(self):
        for candidate in (
            replay(url=ARCHIVE.replace('www.cefc.com.au', 'archive.example')),
            replay(url=ARCHIVE + '?copy=1'),
            replay(source='search_result'),
            replay(source='reviewer_paraphrase'),
            replay(name='SoilCQuest'),
            replay(host='soilcquest.org.au'),
            replay(EXCERPT.replace('raising', 'seeking')),
            replay(EXCERPT + ' The round did not complete.'),
        ):
            self.assertNotEqual(candidate['bucket'], 'early_round_lead')

    def test_an_ordinary_issuer_seed_statement_still_qualifies(self):
        result = replay('Loam Bio closed a seed round.', url='https://www.loambio.com/resources/seed/')
        self.assertEqual(result['bucket'], 'early_round_lead')
        self.assertNotIn('archived_issuer_retrospective', result['observations'][0]['signals'])


if __name__ == '__main__':
    unittest.main()
