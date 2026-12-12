"""Replay two reviewed 11x issuer wire editions as currency evidence only."""
import unittest

from scripts import company_metadata_funding as funding

WIRE = 'https://www.globenewswire.com'
A = (WIRE + '/fr/news-release/2024/09/17/2947453/0/de/11x-sichert-Serie-A-Finanzierungzur-'
     'Gestaltung-der-Zukunft-der-digitalen-Arbeit-in-H%C3%B6he-von-24-Mio-USD-unter-F%C3%BChrung-von-Benchmark.html')
B = (WIRE + '/news-release/2024/11/12/2979563/0/de/11x-bringt-eine-Serie-B-Finanzierung-in-'
     'H%C3%B6he-von-50-Millionen-US-Dollar-unter-der-Leitung-von-Andreessen-Horowitz-auf-um-das-'
     'Zeitalter-der-digitalen-Arbeiter-zu-beschleunigen.html')
CASES = (
    (A, 'in Höhe von 24 Mio. USD unter Führung von Benchmark'),
    (B, 'Serie-B-Finanzierungsrunde in Höhe von 50 Millionen US-Dollar unter der Leitung von Andreessen Horowitz'),
)


def replay(url, excerpt, *, host='11x.ai', names=('11x',), acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-12')
    row, = funding.saved_results([capture, capture], host, names)
    obs, = row['observations']
    assert row['review_required'] and set(obs) == set(capture) | {'bucket', 'signals'}
    return obs['bucket'], obs['signals']


class LocalizedWireTests(unittest.TestCase):
    def test_later_issuer_editions_are_context_not_duplicate_rounds(self):
        for url, excerpt in CASES:
            with self.subTest(url=url):
                self.assertEqual(replay(url, excerpt), ('context', ['localized_wire_currency_context']))
                self.assertEqual(replay(url, excerpt.replace(' ', '  ')),
                                 ('context', ['localized_wire_currency_context']))

    def test_wrong_attribution_or_changed_terms_do_not_promote(self):
        for url, excerpt in CASES:
            cases = (
                (url, excerpt, {'names': ('another startup',)}),
                (url, excerpt, {'host': 'elsewhere.example'}),
                (url, excerpt, {'acquisition': 'search_result'}),
                (url, excerpt, {'acquisition': 'reviewer_paraphrase'}),
                (url + '?copy=1', excerpt, {}),
                (url.replace('/0/de/', '/0/id/'), excerpt, {}),
                (B if url == A else A, excerpt, {}),
                (url, excerpt.replace('24', '25').replace('50', '51'), {}),
                (url, excerpt.replace('USD', 'EUR').replace('US-Dollar', 'Euro'), {}),
                (url, excerpt.replace('Benchmark', 'Other investor').replace('Andreessen Horowitz', 'Other investor'), {}),
                (url, excerpt + ' Korrektur.', {}),
            )
            for candidate, wording, controls in cases:
                with self.subTest(candidate=candidate, wording=wording, controls=controls):
                    self.assertEqual(replay(candidate, wording, **controls), ('unmatched', []))

    def test_english_round_and_currency_unknown_pre_seed_still_surface(self):
        for wording, bucket, signals in (
            ('11x has raised $50 million in a Series B funding round.', 'round_lead', ['round_mention']),
            ('11x has raised $2 million in a pre-seed funding round.', 'early_round_lead',
             ['round_mention', 'early_stage_mention']),
        ):
            with self.subTest(wording=wording):
                self.assertEqual(replay('https://www.11x.ai/blog/financing', wording), (bucket, signals))
