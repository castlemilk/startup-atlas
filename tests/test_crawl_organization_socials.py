"""Company-owned structured social observations; no network or publication."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl


HOME = 'https://www.coconnectapp.com/'
COMPANY = {'name': 'Co Connect App', 'website': HOME}
SOCIALS = [
    ('LinkedIn', 'https://www.linkedin.com/company/coconnectapp'),
    ('Facebook', 'https://www.facebook.com/CoConnectAppAU'),
    ('YouTube', 'https://www.youtube.com/@coconnectapp'),
]
CHECKED = '2026-11-30T03:14:34Z'


def org(urls, **overrides):
    return {'@type': 'Organization', 'name': COMPANY['name'], 'url': HOME,
            'sameAs': urls, **overrides}


def page(subjects, source=HOME):
    html = f'<script type="application/ld+json">{json.dumps({"@graph": subjects})}</script>'
    return {**crawl.extract_page(html.encode(), source),
            'status': 'ok', 'final_url': source, 'checked_at': CHECKED}


class OrganizationSocialTests(unittest.TestCase):
    def test_saved_co_connect_reconstruction_adds_three_reviewable_claims(self):
        claims = page([org([url for _, url in SOCIALS])])
        self.assertEqual(claims['profile_social_links'], [], 'no labelled body anchors in this case')
        row = crawl.company_profile_observation(COMPANY, claims)
        self.assertTrue(row['review_required'])
        self.assertEqual(row['organization_social_claims'], [
            {'platform': platform, 'url': url, 'source_url': HOME, 'field': 'Organization.sameAs'}
            for platform, url in SOCIALS
        ])
        self.assertEqual(row['organization_claims'], [{'name': COMPANY['name'], 'url': HOME}])

    def test_saved_jigspace_same_as_custom_channel_is_a_review_lead(self):
        home = 'https://www.jig.com/'
        linkedin = 'https://www.linkedin.com/company/jigspace'
        channel = 'https://www.youtube.com/c/JigSpace'
        subject = {'@type': 'Organization', 'name': 'JigSpace', 'url': home,
                   'sameAs': [
                       linkedin, channel, channel + '/', 'https://x.com/jigspace',
                       'https://www.youtube.com/c/JigSpace/videos',
                       'https://www.youtube.com/c/JigSpace?feature=share',
                       'https://www.youtube.com/c/JigSpace#about',
                       'https://www.youtube.com/c/%4aigSpace',
                       'https://www.youtube.com/user/JigSpace',
                       'https://www.youtube.com/playlist',
                       'https://www.youtube.com/watch',
                       'https://www.youtube.com:8443/c/JigSpace',
                       'https://account@www.youtube.com/c/JigSpace',
                       'https://youtube.com.example/c/JigSpace',
                       'https://studio.youtube.com/c/JigSpace',
                   ]}
        company = {'name': 'JigSpace', 'website': home}
        foreign = {**subject, 'name': 'Unrelated', 'url': 'https://elsewhere.example/',
                   'sameAs': ['https://www.youtube.com/c/Unrelated']}
        parsed = page([subject, foreign], home)
        self.assertEqual(parsed['profile_social_links'], [])
        row = crawl.company_profile_observation(company, parsed)
        self.assertTrue(row['review_required'])
        self.assertEqual(row['organization_social_claims'], [
            {'platform': platform, 'url': url, 'source_url': home, 'field': 'Organization.sameAs'}
            for platform, url in [('LinkedIn', linkedin), ('YouTube', channel)]
        ])

    def test_exact_matching_first_party_subject_required(self):
        link = SOCIALS[0][1]
        sources = [
            (HOME, [org([link], name='Similar Co Connect App')]),
            (HOME, [org([link], url='https://other.example/')]),
            (HOME, [org([link], **{'@type': 'Person'})]),
            (HOME, [org([link], **{'@type': 'SoftwareApplication'})]),
            ('https://company-directory.example/co-connect', [org([link])]),
        ]
        for source, entries in sources:
            with self.subTest(source=source, entries=entries):
                row = crawl.company_profile_observation(COMPANY, page(entries, source))
                self.assertNotIn('organization_social_claims', row)

    def test_reject_nonprofile_urls_without_losing_nearby_valid_links(self):
        reject = [
            'http://www.linkedin.com/company/example',
            '//www.linkedin.com/company/example',
            'https://www.linkedin.com/in/example',
            'https://www.linkedin.com/posts/example',
            'https://www.linkedin.com/company/example/posts/',
            'https://linkedin.com.attacker.invalid/company/example',
            'https://not-a-region.linkedin.com/company/example',
            'https://a@www.linkedin.com/company/example',
            'https://www.linkedin.com:8443/company/example',
            'https://www.linkedin.com/company/example?trk=tracking',
            'https://www.linkedin.com/company/example#trailing',
            'https://www.linkedin.com/company/%65xample',
            'https://www.facebook.com/groups',
            'https://www.facebook.com/profile.php',
            'https://www.facebook.com/share',
            'https://www.facebook.com/l.php',
            'https://www.facebook.com/search',
            'https://www.youtube.com/watch',
            'https://www.youtube.com/feed/subscriptions',
            'https://www.youtube.com/@example/shorts',
            {'url': SOCIALS[0][1]},
            None,
        ]
        valid = [SOCIALS[0][1], SOCIALS[0][1] + '/', SOCIALS[1][1],
                 'https://www.youtube.com/channel/UCaBc-789_test']
        row = crawl.company_profile_observation(COMPANY, page([org(reject + valid[:2]), org(valid[2:])]))
        self.assertEqual([r['url'] for r in row['organization_social_claims']], [valid[i] for i in (0, 2, 3)])

    def test_profile_command_records_observations_without_following_them(self):
        custom_channel = 'https://www.youtube.com/c/CoConnectApp'

        class Transport:
            def __init__(self):
                self.urls = []

            def request(self, url, *args, **kwargs):
                self.urls.append(url)
                if url != HOME:
                    raise AssertionError(f'Unexpected request to {url}')
                body = f'<script type="application/ld+json">{json.dumps(org([SOCIALS[0][1], custom_channel]))}</script>'
                return 200, {}, body.encode(), url

        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp) / 'approved.csv'
            seed.write_text(f'partner,official_website,approved,asset_hosts\n{COMPANY["name"]},{HOME},yes,\n')
            args = SimpleNamespace(approved=seed, partner=COMPANY['name'], limit=1, follow=2, delay=2,
                                   out=Path(tmp), logo_limit=2, stage_company_logos=False)
            transport = Transport()
            result = crawl.crawl_company_profiles([COMPANY], args, transport)
        self.assertEqual(transport.urls, [HOME])
        self.assertEqual(result['coverage']['organization_social_observations'], 2)
        only = next(row for row in result['candidates'] if row['kind'] == 'company-profile')
        self.assertEqual([row['url'] for row in only['organization_social_claims']],
                         [SOCIALS[0][1], custom_channel])
