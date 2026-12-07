"""Keep recent capital distinct from a gross round that includes prior funding."""
import unittest
from scripts.company_metadata_funding import saved_results

HOST = 'boomsupersonic.com'
URL = 'https://boomsupersonic.com/press-release/series-b-100-million'
# Reduced reconstruction of the 2019 issuer opening; preserve the observed
# round, lifetime total, investor bridge and split of new and earlier money.
OPENING = (
    'DENVER, CO (JANUARY 4, 2019) – Boom Supersonic announced that it has closed '
    'a $100 million Series B investment round, bringing total funding to over $141 million.'
)
INVESTORS = 'Investors, led by Emerson Collective, include SV Angel.'
PROCEEDS = (
    'The proceeds of Boom’s Series B round, which include $56 million in new investment '
    'as well as previously-announced strategic investments, allow the company to advance development.'
)
SIGNAL = 'round_includes_prior_investments'


def replay(excerpt, *, url=URL, acquisition='page_excerpt'):
    result, = saved_results([dict(url=url, excerpt=excerpt, acquisition=acquisition,
                                  retrieved_on='2026-12-07')], HOST, ['boom supersonic'])
    observation, = result['observations']
    return result, observation


class IncludedPriorInvestmentsTests(unittest.TestCase):
    def test_gross_round_is_flagged_without_promotion_of_amount_date_or_currency(self):
        examples = (
            f'{OPENING} {PROCEEDS}',
            f'{OPENING} {INVESTORS} {PROCEEDS}',
            f'{OPENING} {INVESTORS} {PROCEEDS}'.replace(
                'Boom Supersonic announced', 'Boom Supersonic, the Colorado aerospace company, announced'),
        )
        for wording in examples:
            with self.subTest(wording=wording):
                row, observation = replay(wording)
                self.assertEqual(row['bucket'], 'mixed_financing_lead')
                self.assertEqual(observation['signals'],
                                 ['round_mention', 'cumulative_capital_context', SIGNAL])
                self.assertTrue(row['review_required'])
                for field in ('amount', 'currency', 'dates', 'stage', 'round_extension_amounts'):
                    self.assertNotIn(field, observation)

    def test_nearby_real_and_synthetic_controls(self):
        assert_stage = (
            'Boom Supersonic announced $300 million in Series B funding.',
            'https://boomsupersonic.com/press-release/boom-supersonic-to-power-ai-data-centers',
        )
        for wording, url in [(OPENING, URL), assert_stage]:
            row, observation = replay(wording, url=url)
            self.assertEqual((row['bucket'], observation['signals']), ('round_lead', ['round_mention']))

    def test_reject_mismatched_claims_and_provenance(self):
        cases = [
            (OPENING + ' ' + PROCEEDS.replace('Boom’s', 'Example Corp’s'), {}),
            (OPENING + ' ' + PROCEEDS.replace('Series B', 'Series C'), {}),
            (OPENING + ' Another company announced new funding. ' + PROCEEDS, {}),
            (OPENING + ' ' + PROCEEDS.replace('allow the', 'may allow the'), {}),
            (OPENING + ' ' + PROCEEDS[:-1] + ' if approved.', {}),
            (OPENING + ' ' + PROCEEDS.replace('new investment', 'new debt'), {}),
            (OPENING + ' “' + PROCEEDS + '”', {}),
            (OPENING + ' ' + PROCEEDS + ' Correction: That round did not close.', {}),
            (OPENING.replace('closed', 'planned') + ' ' + PROCEEDS, {}),
            (OPENING + ' ' + PROCEEDS, {'url': 'https://example.com/boom'}),
            (OPENING + ' ' + PROCEEDS, {'acquisition': 'reviewer_paraphrase'}),
            (OPENING + ' ' + PROCEEDS, {'acquisition': 'search_result'}),
        ]
        for excerpt, options in cases:
            with self.subTest(excerpt=excerpt, options=options):
                _, observation = replay(excerpt, **options)
                self.assertNotIn(SIGNAL, observation['signals'])


if __name__ == '__main__':
    unittest.main()
