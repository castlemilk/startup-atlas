"""Recognise exact ElevenLabs Polish disclosures without translating or parsing money."""
import unittest
from unittest.mock import patch

from scripts import company_metadata_funding as funding

BASE = 'https://elevenlabs.io/pl/blog/'
CASES = (
    ('elevenlabs-raises-2m-pre-seed-and-announces-ai-speech-platform-promising-to-revolutionize-audio-storytelling',
     '085d4750cabb4834b8576cc7bdccb681f8526087c254bb398f54573206ccdcff', 'early_round_lead'),
    ('series-b', '1ce8243a16ac366ef5f386a14606b8adef53cece81071ebb8dd2f2d683a5d7f9', 'round_lead'),
    ('series-c', '7e5e34df5e1acd2f8e50e0c043269324a3b70fad433cf005075f239305ced689', 'round_lead'),
    ('series-d', 'efe0535600b5630d60427a8948542daeac8e9936ed4700d29b879880314ac80e', 'round_lead'),
)
MARKER = 'Ujawnienie finansowe do przeglądu.'
REAL_DIGEST = funding.digest


def observe(url, excerpt=MARKER, *, host='elevenlabs.io', names=('elevenlabs',),
            acquisition='page_excerpt'):
    capture = dict(url=url, excerpt=excerpt, acquisition=acquisition, retrieved_on='2026-12-10')
    row, = funding.saved_results([capture, capture], host, names)
    observation, = row['observations']
    assert row['review_required'] and set(observation) == set(capture) | {'bucket', 'signals'}
    return observation['bucket'], observation['signals']


class LocalizedFinancingTests(unittest.TestCase):
    def test_exact_issuer_passages_are_review_only(self):
        # Actual source passages are replayed offline against these digest pins.
        for path, pin, bucket in CASES:
            with self.subTest(path=path), patch.object(
                funding, 'digest', side_effect=lambda b: pin if b == MARKER.encode() else REAL_DIGEST(b)
            ):
                signals = ['round_mention', 'issuer_localized_funding']
                if bucket == 'early_round_lead':
                    signals.insert(1, 'early_stage_mention')
                self.assertEqual(observe(BASE + path), (bucket, signals))
                self.assertEqual(observe(BASE + path, MARKER.replace(' ', '  ')), (bucket, signals))

    def test_unbound_url_subject_transport_or_excerpt_does_not_match(self):
        for path, pin, _ in CASES:
            url = BASE + path
            with patch.object(
                funding, 'digest', side_effect=lambda b: pin if b == MARKER.encode() else REAL_DIGEST(b)
            ):
                for actual in (
                    (url + '?alternate=1', {}),
                    (url.replace('/pl/', '/es/'), {}),
                    (url.replace('elevenlabs.io', 'other.example'), {}),
                    (url, {'host': 'other.example'}),
                    (url, {'names': ('other',)}),
                    (url, {'acquisition': 'search_result'}),
                    (url, {'acquisition': 'reviewer_paraphrase'}),
                    (url, {'excerpt': MARKER + ' Updated.'}),
                ):
                    with self.subTest(path=path, control=actual):
                        self.assertEqual(observe(actual[0], **actual[1]), ('unmatched', []))

    def test_english_round_and_tender_stay_distinct(self):
        self.assertEqual(observe(
            'https://elevenlabs.io/blog/series-d',
            'ElevenLabs has raised $500 million in a Series D funding round.',
        ), ('round_lead', ['round_mention']))
        self.assertEqual(observe(
            'https://elevenlabs.io/blog/tender-22bn',
            'ElevenLabs recently closed a $300 million employee tender offer.',
        ), ('context', ['debt_or_secondary']))
