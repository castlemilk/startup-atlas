"""Offline, reduced markup from the Kimia issuer-card shape (not stored full HTML)."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts import crawl

SOURCE = 'https://kimia.ai/about'
COMPANY = {'name': 'Kimia', 'website': 'https://kimia.ai/',
           'founders': [{'name': 'Farid Mirmohseni'}, {'name': 'Sajjad Azami'}]}
FARID = 'https://www.linkedin.com/in/fmirmo/'
SAJJAD = 'https://www.linkedin.com/in/sajjad-azami/'


def card(url, name, title):
    return f'<a href="{url}"><div><p>{name}</p><p>{title}</p></div></a>'


def page(cards, *, source=SOURCE, canonical=SOURCE):
    html = f'<head><link rel="canonical" href="{canonical}"></head><body>{cards}</body>'
    return {**crawl.extract_page(html.encode(), source, company_name=COMPANY['name']),
            'final_url': source, 'checked_at': '2026-11-30', 'status': 'ok'}


class FounderCardTests(unittest.TestCase):
    def test_issuer_card_deduplication_retains_only_review_roster(self):
        one = card(FARID, 'Farid Mirmohseni, PhD', 'CEO&nbsp;&amp;&nbsp;Co-Founder')
        two = card(SAJJAD, 'Sajjad Azami', 'CTO &amp; Co-Founder')
        staff = card('https://www.linkedin.com/in/staff/', 'Other Person', 'Chief Operating Officer')
        got = list(crawl.observed_founder_social_cards(COMPANY, page(one + two + one + two + staff)))
        self.assertEqual([(r['name'], r['candidate_url']) for r in got],
                         [('Farid Mirmohseni', FARID), ('Sajjad Azami', SAJJAD)])
        self.assertTrue(all(r['review_required'] and r['status'] == 'not_fetched' for r in got))
        self.assertTrue(all(r['source_url'] == SOURCE for r in got))

    def test_conflicts_fail_closed_and_do_not_remove_unaffected_founder(self):
        one = card(FARID, 'Farid Mirmohseni', 'Co-Founder')
        two = card(SAJJAD, 'Sajjad Azami', 'Co-Founder')
        variant = card(FARID.replace('www.', 'au.').rstrip('/'), 'Farid Mirmohseni', 'Co-Founder')
        fake = card('https://www.linkedin.com/in/other/', 'Farid Mirmohseni', 'Co-Founder')
        shared = card(FARID, 'Unrelated Name', 'Founder')
        for conflict in (fake, shared):
            with self.subTest(conflict=conflict):
                got = list(crawl.observed_founder_social_cards(COMPANY, page(one + two + variant + conflict)))
                self.assertEqual([r['candidate_url'] for r in got], [SAJJAD])
        got = list(crawl.observed_founder_social_cards(COMPANY, page(one + two + variant)))
        self.assertEqual([r['candidate_url'] for r in got], [FARID, SAJJAD])

    def test_rejects_false_subjects_untrusted_source_and_unbound_links(self):
        content = ''.join([
            '<link rel="preconnect" href="' + FARID + '">',
            f'<a href="{FARID}" aria-label="Farid Mirmohseni Co-Founder"></a>',
            card('https://linkedin.com.example.net/in/sajjad-azami/', 'Sajjad Azami', 'Co-Founder'),
            card(SAJJAD + '?tracking=1', 'Sajjad Azami', 'Founder'),
            card(SAJJAD, 'Sajjad Azami Junior', 'Co-Founder'),
            card(SAJJAD, 'Sajjad Azami', 'Assistant to the Co-Founder'),
            '<template>' + card(SAJJAD, 'Sajjad Azami', 'Founder') + '</template>',
            '<div hidden>' + card(SAJJAD, 'Sajjad Azami', 'Founder') + '</div>',
            '<div aria-hidden="true">' + card(SAJJAD, 'Sajjad Azami', 'Founder') + '</div>',
            f'<a href="{SAJJAD}">Sajjad Azami <span hidden>Founder</span></a>',
        ])
        self.assertEqual(list(crawl.observed_founder_social_cards(COMPANY, page(content))), [])
        positive = card(SAJJAD, 'Sajjad Azami', 'Founder')
        self.assertEqual(list(crawl.observed_founder_social_cards(
            COMPANY, page(positive, canonical='https://example.org/about'))), [])
        other = 'https://example.org/about'
        self.assertEqual(list(crawl.observed_founder_social_cards(
            COMPANY, page(positive, source=other, canonical=other))), [])

    def test_company_profile_crawl_stages_but_does_not_fetch_socials(self):
        home = COMPANY['website']
        html = f'<head><link rel="canonical" href="{home}"></head>'
        html += '<body>' + card(SAJJAD, 'Sajjad Azami', 'Co-Founder') + '</body>'

        class Transport:
            def __init__(self):
                self.urls = []

            def request(self, url, *args, **kwargs):
                self.urls.append(url)
                if url != home:
                    raise AssertionError(f'Unexpected request to {url}')
                return 200, {}, html.encode(), url

        with tempfile.TemporaryDirectory() as root:
            seed = Path(root) / 'approved.csv'
            seed.write_text(f'partner,official_website,approved,asset_hosts\nKimia,{home},yes,\n')
            args = SimpleNamespace(approved=seed, partner='Kimia', limit=1, follow=2, delay=2,
                                   out=Path(root), logo_limit=2, stage_company_logos=False)
            transport = Transport()
            result = crawl.crawl_company_profiles([COMPANY], args, transport)
        self.assertEqual(transport.urls, [home])
        self.assertEqual(result['coverage']['founder_social_card_observations'], 1)
        observations = [row for row in result['candidates'] if row['kind'] == 'founder-social-card']
        self.assertEqual([(r['name'], r['candidate_url'], r['link_text']) for r in observations],
                         [('Sajjad Azami', SAJJAD, 'Sajjad Azami Co-Founder')])
