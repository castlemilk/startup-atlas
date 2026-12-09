"""Review-only recovery from CodeHS's 2015 issuer announcement."""
import unittest

from scripts import crawl
from scripts.company_metadata_funding import saved_results

URL = ('https://codehs.com/blog/whats-next-for-codehs-web-based-ap-java-'
       'better-professional-development-and-more-e8d925bd1721')
TITLE = 'CodeHS Raises $1.75m to Help More Schools Teach Coding Classes'
CLAUSE = 'we’ve raised $1.75 million in funding from a group of great investors'
SIGNAL = 'issuer_raise_unspecified_stage_context'


def capture(excerpt=TITLE, url=URL, acquisition='page_excerpt'):
    return dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')


class UntypedIssuerRaiseTest(unittest.TestCase):
    def test_real_saved_clauses_are_context_only_and_duplicate_hits_collapse(self):
        rows = saved_results([capture(), capture(), capture(CLAUSE)], 'codehs.com', {'codehs'})
        row, = rows
        self.assertTrue(row['review_required'])
        self.assertEqual(row['bucket'], 'context')
        self.assertEqual(len(row['observations']), 2)
        for observation in row['observations']:
            self.assertEqual(observation['signals'], [SIGNAL])
            self.assertEqual(set(observation),
                             {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_nearby_controls_and_unbound_evidence(self):
        for document, host, names, expected in (
            (capture(url=URL + '?copy=1'), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture(url=URL.replace('codehs.com', 'example.com')), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture(), 'www.codehs.com', {'codehs'}, 'unmatched'),
            (capture(), 'codehs.com', {'codehs labs'}, 'unmatched'),
            (capture(acquisition='search_result'), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture(acquisition='reviewer_paraphrase'), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture(TITLE.replace('1.75', '17.5')), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture(TITLE + '. Correction: no financing closed.'), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture('CodeHS seeks $1.75m to expand.'), 'codehs.com', {'codehs'}, 'unmatched'),
            (capture('CodeHS closed a Series A funding round.'), 'codehs.com', {'codehs'}, 'round_lead'),
            (capture('CodeHS is seeking funding for a Series A round.'), 'codehs.com', {'codehs'}, 'context'),
        ):
            with self.subTest(document=document, host=host, names=names):
                row, = saved_results([document], host, names)
                self.assertEqual(row['bucket'], expected)
                self.assertNotIn(SIGNAL, row['observations'][0]['signals'])

    def test_cms_publication_date_already_works_and_last_update_does_not_replace_it(self):
        subject = {'@type': 'BlogPosting', 'mainEntityOfPage': {'@type': 'WebPage', '@id': URL},
                   'datePublished': '2015-01-23T17:54:48.014Z',
                   'dateModified': '2024-11-06T16:41:18.773Z'}
        article = {'final_url': URL, 'structured_data': [subject]}
        self.assertEqual(crawl.news_publication_hint(article), ('2015-01-23', 'reported'))
        subject.pop('datePublished')
        self.assertEqual(crawl.news_publication_hint(article), ('', 'missing'))
