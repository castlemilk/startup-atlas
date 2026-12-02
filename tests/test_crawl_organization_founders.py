"""Reduced first-party Common Fabric fixture; no network or publication."""
import json
import unittest

from scripts import crawl


HOME = 'https://commonfabric.com/'
COMPANY = {'name': 'Common Fabric', 'website': HOME}
PEOPLE = [
    ('Alex Komoroske', 'CEO, Co-founder'),
    ('Bernhard Seefeld', 'President, CTO, Co-founder'),
    ('Tony Espinoza', 'COO, Co-founder'),
]


def person(name, title=None):
    return {'@type': 'Person', 'name': name, 'jobTitle': title,
            'sameAs': ['https://example.invalid/unverified'], 'email': 'not-retained@example.invalid'}


def org(founder, **extras):
    return {'@type': 'Organization', 'name': COMPANY['name'], 'url': HOME,
            'founder': founder, **extras}


def packet(subjects, source=HOME, canonical=HOME, status='ok'):
    html = (f'<head><link rel="canonical" href="{canonical}"></head>'
            f'<script type="application/ld+json">{json.dumps({"@graph": subjects})}</script>')
    page = {**crawl.extract_page(html.encode(), source, company_name=COMPANY['name']),
            'final_url': source, 'checked_at': '2026-12-01', 'status': status}
    return crawl.company_profile_observation(COMPANY, page)


class OrganizationFounderTests(unittest.TestCase):
    def test_replays_three_first_party_founders_and_preserves_company_linkedin(self):
        social = 'https://www.linkedin.com/company/commonfabric'
        result = packet([org([person(*p) for p in PEOPLE], sameAs=[social]),
                         {'@type': 'Person', 'name': 'Other Company Founder'}])
        self.assertEqual(result['organization_founder_claims'], [
            dict(name=name, job_title=role, field='Organization.founder',
                 source_url=HOME, review_required=True)
            for name, role in PEOPLE])
        self.assertEqual(result['organization_social_claims'][0]['url'], social)
        self.assertNotIn('not-retained@', str(result))
        self.assertNotIn('example.invalid/unverified', str(result))

    def test_requires_exact_first_party_subject_and_successful_canonical_page(self):
        same = org(person(*PEOPLE[0]))
        for subjects, source, canonical, status in [
            ([{**same, 'name': 'Common Fabrics'}], HOME, HOME, 'ok'),
            ([{**same, 'url': 'https://other.invalid/'}], HOME, HOME, 'ok'),
            ([same], 'https://mirror.invalid/', 'https://mirror.invalid/', 'ok'),
            ([same], HOME, 'https://mirror.invalid/', 'ok'),
            ([same], HOME, HOME, 'failed'),
        ]:
            with self.subTest(subjects=subjects, source=source, status=status):
                self.assertNotIn('organization_founder_claims', packet(subjects, source, canonical, status))

    def test_suppresses_conflicting_roles_and_ignores_references_and_employees(self):
        same = person(*PEOPLE[0])
        duplicate = person(PEOPLE[0][0])
        wrong_type = {'@type': 'Organization', 'name': 'Not a person'}
        result = packet([org([same, duplicate, {'@id': '#other'}, wrong_type],
                             employee=person('Staff name')),
                         org([person(PEOPLE[0][0], 'Contradictory role'), person(*PEOPLE[1])])])
        self.assertEqual([r['name'] for r in result['organization_founder_claims']], [PEOPLE[1][0]])
        self.assertNotIn('organization_founder_claims', packet([org([same] * 17)]))
