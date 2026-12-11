"""Separate a reported 5B round total from an investor's own cheque."""

import unittest

from scripts.company_metadata_funding import saved_results

AES = ('https://www.prnewswire.com/news-releases/'
       'aes-and-5b-accelerating-worlds-transition-to-solar-energy-301102760.html')
EXCERPT = ('Following a US $8.6 million investment round that included AES, '
           '5B joins a growing portfolio')
SERIES_B = 'https://5b.co/discover/news/5b-closes-aud55-million-series-b-funding'
ARENA = 'https://arena.gov.au/news/homegrown-pioneer-first-project-funded-for-solar-sunshot/'


def observation(excerpt=EXCERPT, url=AES, *, host='5b.co', name='5b', acquisition='page_excerpt'):
    document, = saved_results([{
        'url': url, 'excerpt': excerpt, 'acquisition': acquisition, 'retrieved_on': '2026-12-11',
    }], host, {name})
    assert document['review_required']
    return document['observations'][0]


class InvestorAnnouncedRoundTotalTests(unittest.TestCase):
    def test_pinned_passage_promotes_only_a_review_lead(self):
        o = observation(EXCERPT.replace('investment round', 'investment  round'))
        self.assertEqual(o['bucket'], 'round_lead')
        self.assertEqual(o['signals'], ['round_mention', 'investor_announced_round_total'])
        self.assertEqual(set(o), {'bucket', 'signals', 'excerpt', 'url', 'acquisition', 'retrieved_on'})

    def test_requires_exact_identity_document_digest_and_page_excerpt(self):
        for change in (
            {'name': 'other 5b'}, {'host': 'other.example'}, {'url': AES + '?copy=1'},
            {'acquisition': 'reviewer_paraphrase'}, {'acquisition': 'search_result'},
            {'excerpt': EXCERPT.replace('included AES', 'was funded entirely by AES')},
            {'excerpt': EXCERPT.replace('$8.6', '$86')},
        ):
            with self.subTest(change=change):
                o = observation(**change)
                self.assertNotIn('investor_announced_round_total', o['signals'])
                self.assertNotEqual(o['bucket'], 'round_lead')

    def test_independent_series_b_and_public_programme_keep_their_prior_dispositions(self):
        b = observation('5B closes AUD55 million Series B funding round with AUD20 million bp ventures investment',
                        SERIES_B)
        self.assertEqual((b['bucket'], b['signals']), ('round_lead', ['round_mention']))
        a = observation('5B was selected for funding from the Australian Government’s $1 billion Solar Sunshot Program.',
                        ARENA, acquisition='reviewer_paraphrase')
        self.assertEqual((a['bucket'], a['signals']), ('unmatched', []))
