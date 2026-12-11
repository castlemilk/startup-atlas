"""Saved grantor documents: retain award and included increment, never equity."""

import unittest

from scripts.company_metadata_funding import saved_results

ORIGINAL_URL = ('https://arena.gov.au/news/'
                'batteries-on-wheels-unlocking-value-for-customers-through-smarter-charging/')
EXPANSION_URL = ('https://arena.gov.au/news/'
                 'arena-expands-amber-project-to-accelerate-vehicle-to-grid-rollout-in-australia/')
ORIGINAL = ('has today announced $3.2 million in funding to Amber Electric (Amber) to trial '
            'battery electric vehicle (BEV) smart charging')
EXPANSION = ('ARENA is providing an additional $13.6 million in funding to expand Amber’s EV charging '
             'project, bringing total funding to $16.8 million')


def observation(excerpt, url=EXPANSION_URL, *, name='amber electric',
                host='www.amber.com.au', acquisition='page_excerpt'):
    document, = saved_results([{
        'url': url, 'excerpt': excerpt, 'acquisition': acquisition, 'retrieved_on': '2026-12-11',
    }], host, {name})
    assert document['review_required']
    return document['observations'][0]


class PublicGrantContextTests(unittest.TestCase):
    def test_both_saved_announcements_stay_out_of_equity_and_keep_amount_roles_distinct(self):
        for excerpt, url, signal in (
            (ORIGINAL, ORIGINAL_URL, 'original_grant_context'),
            (EXPANSION, EXPANSION_URL, 'grant_increment_included_in_total'),
        ):
            with self.subTest(url=url):
                result = observation(excerpt.replace(' in funding ', '  in funding  '), url)
                self.assertEqual(result['bucket'], 'context')
                self.assertEqual(result['signals'], ['grant_or_public_support', signal])
                self.assertEqual(set(result), {'bucket', 'signals', 'url', 'excerpt', 'acquisition', 'retrieved_on'})

    def test_exact_grant_scope_cannot_transfer_or_claim_payment(self):
        for excerpt, kwargs in (
            (EXPANSION, {'url': ORIGINAL_URL}),
            (EXPANSION, {'url': EXPANSION_URL + '?copy=1'}),
            (EXPANSION, {'host': 'elsewhere.example'}),
            (EXPANSION, {'name': 'amber'}),
            (EXPANSION, {'acquisition': 'search_result'}),
            (EXPANSION, {'acquisition': 'reviewer_paraphrase'}),
            (EXPANSION.replace('additional', 'paid'), {}),
            (EXPANSION.replace('$16.8 million', '$18.6 million'), {}),
            ('Amber’s $7.7 million project will provide insight into the scalability of its initiative', {'url': ORIGINAL_URL}),
            ('Amber Electric Pty Ltd: committed A$16,752,017; provided A$996,656, excluding GST.', {
                'url': 'https://arena.gov.au/assets/2026/11/ARENA-Annual-Report-2025-26.pdf#page=107',
                'acquisition': 'reviewer_paraphrase',
            }),
        ):
            with self.subTest(excerpt=excerpt, kwargs=kwargs):
                result = observation(excerpt, **kwargs)
                self.assertEqual((result['bucket'], result['signals']), ('unmatched', []))

    def test_generic_grant_and_independent_equity_keep_their_existing_signals(self):
        grant = observation('ARENA announced a $900,000 grant to Another Company.',
                            'https://arena.gov.au/news/another-project/', name='another company')
        equity = observation('Amber Electric closed an AUD$2.5 million seed round.',
                             'https://www.amber.com.au/blog/seed')
        self.assertEqual((grant['bucket'], grant['signals']), ('context', ['grant_or_public_support']))
        self.assertEqual((equity['bucket'], equity['signals']),
                         ('early_round_lead', ['round_mention', 'early_stage_mention']))
