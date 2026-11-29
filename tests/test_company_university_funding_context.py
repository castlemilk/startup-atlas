"""Replay exact saved RossOps evidence without inventing a financing event."""
import unittest

from scripts.company_metadata_funding import saved_results

PROFILE = 'https://www.auckland.ac.nz/en/news/2026/05/11/nip-member-profile-loic-estier-rossops.html'
PRIZE = 'https://www.auckland.ac.nz/en/news/2024/10/17/innovating-until-the-cows-come-home.html'
EXCERPT = 'The team started out in late 2024 and raised $1 million shortly after.'
SIGNAL = 'university_fundraising_context'


def replay(excerpt=EXCERPT, *, url=PROFILE, acquisition='page_excerpt',
           host='rossops.com', name='rossops'):
    capture = {'url': url, 'excerpt': excerpt, 'acquisition': acquisition,
               'retrieved_on': '2026-11-29'}
    result, = saved_results([capture], host, {name})
    return result


class UniversityFundingContextTests(unittest.TestCase):
    def test_exact_subject_bound_saved_passage_only_surfaces_context(self):
        result = replay(EXCERPT.replace(' and ', '   and '))
        self.assertEqual(result['bucket'], 'context')
        self.assertTrue(result['review_required'])
        self.assertFalse(result['on_issuer_host'])
        observation, = result['observations']
        self.assertEqual(observation['signals'], [SIGNAL])
        self.assertEqual(set(observation), {
            'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals',
        })

    def test_no_general_pronoun_or_site_promotion(self):
        for result in (
            replay(url=PRIZE),
            replay(url=PROFILE + '?copy=1'),
            replay(url=PROFILE.replace('www.auckland.ac.nz', 'external.example')),
            replay(url=PROFILE.replace('loic-estier', 'someone-else')),
            replay(acquisition='search_result'),
            replay(acquisition='reviewer_paraphrase'),
            replay(host='rossops.example'),
            replay(name='ross operations'),
            replay(EXCERPT.replace('raised', 'sought')),
            replay(EXCERPT + ' That figure was withdrawn.'),
            replay('Second place and $15,000 went to the ROSS team.', url=PRIZE),
            replay('Fund I portfolio: RossOps, another company.', url='https://phaseone.ventures/'),
        ):
            self.assertNotIn(SIGNAL, result['observations'][0]['signals'])
            self.assertNotIn(result['bucket'], ('early_round_lead', 'round_lead'))

    def test_explicit_issuer_seed_remains_a_round_lead(self):
        result = replay('RossOps closed a seed round.', url='https://rossops.com/news/seed')
        self.assertEqual(result['bucket'], 'early_round_lead')
        self.assertNotIn(SIGNAL, result['observations'][0]['signals'])


if __name__ == '__main__':
    unittest.main()
