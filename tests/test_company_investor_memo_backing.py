"""Replay the saved Unseen investor memo's funding field, not a new round."""
import unittest

from scripts.company_metadata_funding import saved_results

MEMO = (
    'https://www.startupdaily.net/partner-content/antler-australia/'
    'antler-investor-memo-series-unseen-is-making-sophisticated-data-intelligence-accessible-in-real-estate/'
)
# The field is adjacent to its heading. In HTML the P and re-Seed are
# separate adjacent spans without whitespace between them.
FIELD = 'Latest funding | Pre-Seed from Antler'
SIGNAL = 'investor_memo_backing'


def replay(excerpt=FIELD, *, url=MEMO, host='unseen.id', names=('unseen',),
           acquisition='page_excerpt', reviewed_rounds=None):
    capture = {'url': url, 'excerpt': excerpt, 'acquisition': acquisition,
               'retrieved_on': '2026-11-29'}
    result, = saved_results([capture], host, set(names), reviewed_rounds=reviewed_rounds)
    return result


class InvestorMemoBackingTests(unittest.TestCase):
    def test_exact_saved_field_is_context_with_no_inferred_terms(self):
        for reviewed in (None, {MEMO: ('unseen', 'pre seed')}):
            with self.subTest(reviewed=reviewed):
                result = replay(reviewed_rounds=reviewed)
                self.assertEqual(result['bucket'], 'context')
                self.assertTrue(result['review_required'])
                self.assertFalse(result['on_issuer_host'])
                observation, = result['observations']
                self.assertEqual(observation, {
                    'url': MEMO, 'excerpt': FIELD, 'acquisition': 'page_excerpt',
                    'retrieved_on': '2026-11-29', 'bucket': 'context', 'signals': [SIGNAL],
                })

    def test_memo_scope_does_not_transfer_to_namesake_other_page_or_changed_terms(self):
        for result in (
            replay(host='namesake.example'),
            replay(names=('exomnia',)),
            replay(url=MEMO.replace('www.startupdaily.net', 'memo.example')),
            replay(url=MEMO + '?copy=1'),
            replay(url=MEMO.replace('unseen-is', 'similar-is')),
            replay(acquisition='search_result'),
            replay(acquisition='reviewer_paraphrase'),
            replay('Stage of business | Seed'),
            replay('Pre-Seed from Antler'),
            replay('Latest funding | Seed from Antler'),
            replay('Latest funding | P re-Seed from Antler'),
            replay(FIELD + '. Withdrawn.'),
            replay('Currently Unseen is raising its seed round'),
            replay('With the significant fundraising round, Arealytics is expanding to 38 markets'),
        ):
            self.assertNotIn(SIGNAL, result['observations'][0]['signals'])
            self.assertIn(result['bucket'], ('context', 'unmatched'))

    def test_explicit_issuer_close_still_enters_round_review(self):
        result = replay(
            'Unseen closed its pre-seed round with backing from Antler.',
            url='https://unseen.id/news/pre-seed',
        )
        self.assertEqual(result['bucket'], 'early_round_lead')
        self.assertNotIn(SIGNAL, result['observations'][0]['signals'])


if __name__ == '__main__':
    unittest.main()
