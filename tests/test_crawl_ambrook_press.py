"""Reduced markup from the saved issuer press page, not scraped/retained full HTML."""
import unittest

from scripts import crawl
from scripts.review_company_metadata import saved_social_card_observations

URL = 'https://ambrook.com/press'
ROSTER = [
    ('Mackenzie Burnett', 'mackenzieburnett', 'Co-Founder &amp; CEO'),
    ('Jeff Anders', 'jeff-anders', 'Co-Founder &amp; Head of Design'),
    ('Dan Schlosser', 'danrschlosser', 'Co-Founder &amp; Head of Product'),
]
COMPANY = {'name': 'Ambrook', 'website': 'https://ambrook.com/',
           'founders': [{'name': name} for name, _, _ in ROSTER]}


def profile(slug):
    return f'https://www.linkedin.com/in/{slug}/'


def card(name, slug, role, *, query='?ref=ambrook'):
    return f'<div><h3><a href="{profile(slug)}{query}">{name}</a></h3><p>{role}</p></div>'


def capture(html, *, source=URL, canonical=URL, company_name='Ambrook'):
    body = f'<html><head><link rel="canonical" href="{canonical}"></head><body>{html}</body></html>'
    return {**crawl.extract_page(body.encode(), source, company_name=company_name),
            'final_url': source, 'checked_at': '2026-12-05', 'status': 'ok'}


class AmbrookPressTests(unittest.TestCase):
    def test_replay_restores_three_review_only_leads_and_raw_query(self):
        cards = ''.join(card(*values) for values in ROSTER)
        page = capture(cards + cards + '<footer><a href="https://www.linkedin.com/company/ambrook/">Ambrook</a></footer>')
        rows = saved_social_card_observations(COMPANY, page)
        self.assertEqual([(r['name'], r['candidate_url'], r['observed_url'], r['observed_role']) for r in rows],
                         [(n, profile(s), profile(s) + '?ref=ambrook', role.replace('&amp;', '&'))
                          for n, s, role in ROSTER])
        self.assertTrue(all(r['source_url'] == URL and r['status'] == 'not_fetched'
                            and r['binding'] == 'ambrook-press-card' and r['review_required']
                            for r in rows))

    def test_unsafe_or_unbound_shapes_do_not_earn_evidence(self):
        name, slug, role = ROSTER[0]
        positive = card(name, slug, role)
        for html in (
            positive.replace('?ref=ambrook', '?ref=ambrook&amp;redirect=example.org'),
            positive.replace('www.linkedin.com/', 'www.linkedin.com.example.org/'),
            positive.replace('<p>', '<p style="display:none">'),
            positive.replace('<div>', '<div aria-hidden="true">'),
            positive.replace('<div>', '<div hidden>'),
            positive.replace('</h3>', '').replace('</a>', ''),
            positive.replace('<p>', '</div><div><p>'),
            positive.replace('</h3>', '</h3><h3>Second person</h3>'),
            positive.replace('Co-Founder &amp; CEO', 'Assistant to the Co-Founder'),
            positive.replace('<a href=', '<a href="https://www.linkedin.com/in/someone-else/" href='),
            '<footer>' + positive + '</footer>',
            '<template>' + positive + '</template>',
        ):
            with self.subTest(html=html):
                self.assertEqual(saved_social_card_observations(COMPANY, capture(html)), [])
        for kwargs in ({'source': URL + '/about', 'canonical': URL + '/about'},
                       {'canonical': 'https://wrong.example/press'}, {'company_name': 'Different issuer'}):
            self.assertEqual(saved_social_card_observations(COMPANY, capture(positive, **kwargs)), [])

    def test_conflicting_profiles_are_withheld_not_guessed(self):
        one, two, three = [card(*v) for v in ROSTER]
        conflict = card(ROSTER[0][0], 'other-handle', ROSTER[0][2])
        duplicated_owner = card('Different Person', ROSTER[1][1], ROSTER[1][2])
        result = saved_social_card_observations(COMPANY, capture(one + two + three + conflict + duplicated_owner))
        self.assertEqual([r['name'] for r in result], ['Dan Schlosser'])

    def test_saved_page_still_requires_roster_and_expected_binding(self):
        page = capture(card(*ROSTER[0]))
        self.assertEqual(saved_social_card_observations({**COMPANY, 'founders': []}, page), [])
        self.assertEqual(saved_social_card_observations({**COMPANY, 'name': 'Unrelated'}, page), [])
        page['founder_card_links'][0]['observed_role'] = ['Co-Founder & CEO']
        self.assertEqual(saved_social_card_observations(COMPANY, page), [])
