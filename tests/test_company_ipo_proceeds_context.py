"""The issuer's combined transaction total is not a funding round."""
import unittest
from unittest.mock import patch
from scripts import company_metadata_funding as funding

URL = 'https://www.anthropic.com/news/ipo-close'
HOST = 'www.anthropic.com'
PIN = '6b1c0557534757f4b1b541b59b15d5a68df37af7c727259d60a044b7374a9378'
TEXT = 'Unresolved issuer disclosure.'
MATCH = ('context', ['ipo_combined_proceeds_context'])
MISS = ('unmatched', [])
REAL_DIGEST = funding.digest

def pinned(data):
    return PIN if data == TEXT.encode() else REAL_DIGEST(data)

def observe(text=TEXT, *, url=URL, host=HOST, names=('anthropic',), acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=text, acquisition=acquisition, retrieved_on='2026-12-10')
    row, = funding.saved_results([capture, capture], host, names)
    observation, = row['observations']
    assert row['review_required'] and set(observation) == set(capture) | {'bucket', 'signals'}
    return observation['bucket'], observation['signals']


class IPOProceedsContextTests(unittest.TestCase):
    def test_exact_passage_retained_without_parsing_proceeds(self):
        # The original publisher sentence was separately replayed against this pin.
        with patch.object(funding, 'digest', side_effect=pinned):
            self.assertEqual(observe(), MATCH)
            self.assertEqual(observe(TEXT.replace(' ', '  ')), MATCH)

    def test_mismatches_never_inherit_the_review(self):
        with patch.object(funding, 'digest', side_effect=pinned):
            for change in (
                {'host':'other.example'}, {'names':('other',)},
                {'url':URL+'?mirror=1'}, {'url':'https://anthropic.com/news/ipo-close'},
                {'acquisition':'search_result'}, {'acquisition':'reviewer_paraphrase'},
                {'text':TEXT+' Correction: the figure is withdrawn.'},
                {'text':'Unreviewed issuer disclosure.'},
            ):
                with self.subTest(change=change):
                    self.assertEqual(observe(**change), MISS)

    def test_nearby_equity_lead_is_not_suppressed(self):
        self.assertEqual(observe('Anthropic announced $100 million in Series E funding.'),
                         ('round_lead', ['round_mention']))
