"""Reconstruct an issuer-attested brand page on a shared profile host."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

PROFILE = 'https://linktr.ee/linktr.ee'
COMPANY = {'name': 'Linktree', 'website': 'https://linktr.ee/'}
SOCIALS = {
    'https://instagram.com/linktr.ee': 'Instagram',
    'https://tiktok.com/@linktr.ee': 'TikTok',
    'https://www.youtube.com/channel/UC8We2IKQo4lbongz7uOn2vA': 'YouTube',
    'https://www.linkedin.com/company/linktree': 'LinkedIn',
    'https://discord.com/invite/5x846ZdjHK': 'Discord',
}


def profile(**overrides):
    return {'@type': 'ProfilePage', '@id': PROFILE,
            'mainEntity': {'@type': 'Person', 'name': 'Linktree',
                           'url': PROFILE, 'sameAs': list(SOCIALS)},
            **overrides}


def replay(*entries, company=COMPANY, url=PROFILE, canonical=PROFILE, status='ok'):
    markup = f'<link rel="canonical" href="{canonical}">' if canonical else ''
    html = ('<head>' + markup + '<script type="application/ld+json">'
            + json.dumps({'@graph': entries}) + '</script></head>')
    extracted = crawl.extract_page(html.encode(), url)
    return crawl.company_profile_observation(
        company, {**extracted, 'status': status, 'final_url': url, 'checked_at': '2026-12-12T23:10:00Z'}
    )


class ReviewedBrandProfileTests(unittest.TestCase):
    def test_company_page_is_review_only_and_does_not_create_people(self):
        row = replay(profile())
        self.assertEqual(row['organization_social_claims'], [
            {'platform': platform, 'url': url, 'source_url': PROFILE, 'field': 'ProfilePage.mainEntity.sameAs'}
            for url, platform in SOCIALS.items()
        ])
        self.assertTrue(row['review_required'])
        self.assertEqual(row['organization_claims'], [])
        self.assertNotIn('organization_founder_claims', row)

    def test_unattested_profile_or_cross_binding_is_held(self):
        cases = [
            ((profile(),), {'company': {'name': 'Different', 'website': COMPANY['website']}}),
            ((profile(),), {'company': {**COMPANY, 'website': 'https://other.example/'}}),
            ((profile(),), {'url': 'https://linktr.ee/lookalike'}),
            ((profile(),), {'url': PROFILE + '?copy=1'}),
            ((profile(),), {'canonical': 'https://linktr.ee/lookalike'}),
            ((profile(),), {'canonical': None}),
            ((profile(),), {'status': 'skipped'}),
            ((profile(**{'@id': 'https://linktr.ee/other'}),), {}),
            ((profile(mainEntity={**profile()['mainEntity'], 'name': 'Other'}),), {}),
            ((profile(mainEntity={**profile()['mainEntity'], 'url': 'https://linktr.ee/other'}),), {}),
            ((profile(), profile(mainEntity={**profile()['mainEntity'], 'name': 'Other'})), {}),
            ((profile()['mainEntity'],), {}),
        ]
        for entries, opts in cases:
            with self.subTest(entries=entries, opts=opts):
                self.assertNotIn('organization_social_claims', replay(*entries, **opts))

    def test_emit_only_already_approved_declared_destinations(self):
        good = next(iter(SOCIALS))
        row = replay(profile(mainEntity={**profile()['mainEntity'], 'sameAs': [
            good, good, good+'?alias=1', 'https://www.linkedin.com/in/not-company',
            'https://www.linkedin.com/company/different', 'https://discord.com/invite/other',
        ]}))
        self.assertEqual([x['url'] for x in row['organization_social_claims']], [good])
