"""An organiser's exact saved prize announcement is review context only."""
import hashlib
import unittest
from unittest.mock import patch

from scripts.company_metadata_funding import ORGANISER_PRIZE_CONTEXT, saved_results

URL = 'https://www.twilio.com/en-us/blog/company/news/twilio-org-2024-climate-tech-prize-winners'
PASSAGE = 'The winners are ClimaSens, One Acre Fund and other companies.'
KEYS = {'url', 'excerpt', 'acquisition', 'retrieved_on', 'bucket', 'signals'}


def replay(excerpt=PASSAGE, *, url=URL, host='climasens.com', names=('climasens',), acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-09')
    row, = saved_results([capture, capture], host, names)
    observation, = row['observations']
    return row, observation


class OrganiserPrizeContextTests(unittest.TestCase):
    def setUp(self):
        # Synthetic routing fixture; exact production digests were checked
        # separately against saved organiser HTML, not a paraphrased fixture.
        pinned = hashlib.sha256(PASSAGE.encode()).hexdigest()
        patcher = patch.dict(ORGANISER_PRIZE_CONTEXT, {URL: ('climasens', 'climasens.com', {pinned})})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_pinned_capture_is_review_only_without_financing_terms(self):
        row, obs = replay(PASSAGE.replace(' are ', '  are '))
        self.assertEqual((row['bucket'], obs['signals']), ('context', ['organiser_prize_context']))
        self.assertTrue(row['review_required'])
        self.assertFalse(row['on_issuer_host'])
        self.assertEqual(set(obs), KEYS)

    def test_reprint_wrong_owner_or_source_drift_is_not_promoted(self):
        for kwargs in (
            {'url': URL + '?ref=reprint'},
            {'url': URL.replace('www.twilio.com', 'reprint.example')},
            {'names': ('one acre fund',), 'host': 'oneacrefund.org'},
            {'names': ('neighbor',)},
            {'host': 'same-name.example'},
            {'acquisition': 'search_result'},
            {'acquisition': 'reviewer_paraphrase'},
            {'excerpt': PASSAGE.replace('winners', 'finalists')},
        ):
            with self.subTest(kwargs=kwargs):
                row, obs = replay(**kwargs)
                self.assertEqual((row['bucket'], obs['signals']), ('unmatched', []))

    def test_direct_grant_and_project_partner_dispositions_do_not_change(self):
        row, obs = replay('The programme will provide $500,000 in grant funding to extend ClimaSens’s platform.',
                          url='https://www.redcross.org.au/media/releases/2022/climate-intelligence-start-up-scales-up/')
        self.assertEqual((row['bucket'], obs['signals']), ('context', ['grant_or_public_support']))
        row, obs = replay('ClimateIQ partners with ClimaSens to provide a dashboard.',
                          url='https://urbansystemslab.com/archive/climateiq')
        self.assertEqual((row['bucket'], obs['signals']), ('unmatched', []))
