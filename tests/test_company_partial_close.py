"""Review separated first close and conditional aggregate, never publish either."""
import unittest

from scripts.company_metadata_funding import saved_results

HOST = 'gocardless.com'
URL = 'https://gocardless.com/en-us/blog/gocardless-secures-312m-to-accelerate-growth-in-open-banking'
# Reduced reconstruction of issuer opening and editor's note. Keep their
# different USD amounts, explicit completed first close and conditional full close.
OPENING = (
    'LONDON 12:00 GMT & NEW YORK 07:00 EST 8 February, 2022 - '
    'GoCardless, a bank payments company, announced that it has secured '
    'a Series G funding round of USD312 million, at a valuation of USD2.1 billion.'
)
NOTE = (
    'Notes to Editors The first close of USD192 million has completed. '
    'The round is expected to fully close later this year subject to regulatory approvals.'
)
SIGNAL = 'partial_close_pending_approval'


def replay(excerpt, *, acquisition='page_excerpt', url=URL, names=('gocardless',)):
    row, = saved_results(
        [dict(url=url, excerpt=excerpt, acquisition=acquisition,
              retrieved_on='2026-12-08')], HOST, names)
    observation, = row['observations']
    return row, observation


class PartialCloseTests(unittest.TestCase):
    def test_completed_first_close_and_conditional_full_close_are_review_only(self):
        for opening in (OPENING, OPENING.replace(', at a valuation of USD2.1 billion', '')):
            with self.subTest(opening=opening):
                row, o = replay(f'{opening} {NOTE}')
                self.assertEqual(row['bucket'], 'mixed_financing_lead')
                self.assertIn('round_mention', o['signals'])
                self.assertIn(SIGNAL, o['signals'])
                self.assertTrue(row['review_required'])
                self.assertNotIn('prospective_or_negated', o['signals'])
                for field in ('amount', 'currency', 'dates', 'stage', 'round_extension_amounts'):
                    self.assertNotIn(field, o)

    def test_controls(self):
        cases = [
            (OPENING, {}),
            (f'{OPENING} {NOTE}', {'url': 'https://example.org/series-g'}),
            (f'{OPENING} {NOTE}', {'names': ('another company',)}),
            (f'{OPENING} {NOTE}', {'acquisition': 'reviewer_paraphrase'}),
            (f'{OPENING} {NOTE}', {'acquisition': 'search_result'}),
            (f'{OPENING} {NOTE.replace("has completed", "has not completed")}', {}),
            (f'{OPENING} {NOTE.replace("has completed", "could complete")}', {}),
            (f'{OPENING} {NOTE.replace("USD192", "EUR192")}', {}),
            (f'{OPENING} {NOTE.replace("USD192", "USD312")}', {}),
            (f'{OPENING} {NOTE.replace("USD192", "USD400")}', {}),
            (f'{OPENING} {NOTE.replace("USD192", "USD0")}', {}),
            (f'{OPENING} {NOTE.replace("The round", "The Series H round")}', {}),
            (f'{OPENING} {NOTE.replace("subject to regulatory approvals", "as planned")}', {}),
            (f'{OPENING} {NOTE.replace("Notes to Editors ", "")}', {}),
            (f'{OPENING} Another issuer announced a separate transaction. {NOTE}', {}),
            (f'{OPENING} {NOTE} Correction: The first close was not completed.', {}),
            (f'GoCardless reached a USD2.1 billion valuation. {NOTE}', {}),
        ]
        for excerpt, kwargs in cases:
            with self.subTest(excerpt=excerpt, kwargs=kwargs):
                self.assertNotIn(SIGNAL, replay(excerpt, **kwargs)[1]['signals'])
        row, observation = replay('GoCardless announced US$95 million in Series F funding.')
        self.assertEqual((row['bucket'], observation['signals']), ('round_lead', ['round_mention']))
