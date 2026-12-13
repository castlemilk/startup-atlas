"""Offline minimized issuer footer fixtures and hostile nearby controls."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl


GUARDANT = {'name': 'Guardant Health', 'website': 'https://guardanthealth.com/'}
GUSHWORK = {'name': 'Gushwork', 'website': 'https://www.gushwork.ai'}
LINKEDIN = 'https://www.linkedin.com/company/gushwork'
INSTAGRAM = 'https://www.instagram.com/gushwork.ai/'
X = 'https://x.com/gushwork'


def anchor(url, label, attrs='', body='<svg aria-hidden="true"></svg>'):
    return f'<a href="{url}" aria-label="{label}" {attrs}>{body}</a>'


def html(company, links, *, canonical=None, name=None, org=False, extra_head=''):
    home = company['website'].rstrip('/') + '/'
    canonical = home if canonical is None else canonical
    name = company['name'] if name is None else name
    metadata = f'<meta property="og:site_name" content="{name}">' if name else ''
    if org:
        subject = {'@type': 'Organization', 'name': company['name'], 'url': home, 'sameAs': [LINKEDIN]}
        metadata += f'<script type="application/ld+json">{json.dumps(subject)}</script>'
    link = f'<link rel="canonical" href="{canonical}">' if canonical else ''
    return f'<html><head>{link}{metadata}{extra_head}</head><body>{links}</body></html>'.encode()


def observation(company, body, *, final=None, **overrides):
    url = final or company['website'].rstrip('/') + '/'
    page = {**crawl.extract_page(body, url, company_name=company['name']), 'status': 'ok',
            'final_url': url, 'checked_at': '2026-12-13T00:00:00Z', **overrides}
    return crawl.company_profile_observation(company, page)


class LabelledFooterSocialTests(unittest.TestCase):
    def test_guardant_reconstruction_recovers_four_and_holds_legacy_query(self):
        urls = [('Instagram', 'https://www.instagram.com/guardanthealth/'),
                ('Facebook', 'https://www.facebook.com/GuardantHealth'),
                ('LinkedIn', 'https://www.linkedin.com/company/guardanthealth/'),
                ('YouTube', 'https://www.youtube.com/c/GuardantHealth')]
        def markup(platform, url):
            label = f'Guardant Health on {platform}, Opens in a new window'
            return anchor(url, label, f'title="{label}" target="_blank" rel="noopener noreferrer"')
        links = ''.join(markup(*row) for row in urls)
        links += markup('X', 'https://twitter.com/guardanthealth?lang=en')
        row = observation(GUARDANT, html(GUARDANT, f'<nav>{links}</nav><footer>{links}{links}</footer>'))
        self.assertNotIn('organization_social_claims', row)
        self.assertEqual([(x['platform'], x['url']) for x in row['labelled_footer_social_leads']], urls)
        for lead in row['labelled_footer_social_leads']:
            self.assertTrue(lead['review_required'])
            self.assertEqual(lead['source_url'], GUARDANT['website'])
            self.assertEqual(lead['field'], 'footer.a[aria-label]')

    def test_gushwork_preserves_sameas_without_duplicate(self):
        links = (anchor(LINKEDIN + '/', 'Gushwork on LinkedIn') + anchor(X, 'Gushwork on X')
                 + anchor(INSTAGRAM, 'Gushwork on Instagram'))
        row = observation(GUSHWORK, html(GUSHWORK, '<footer>' + links + '</footer>', name='', org=True))
        self.assertEqual([x['url'] for x in row['organization_social_claims']], [LINKEDIN])
        self.assertEqual([x['url'] for x in row['labelled_footer_social_leads']], [X, INSTAGRAM])

    def test_conflicts_and_noncanonical_sources_are_held(self):
        links = '<footer>' + anchor(X, 'Gushwork on X') + '</footer>'
        cases = [
            (html(GUSHWORK, links, name=''), {}),
            (html(GUSHWORK, links, canonical=''), {}),
            (html(GUSHWORK, links, name='Other', org=True), {}),
            (html(GUSHWORK, links, canonical='https://else.example/'), {}),
            (html(GUSHWORK, links, extra_head='<link rel="canonical" href="https://else.example/">'), {}),
            (html(GUSHWORK, links), {'final': 'https://www.gushwork.ai/about'}),
            (html(GUSHWORK, links), {'final': 'https://gushwork.ai/'}),
            (html(GUSHWORK, links), {'url': 'https://www.gushwork.ai/redirect'}),
            (html(GUSHWORK, links), {'status': 'failed'}),
        ]
        for body, kwargs in cases:
            with self.subTest(kwargs=kwargs, head=body[:220]):
                self.assertNotIn('labelled_footer_social_leads', observation(GUSHWORK, body, **kwargs))

    def test_non_profiles_and_hidden_or_ambiguous_markup_do_not_consume_positive(self):
        good = anchor(INSTAGRAM, 'Gushwork on Instagram')
        x = anchor(X, 'Gushwork on X')
        bad = [
            anchor(X, 'Founder on X'), anchor(X, 'Gushwork on LinkedIn'),
            anchor(X, 'Gushwork on X', 'title="Unrelated"'), anchor(X, 'Gushwork on X', 'href="https://else.example"'),
            anchor('https://x.com/share', 'Gushwork on X'), anchor('https://x.com/help', 'Gushwork on X'),
            anchor('https://help.x.com/gushwork', 'Gushwork on X'), anchor(X + '?lang=en', 'Gushwork on X'),
            anchor(X + '#top', 'Gushwork on X'), anchor('http://x.com/gushwork', 'Gushwork on X'),
            anchor('https://www.x.com:443/gushwork', 'Gushwork on X'),
            anchor('https://user@x.com/gushwork', 'Gushwork on X'),
            anchor('https://x.com.attacker.invalid/gushwork', 'Gushwork on X'),
            anchor('https://x.com/%67ushwork', 'Gushwork on X'),
            anchor('https://www.linkedin.com/in/gushwork', 'Gushwork on LinkedIn'),
            anchor('https://www.youtube.com/watch', 'Gushwork on YouTube'),
            anchor('https://www.facebook.com/help', 'Gushwork on Facebook'),
            anchor('https://www.instagram.com/p/case/', 'Gushwork on Instagram'),
            anchor(X, 'Gushwork on X', 'hidden'), anchor(X, 'Gushwork on X', 'inert'),
            f'<div aria-hidden="true">{x}</div>', f'<div style="display: none">{x}</div>',
            f'<template>{x}</template>', f'<blockquote>{x}</blockquote>',
            f'<a href="{X}" aria-label="Gushwork on X">{good}</a>',
            f'<a href="{X}">{x}</a>', f'<link rel="preconnect" href="{X}">',
            f'<a href="{X}">Gushwork on X</a>',
        ]
        for fragment in bad:
            with self.subTest(fragment=fragment):
                body = html(GUSHWORK, f'<main>{x}</main><footer>{fragment}{good}</footer>')
                row = observation(GUSHWORK, body)
                self.assertEqual([lead['url'] for lead in row['labelled_footer_social_leads']], [INSTAGRAM])

    def test_company_crawl_counts_leads_but_never_fetches_socials(self):
        home = GUSHWORK['website'].rstrip('/') + '/'
        requests = []

        class Transport:
            def request(self, url, *args, **kwargs):
                requests.append(url)
                if url != home:
                    raise AssertionError(f'Unexpected request to {url}')
                body = html(GUSHWORK, '<footer>' + anchor(X, 'Gushwork on X') + '</footer>', name='', org=True)
                return 200, {}, body, home

        with TemporaryDirectory() as tmp:
            seed = Path(tmp) / 'approved.csv'
            seed.write_text(f'partner,official_website,approved,asset_hosts\nGushwork,{home},yes,\n')
            args = SimpleNamespace(approved=seed, partner='Gushwork', limit=1, follow=2, delay=2,
                                   out=Path(tmp), logo_limit=2, stage_company_logos=False)
            result = crawl.crawl_company_profiles([GUSHWORK], args, Transport())
        self.assertEqual(requests, [home])
        self.assertEqual(result['coverage']['labelled_footer_social_observations'], 1)
        self.assertEqual(result['coverage']['organization_social_observations'], 1)
        self.assertEqual(result['coverage']['founder_social_card_observations'], 0)
