"""The exact unnamed issuer disclosure is a review-only lead."""
import unittest
from unittest.mock import patch
from scripts import company_metadata_funding as funding

URL = 'https://employmenthero.com/blog/employment-hero-unicorn-status-acquires-keypay/'
HOST = 'employmenthero.com'
PIN = '2a8ce8079f4c15946d0a429af452095d95bf8180336297b7002288f1195833de'
FIXTURE = 'We closed another funding round, supported by several returning investors.'
LEAD = ('round_lead', ['round_mention', 'issuer_unnamed_round'])


def replay(excerpt=FIXTURE, *, url=URL, host=HOST, names=('employment hero',), acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-10')
    report, = funding.saved_results([capture, capture], host, names)
    observation, = report['observations']
    assert report['review_required']
    assert set(observation) == set(capture) | {'bucket', 'signals'}
    return observation['bucket'], observation['signals']


class UnnamedIssuerFinancingTests(unittest.TestCase):
    def test_exact_paragraph_only(self):
        digest = funding.digest
        with patch.object(funding, 'digest', side_effect=lambda x: PIN if x == FIXTURE.encode() else digest(x)):
            self.assertEqual(replay(), LEAD)
            self.assertEqual(replay(FIXTURE.replace(' ', '  ')), LEAD)
            for change in (
                {'url': URL+'?source=other'}, {'url': URL.replace(HOST,'other.example')},
                {'host': 'other.example'}, {'names': ('other',)}, {'acquisition': 'search_result'},
                {'acquisition': 'reviewer_paraphrase'}, {'excerpt': FIXTURE.replace('closed','discussed')},
                {'excerpt': FIXTURE+' It was later cancelled.'},
                {'excerpt': 'We acquired another company this quarter.'},
                {'excerpt': 'We have raised $445 million since inception.'},
            ):
                with self.subTest(change=change):
                    self.assertNotIn('issuer_unnamed_round', replay(**change)[1])

    def test_ordinary_named_series_unaffected(self):
        self.assertEqual(replay('Employment Hero raises A$75 million in a Series C round.'),
                         ('round_lead', ['round_mention']))
