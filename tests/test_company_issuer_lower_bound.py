"""A stated target below a completed raise is not the round amount."""
import unittest

from scripts.company_metadata_funding import saved_results

URL = ('https://cartherics.com/cartherics-raises-over-15-million-in-oversubscribed-'
       'private-financing-round-to-advance-cell-therapy-programs/')
TITLE = 'Cartherics raises over $15 Million in oversubscribed private financing round to advance cell therapy programs'
CLAUSE = 'raised well over its target AU$15M in an oversubscribed financing round'
SIGNAL = 'issuer_financing_lower_bound_context'


def capture(excerpt=TITLE, url=URL, acquisition='page_excerpt'):
    return dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')


def replay(*, source=None, host='cartherics.com', issuer='cartherics'):
    row, = saved_results([capture() if source is None else source], host, {issuer})
    return row, row['observations'][0]


class IssuerLowerBoundTest(unittest.TestCase):
    def test_reviewed_title_and_body_clause_are_context_only(self):
        for excerpt in (TITLE.replace(' over ', '  over  '), CLAUSE):
            with self.subTest(excerpt=excerpt):
                row, observation = replay(source=capture(excerpt))
                self.assertTrue(row['on_issuer_host'])
                self.assertTrue(row['review_required'])
                self.assertEqual((row['bucket'], observation['bucket'], observation['signals']),
                                 ('context', 'context', [SIGNAL]))
                self.assertEqual(set(observation),
                                 {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'})

    def test_changed_identity_source_or_wording_never_gets_lower_bound_signal(self):
        cases = (
            dict(source=capture(url=URL + '?copy=1')),
            dict(source=capture(url=URL + 'copy/')),
            dict(source=capture(url=URL.replace('cartherics.com', 'other.example'))),
            dict(source=capture(url=URL.replace('cartherics.com', 'www.cartherics.com'))),
            dict(host='www.cartherics.com'),
            dict(issuer='another company'),
            dict(source=capture(acquisition='search_result')),
            dict(source=capture(acquisition='reviewer_paraphrase')),
            dict(source=capture(TITLE.replace('raises over', 'seeks'))),
            dict(source=capture(TITLE.replace('$15 Million', '$51 Million'))),
            dict(source=capture(CLAUSE.replace('well over', 'exactly'))),
            dict(source=capture(TITLE + '. Correction: it had not closed.')),
        )
        for options in cases:
            with self.subTest(options=options):
                _, observation = replay(**options)
                self.assertNotIn(SIGNAL, observation['signals'])

    def test_duplicate_captures_collapse_and_nearby_round_or_target_is_unchanged(self):
        row, = saved_results([capture(), capture()], 'cartherics.com', {'cartherics'})
        self.assertEqual(len(row['observations']), 1)
        result, observation = replay(source=capture('Cartherics closed a Series A funding round.'))
        self.assertEqual((result['bucket'], observation['signals']), ('round_lead', ['round_mention']))
        result, observation = replay(source=capture('Cartherics is seeking AU$15M in a private financing round.'))
        self.assertEqual((result['bucket'], observation['signals']), ('context', ['prospective_or_negated']))
