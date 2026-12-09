"""Keep a cited extension separate from earlier and cumulative amounts."""
import unittest

from scripts.company_metadata_funding import saved_results

URL = 'https://sosv.com/carv-is-the-fitbit-for-your-ski-boot/'
EXCERPT = ('TechCrunch reports that Carv raised $5.1M to complete a series A round '
           'spearheaded by games-industry venture capital firm Hiro Capital.')
SIGNAL = 'investor_round_completion_context'


def capture(excerpt=EXCERPT, *, url=URL, acquisition='page_excerpt'):
    return dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')


def cases():
    return [
        (capture(url=URL + '?ref=repost'), 'getcarv.com', 'carv'),
        (capture(url=URL.replace('sosv.com', 'outside.example')), 'getcarv.com', 'carv'),
        (capture(), 'carv.io', 'carv'),
        (capture(), 'getcarv.com', 'carve'),
        (capture(acquisition='reviewer_paraphrase'), 'getcarv.com', 'carv'),
        (capture(acquisition='search_result'), 'getcarv.com', 'carv'),
        (capture('Featured article — ' + EXCERPT), 'getcarv.com', 'carv'),
        (capture(EXCERPT + ' Correction: the completion was not announced.'), 'getcarv.com', 'carv'),
        (capture(EXCERPT.replace('$5.1M', 'US$5.1M')), 'getcarv.com', 'carv'),
        (capture(EXCERPT.replace('raised', 'expects to raise')), 'getcarv.com', 'carv'),
        (capture('The company has raised $10.9M in total.'), 'getcarv.com', 'carv'),
        (capture('Carv closed a Series A funding round.', url='https://getcarv.com/news/series-a/'),
         'getcarv.com', 'carv'),
    ]


class InvestorExtensionCompletionTests(unittest.TestCase):
    def test_saved_funding_excerpt_is_deduped_and_retained_for_review_only(self):
        row, = saved_results([capture(), capture()], 'getcarv.com', {'carv'})
        self.assertFalse(row['on_issuer_host'])
        self.assertEqual(row['bucket'], 'context')
        self.assertTrue(row['review_required'])
        obs, = row['observations']
        self.assertEqual(obs['bucket'], 'context')
        self.assertEqual(obs['signals'], [SIGNAL])
        self.assertEqual(set(obs), {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_other_source_identity_provenance_and_financing_stay_separate(self):
        for evidence, host, name in cases():
            with self.subTest(evidence=evidence, host=host, name=name):
                row, = saved_results([evidence], host, {name})
                self.assertNotIn(SIGNAL, row['observations'][0]['signals'])
        row, = saved_results([cases()[-1][0]], 'getcarv.com', {'carv'})
        self.assertEqual(row['bucket'], 'round_lead')
        self.assertEqual(row['observations'][0]['signals'], ['round_mention'])
