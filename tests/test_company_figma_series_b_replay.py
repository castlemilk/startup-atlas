"""Capture the first-person Series B notice without duplicating its recap."""
import unittest

from scripts import company_metadata_funding as funding


BASE = 'https://www.figma.com/blog/'
SERIES_B = BASE + 'figma-raises-usd25mm-series-b/'
RECAP = BASE + 'figma-year-in-review-2018/'
SERIES_C = BASE + 'figma-series-c/'
ORIGINAL = 'we raised a $25 million Series B'
RECAP_TEXT = 'We also raised our $25 million Series B at the start of the year'
DIRECT_C = 'Figma announces a $40 million Series C funding round led by Sequoia'


class FigmaSeriesBReplayTest(unittest.TestCase):
    def replay(self, *sources, host='www.figma.com', name='figma'):
        captures = [dict(url=url, excerpt=excerpt, acquisition=source, retrieved_on='2026-12-12')
                    for url, excerpt, source in sources]
        out = funding.saved_results(captures + captures, host, (name,))
        for doc in out:
            row, = doc['observations']
            self.assertTrue(doc['review_required'])
            self.assertEqual(set(row), set(captures[0]) | {'bucket', 'signals'})
        return {d['url']: d['observations'][0] for d in out}

    def test_original_notice_reaches_review_and_nearby_controls_are_unchanged(self):
        rows = self.replay((SERIES_B, ORIGINAL, 'page_excerpt'),
                           (RECAP, RECAP_TEXT, 'page_excerpt'),
                           (SERIES_C, DIRECT_C, 'page_excerpt'))
        self.assertEqual(rows[SERIES_B]['bucket'], 'round_lead')
        self.assertEqual(rows[SERIES_B]['signals'], ['round_mention', 'issuer_first_person_round'])
        self.assertEqual(rows[RECAP]['bucket'], 'unmatched')
        self.assertEqual(rows[SERIES_C]['bucket'], 'round_lead')
        self.assertEqual(rows[SERIES_C]['signals'], ['round_mention'])

    def test_inexact_identity_source_and_forward_looking_text_are_not_promoted(self):
        for url, content, acquisition, kwargs in (
            (RECAP, ORIGINAL, 'page_excerpt', {}),
            (SERIES_B, ORIGINAL, 'search_result', {}),
            (SERIES_B, ORIGINAL, 'reviewer_paraphrase', {}),
            (SERIES_B, ORIGINAL, 'page_excerpt', {'host': 'example.com'}),
            (SERIES_B, ORIGINAL, 'page_excerpt', {'name': 'other'}),
            (SERIES_B, ORIGINAL.replace('raised', 'hope to raise'), 'page_excerpt', {}),
            (SERIES_B, ORIGINAL + ' (correction: the round never closed)', 'page_excerpt', {}),
        ):
            with self.subTest(url=url, content=content, acquisition=acquisition, kwargs=kwargs):
                self.assertNotIn('issuer_first_person_round',
                                 self.replay((url, content, acquisition), **kwargs)[url]['signals'])
