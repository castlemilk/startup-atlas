"""Do not attribute an earlier round's figure to an unpriced extension."""
import unittest
from unittest.mock import patch

from scripts import company_metadata_funding as funding

HOST = 'deepgram.com'
URL = 'https://deepgram.com/blog/voice-ai-infrastructure-leader-deepgram-to-establish-apac-headquarters-in-singapore-following-strategic-investment-from-edbi'
PIN = 'c800bba9f15554dfef617b4f3b23d6d43f2e4deaf670d5b69cf8b2c43e0dff34'
FIXTURE = 'EDBI joined an extension to Deepgram’s US$130 million Series C funding.'
ORIGINAL = 'Deepgram has raised US$130 million in Series C funding.'
CONTEXT = ('context', ['round_extension_context', 'prior_round_amount_context'])
LEAD = ('round_lead', ['round_mention'])
REAL_DIGEST = funding.digest


def observe(excerpt=FIXTURE, *, url=URL, host=HOST, names=('deepgram',),
            acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-10')
    document, = funding.saved_results([capture, capture], host, names)
    row, = document['observations']
    assert document['review_required'] and set(row) == set(capture) | {'bucket', 'signals'}
    return row['bucket'], row['signals']


class PriorRoundContextTests(unittest.TestCase):
    def test_exact_issuer_extension_is_context_without_an_amount(self):
        with patch.object(funding, 'digest', side_effect=self.digest):
            self.assertEqual(observe(), CONTEXT)
            self.assertEqual(observe(FIXTURE.replace(' ', '  ')), CONTEXT)

    def test_other_provenance_or_wording_cannot_inherit_decision(self):
        with patch.object(funding, 'digest', side_effect=self.digest):
            for control in (
                {'url': URL + '?alternate=1'},
                {'url': URL.replace('https://deepgram.com', 'https://other.example')},
                {'host': 'other.example'},
                {'names': ('other',)},
                {'acquisition': 'search_result'},
                {'acquisition': 'reviewer_paraphrase'},
                {'excerpt': FIXTURE.replace('130', '140')},
                {'excerpt': FIXTURE + ' The terms were revised.'},
            ):
                with self.subTest(control=control):
                    self.assertNotIn('prior_round_amount_context', observe(**control)[1])

    def test_real_round_still_a_lead_even_on_the_same_page(self):
        self.assertEqual(observe(ORIGINAL), LEAD)
        self.assertEqual(observe(
            ORIGINAL, url='https://deepgram.com/blog/press-release-deepgram-raises-series-c'
        ), LEAD)

    @staticmethod
    def digest(payload):
        return PIN if payload == FIXTURE.encode() else REAL_DIGEST(payload)


class OriginalRoundWithValuationTests(unittest.TestCase):
    url = 'https://deepgram.com/blog/press-release-deepgram-raises-series-c'
    fixture = 'Deepgram raised $130 million in Series C funding at a $1.3 billion valuation.'
    pin = '1012e2aa2464d04f2517b6b60031c1e60eb6f5699325d1580165987e91657848'

    def test_original_disclosure_recovers_only_a_review_lead(self):
        self.assertEqual(observe(self.fixture, url=self.url), ('context', ['valuation']))
        with patch.object(funding, 'digest', side_effect=self.digest):
            self.assertEqual(observe(self.fixture, url=self.url), ('round_lead', ['round_mention', 'valuation']))
            for changes in (
                {'url': self.url + '?alternate=1'},
                {'host': 'other.example'},
                {'names': ('other',)},
                {'acquisition': 'search_result'},
                {'acquisition': 'reviewer_paraphrase'},
                {'excerpt': self.fixture.replace('raised', 'did not raise')},
                {'excerpt': 'Deepgram confirmed a $1.3 billion valuation.'},
            ):
                with self.subTest(changes=changes):
                    self.assertNotEqual(observe(**(dict(excerpt=self.fixture, url=self.url) | changes))[0], 'round_lead')
            self.assertEqual(observe(ORIGINAL, url=self.url), LEAD)

    def digest(self, payload):
        return self.pin if payload == self.fixture.encode() else REAL_DIGEST(payload)
