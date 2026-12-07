"""An issuer can report one named round plus a distinct lifetime total."""
import unittest

from scripts.company_metadata_funding import classify, saved_results

SOURCE = 'https://www.attotude.com/news-updates-posts/seriesc'
# Reduced reconstruction of the AttoTude issuer release's opening; the
# unfinished dateline, legal suffix, parenthetical and sentence order matter.
OPENING = (
    'Menlo Park, CA – [Date], 2026 – AttoTude™ Inc., the developer of dielectric '
    'interconnects (i.e. non-optical links), today announced it has raised $52 million '
    'in Series C funding led by The Westly Group.'
)
INVESTORS = (
    ' The Westly Group was joined in this funding round by new strategic investors '
    'Keysight and DNX.'
)
TOTAL = " This latest investment brings AttoTude's total funding to $143 million."
MIXED = ('mixed_financing_lead', ['round_mention', 'cumulative_capital_context'])


class LatestIssuerTotalTests(unittest.TestCase):
    def test_saved_issuer_pair_is_review_only(self):
        for investor_sentence in ('', INVESTORS):
            with self.subTest(investors=bool(investor_sentence)):
                excerpt = OPENING + investor_sentence + TOTAL
                self.assertEqual(classify(excerpt, ['attotude'], issuer_source=True), MIXED)
                capture = {'url': SOURCE, 'retrieved_on': '2026-12-07',
                           'acquisition': 'page_excerpt', 'excerpt': excerpt}
                row, = saved_results([capture], 'www.attotude.com', ['attotude'])
                observation, = row['observations']
                self.assertEqual((row['bucket'], observation['signals']), MIXED)
                self.assertTrue(row['review_required'])
                for field in ('amount', 'currency', 'dates', 'stage'):
                    self.assertNotIn(field, observation)

    def test_scope_and_nearby_cases(self):
        samples = [
            ('other issuer', OPENING + TOTAL.replace('AttoTude', 'Another Company'), {}),
            ('unrelated middle', OPENING + ' Another company raised funding.' + TOTAL, {}),
            ('conditional', OPENING.replace('it has raised', 'it could raise') + TOTAL, {}),
            ('question', OPENING + TOTAL.rstrip('.') + '?', {}),
            ('historical', OPENING + TOTAL.replace('latest investment', 'prior investment'), {}),
            ('standalone total', TOTAL, {}),
            ('outside issuer', OPENING + INVESTORS + TOTAL, {'issuer_source': False}),
            ('search excerpt', OPENING + INVESTORS + TOTAL, {'search_result': True}),
        ]
        for label, text, opts in samples:
            with self.subTest(label=label):
                actual = classify(text, ['attotude'], **({'issuer_source': True} | opts))
                self.assertNotIn('cumulative_capital_context', actual[1])
        actual = classify('AttoTude announced $50 million in Series B funding.',
                          ['attotude'], issuer_source=True)
        self.assertEqual(actual, ('round_lead', ['round_mention']))
