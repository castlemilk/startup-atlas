import csv
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('atlas_crawl',Path(__file__).resolve().parents[1]/'scripts/crawl.py')
crawl=importlib.util.module_from_spec(spec); spec.loader.exec_module(crawl)

class ExtractionTests(unittest.TestCase):
    def test_news_publication_uses_bound_assertions_not_fetch_time(self):
        url = 'https://issuer.example/news/round'
        article = {'final_url': url, 'checked_at': '2026-11-30T00:00:00Z',
                   'article_markup': {'date_evidence': [{'value': '2026-03-17'}]}}
        self.assertEqual(crawl.news_publication_hint(article), ('2026-03-17', 'reported'))
        article['structured_data'] = [{'@type': 'NewsArticle', 'url': url,
                                       'datePublished': '2026-03-18T09:00:00+11:00'}]
        self.assertEqual(crawl.news_publication_hint(article), ('', 'conflict'))
        article['structured_data'][0]['url'] = 'https://issuer.example/news/other'
        self.assertEqual(crawl.news_publication_hint(article), ('2026-03-17', 'reported'))
        article['article_markup'] = {}
        self.assertEqual(crawl.news_publication_hint(article), ('', 'missing'))
        article['article_markup'] = {'truncated': True}
        self.assertEqual(crawl.news_publication_hint(article), ('', 'incomplete'))


    def test_ascenda_canonical_seed_reaches_metadata_without_opening_redirect_guard(self):
        # The 30 Nov issuer check saw this exact apex -> www move. The
        # response bodies here are fixtures; DNS and HTTP are not accessed.
        old, new = 'https://ascenda.one/', 'https://www.ascenda.one/'
        calls = []
        def open_page(req, timeout):
            calls.append(req.full_url)
            class Response:
                status = 301 if req.full_url == old else 200
                headers = ({'Location': new} if req.full_url == old
                           else {'Content-Type': 'text/html'})
                def __enter__(self): return self
                def __exit__(self, *exc): return None
                def read(self, limit):
                    return b'<meta name="description" content="Issuer profile receipt">'
            return Response()
        args = types.SimpleNamespace(approved=crawl.ROOT / 'data/company-profile-seeds.csv',
                                     partner='Ascenda', mode='company-profiles', limit=1, follow=0)
        with patch.object(crawl.socket, 'getaddrinfo',
                          return_value=[(None, None, None, None, ('8.8.8.8', 443))]):
            transport = crawl.Transport()
            transport.opener = types.SimpleNamespace(open=open_page)
            with self.assertRaisesRegex(crawl.CrawlError, 'redirect leaves the approved HTTPS host'):
                transport.request(old, 'ascenda.one')
            self.assertEqual(calls, [old])
            calls.clear()
            packet = crawl.crawl_company_profiles(crawl._load_tracked_startups(), args, transport)
        self.assertEqual(calls, [new])
        self.assertEqual(packet['results'][0]['pages'][0]['status'], 'ok')
        self.assertEqual([row['description'] for row in packet['candidates']
                          if row['kind'] == 'company-profile'], ['Issuer profile receipt'])

    def test_google_anz_cohort_logo_evidence_from_same_card_only(self):
        # Minimized bounded publisher capture, 2026-11-30. The old generic
        # logo list kept these as unattributed image URLs.
        source = 'https://startup.google.com/programs/accelerator/australia-new-zealand/'
        cdn = 'https://www.gstatic.com/marketing-cms/assets/images/'
        mark = cdn + '00/11/totex.webp'
        other = cdn + '00/22/other.webp'
        bower = cdn + '00/11/bower.webp'
        def card(name, site, alt, asset, extra=''):
            return (f'<a class="accelerator-alumni-card glue-card" data-category="accelerator" '
                    f'data-action="alumni card" data-label="{name}" href="{site}">'
                    f'<div {extra}><img alt="{alt}" src="{asset}"></div></a>')
        totex = 'https://www.totexenergy.com/'
        controls = (
            card('Totex Energy', totex, 'Totex Energy logo', mark)
            + card('Bower', 'https://bowerlabs.ai/', 'Bower labs logo', bower)
            + card('Totex Energy', totex, 'TOTEX', other)  # Startmate portrait label
            + card('Totex Energy', totex, 'Totex Energy logo', other, 'hidden')
            + card('Totex Energy', totex, 'Bower logo', other)
            + card('Totex Energy', 'https://totexenergy.com/', 'Totex Energy logo', other)
            + card('Totex Energy', totex, 'Totex Energy logo', 'https://elsewhere.example/logo.webp')
        )
        def document(cards, canonical=source):
            return (f'<html><head><link rel="canonical" href="{canonical}"></head><body><main>'
                    '<div class="accelerator-alumnus gray-background load-more-section-gray cloud">'
                    f'{cards}</div>'
                    '<div class="accelerator-alumnus white-background load-more-section cloud">'
                    + card('Totex Energy', totex, 'Totex Energy logo', other)
                    + '</div></main></body></html>').encode()
        rows = crawl.extract_page(document(controls), source)['issuer_logo_candidates']
        self.assertEqual([(r['company'], r['url']) for r in rows],
                         [('Bower', bower), ('Totex Energy', mark)])
        self.assertTrue(all(r['review_required'] and r['source_url'] == source for r in rows))
        conflict = crawl.extract_page(document(controls + card('Totex Energy', totex, 'Totex Energy logo', other)), source)
        self.assertEqual([r['company'] for r in conflict['issuer_logo_candidates']], ['Bower'])
        shared = (card('Bower', 'https://bowerlabs.ai/', 'Bower labs logo', mark)
                  + card('Totex Energy', totex, 'Totex Energy logo',
                         mark + '=n-w600-h298-fcrop64=1,00000000ffffffff-rw'))
        self.assertNotIn('issuer_logo_candidates', crawl.extract_page(document(shared), source))
        self.assertNotIn('issuer_logo_candidates', crawl.extract_page(document(controls), source + '?copy=1'))
        self.assertNotIn('issuer_logo_candidates', crawl.extract_page(document(controls, source + 'other/'), source))

    def test_google_anz_resolves_reviewed_mentana_name_without_merging_by_domain(self):
        source = crawl.GOOGLE_ANZ_ROSTER
        site = 'https://www.mentana.ai/'
        mark = ('https://www.gstatic.com/marketing-cms/assets/images/1f/78/'
                'b9cd74cd492698c56cc861a45bed/mentana-logo-text-horizontal-colour-20260207-quan-pham-1.webp'
                '=n-w600-h300-fcrop64=1,0000013cffffffff-rw')
        other = 'https://www.gstatic.com/marketing-cms/assets/images/00/22/other.webp'

        def card(name, website, alt, asset=mark):
            return (f'<a class="accelerator-alumni-card glue-card" data-category="accelerator" '
                    f'data-action="alumni card" data-label="{name}" href="{website}">'
                    f'<img alt="{alt}" src="{asset}"></a>')

        def extract(cards):
            html = (f'<html><head><link rel="canonical" href="{source}"></head><body><main>'
                    '<div class="accelerator-alumnus gray-background load-more-section-gray cloud">'
                    f'{cards}</div></main></body></html>')
            return crawl.extract_page(html.encode(), source).get('issuer_logo_candidates', [])

        mentana = card('Mentana', site, 'Mentana logo')
        self.assertEqual(extract(mentana), [{
            'company': 'PI.EXCHANGE', 'url': mark, 'company_website': site,
            'issuer_card_name': 'Mentana', 'issuer_card_website': site,
            'source_url': source, 'kind': 'issuer-cohort-logo', 'review_required': True,
        }])
        self.assertEqual(extract(card('Mentana', 'https://mentana.ai/', 'Mentana logo')), [])
        self.assertEqual(extract(card('Other AI', site, 'Other AI logo')), [])
        self.assertEqual(extract(card('Mentana', site, 'PI.EXCHANGE logo')), [])
        canonical = card('PI.EXCHANGE', site, 'PI.EXCHANGE logo')
        self.assertEqual([row['company'] for row in extract(canonical)], ['PI.EXCHANGE'])
        self.assertEqual(extract(mentana + canonical), extract(mentana))
        self.assertEqual(extract(canonical + mentana), extract(mentana))
        self.assertEqual(extract(mentana + card('PI.EXCHANGE', site, 'PI.EXCHANGE logo', other)), [])
        bower = card('Bower', 'https://bowerlabs.ai/', 'Bower labs logo', mark.split('=n-', 1)[0])
        self.assertEqual(extract(mentana + bower), [])
        with patch.object(crawl, '_load_tracked_startups',
                          return_value=[{'name': 'PI.EXCHANGE', 'website': 'https://pi.exchange/'}]):
            self.assertEqual(extract(mentana), [])
        with patch.object(crawl, '_load_tracked_startups',
                          return_value=[{'name': 'PI.EXCHANGE', 'website': site},
                                        {'name': 'Mentana', 'website': 'https://other.example/'}]):
            self.assertEqual(extract(mentana), [])

    def test_source_labels_and_context_skip_hidden_media(self):
        # Replayed pattern: a case-study card's visible headline was surrounded
        # by CSS in saved newsroom link labels. Do not remove visible prose.
        source = 'https://example.com/news'
        parser = crawl.PageParser(source)
        parser.feed("""<article>
          <h2><a href="/study"><style>.card{width:100px}</style>
          <span>Customer case study</span><script>const hidden = "US$90 million";</script></a></h2>
          <p><style>.copy{color:red}</style>Issuer raised US$8 million.</p>
          <a href="/label" aria-label="Accessible source"><style>.icon{opacity:0}</style></a>
          <a href="/math">x &lt; y { width:100px }</a>
          <a href="/hidden"><script>const hiddenOnly = 1;</script></a>
          <script type="application/ld+json">{"@type":"Article","headline":"Structured headline"}</script>
          </article>""")
        by_url = {row['url']: row for row in parser.links}
        self.assertEqual(parser.headings, [{'level': 'h2', 'text': 'Customer case study'}])
        self.assertEqual(by_url['https://example.com/study'], {
            'url': 'https://example.com/study', 'text': 'Customer case study',
            'context': 'Issuer raised US$8 million.',
        })
        self.assertEqual(by_url['https://example.com/label']['text'], 'Accessible source')
        self.assertEqual(by_url['https://example.com/math']['text'], 'x < y { width:100px }')
        self.assertNotIn('https://example.com/hidden', by_url)
        self.assertIn('Issuer raised US$8 million.', parser.text)
        self.assertFalse(any('US$90 million' in text for text in parser.text))
        self.assertEqual(parser.structured, [{'@type': 'Article', 'headline': 'Structured headline'}])

    def test_page_fetch_coverage_distinguishes_empty_success_from_total_failure(self):
        success=crawl.page_fetch_coverage([{'pages':[{'status':'ok'}]}],[])
        failure=crawl.page_fetch_coverage([{'pages':[{'status':'skipped','reason':'DNS failure'}]}],[])
        self.assertEqual(success['fetch_status'],'all_succeeded')
        self.assertEqual(failure['fetch_status'],'none_succeeded')
        self.assertEqual(failure['pages_skipped_or_failed'],1)
        self.assertEqual(success['unreviewed_candidates'],0)
        self.assertEqual(failure['unreviewed_candidates'],0)

    def test_page_fetch_coverage_preserves_partial_and_unattempted_states(self):
        partial=crawl.page_fetch_coverage([{'pages':[{'status':'ok'},{'status':'skipped'}]}, {'pages':[{}]}],[{'review_required':True}])
        self.assertEqual(partial['fetch_status'],'partial')
        self.assertEqual(partial['sources_attempted'],2)
        self.assertEqual(partial['pages_attempted'],3)
        self.assertEqual(partial['pages_succeeded'],1)
        self.assertEqual(partial['pages_skipped_or_failed'],2)
        self.assertEqual(partial['unreviewed_candidates'],1)
        self.assertEqual(crawl.page_fetch_coverage([],[])['fetch_status'],'not_attempted')

    def test_news_run_report_classifies_all_four_source_states(self):
        previous={'generated_at':'2026-11-29T00:00:00Z',
                  'results':[{'name':'Alpha'},{'name':'Beta'},{'name':'Gamma'},{'name':'Dropped'}],
                  'candidates':[
                      {'source_id':'alpha','source_name':'Alpha','url':'https://alpha.example/old'},
                      {'source_id':'beta','source_name':'Beta','url':'https://beta.example/same'},
                      {'source_id':'gamma','source_name':'Gamma','url':'https://gamma.example/was-here'}]}
        results=[{'name':'Alpha','pages':[{'status':'ok'}]},
                 {'name':'Beta','pages':[{'status':'ok'}]},
                 {'name':'Gamma','pages':[{'status':'skipped','reason':'DNS failure'}]}]
        candidates=[
            {'source_id':'alpha','source_name':'Alpha','url':'https://alpha.example/old'},
            {'source_id':'alpha','source_name':'Alpha','url':'https://alpha.example/new'},
            {'source_id':'beta','source_name':'Beta','url':'https://beta.example/same'}]
        report=crawl.news_run_report(results,candidates,previous)
        self.assertEqual(report['previous_generated_at'],'2026-11-29T00:00:00Z')
        self.assertEqual(report['newly_discovered'],['Alpha'])
        self.assertEqual(report['unchanged'],['Beta'])
        self.assertEqual(report['unreachable'],['Gamma'])
        self.assertEqual(report['missing'],['Dropped'])
        self.assertEqual(report['new_candidate_urls'],1)

    def test_news_run_report_first_run_claims_no_comparison(self):
        results=[{'name':'Alpha','pages':[{'status':'ok'}]}]
        candidates=[{'source_id':'alpha','source_name':'Alpha','url':'https://alpha.example/a'}]
        report=crawl.news_run_report(results,candidates,None)
        self.assertIsNone(report['previous_generated_at'])
        self.assertEqual(report['newly_discovered'],['Alpha'])
        self.assertEqual(report['unchanged'],[])
        self.assertEqual(report['missing'],[])
        self.assertEqual(report['new_candidate_urls'],1)

    def test_profile_media_candidates_preserve_sources_and_require_review(self):
        page={'final_url':'https://example.com/team','checked_at':'2026-11-13', **crawl.extract_page(b'<img alt="Ada Example" src="/ada.jpg"><a href="https://www.linkedin.com/in/ada">LinkedIn</a>', 'https://example.com/team')}
        candidates=crawl.extract_profile_media_leads('Example',page,'people')
        self.assertEqual({x['kind'] for x in candidates},{'image','social'})
        self.assertTrue(all(x['source_url']=='https://example.com/team' and x['review_required'] for x in candidates))
    def test_social_resource_hint_never_masks_labelled_anchor(self):
        # Crawl #46 included a YouTube JPEG preload as a social candidate.
        # A same-URL hint can also come before a genuine labelled anchor.
        source='https://www.joinef.com/'
        thumbnail='https://img.youtube.com/vi/B_cm9tcJldo/maxresdefault.jpg'
        channel='https://www.youtube.com/@Join_ef'
        hint=f'<link rel="preload" as="fetch" href="{channel}">'
        link=f'<a href="{channel}" aria-label="YouTube"></a>'
        prefix=f'<link rel="preload" as="image" href="{thumbnail}">'
        prefix+='<a href="https://youtube.com.example.org/@Join_ef">Lookalike</a>'
        for dom in (hint+link,link+hint):
            with self.subTest(dom=dom):
                page={'final_url':source,'checked_at':'2026-11-23',
                      **crawl.extract_page((prefix+dom+link).encode(),source)}
                self.assertIn(thumbnail,[r['url'] for r in page['links']])
                rows=crawl.extract_profile_media_leads('Entrepreneur First',page,'homepage')
                self.assertEqual([(r['candidate_url'],r['name']) for r in rows],[(channel,'YouTube')])
                self.assertTrue(rows[0]['review_required'])
        page={'final_url':source,'checked_at':'2026-11-23',
              **crawl.extract_page((prefix+hint).encode(),source)}
        self.assertEqual(crawl.extract_profile_media_leads('Entrepreneur First',page,'homepage'),[])
        self.assertEqual(crawl.extract_profile_media_leads(
            'Entrepreneur First',{k:v for k,v in page.items() if k!='profile_social_links'},'homepage'),[])

    def test_company_homepage_social_item_icons_are_review_only(self):
        # Reduced from Eucalyptus's public navbar: both anchors are empty
        # and their platform is indicated by a separate class token.
        source = 'https://www.eucalyptus.health/'
        li = 'https://www.linkedin.com/company/eucalyptusvc/'
        ig = 'https://www.instagram.com/eucalyptus.health/'
        positive = (
            f'<a href="{li}" class="social-item linkedin w-inline-block"></a>'
            f'<a href="{ig}" class="social-item instagram w-inline-block"></a>'
        )
        unrelated = 'https://www.youtube.com/@Eucalyptus'
        html = (
            f'<link rel="preload" href="{li}"><nav>{positive}{positive}'
            '<a class="social-item linkedin" href="https://www.linkedin.com/in/person/"></a>'
            '<a class="social-item instagram" href="https://www.instagram.com/p/demo/"></a>'
            '<a class="social-item linkedin" href="https://www.linkedin.com/company/hidden/" hidden></a>'
            '<a class="social-item linkedin" href="https://www.linkedin.com/company/else/?q=1"></a>'
            '<div aria-hidden="true"><a class="social-item linkedin" href="https://www.linkedin.com/company/inactive/"></a></div>'
            '<a class="social-item instagram" href="https://www.instagram.com/accounts/"></a>'
            '<a class="social-item linkedin" href="https://www.linkedin.com.evil.org/company/else/"></a>'
            '<a class="social-item instagram" href="https://www.linkedin.com/company/mismatch/"></a>'
            '<template><a class="social-item linkedin" href="https://www.linkedin.com/company/template/"></a></template>'
            '</nav>'
            '<main><a class="social-item linkedin" href="https://www.linkedin.com/company/client/"></a></main>'
            f'<a href="{unrelated}" aria-label="YouTube"></a>'
        ).encode()
        for url, company, expected in (
            (source, 'Eucalyptus', [unrelated, li, ig]),
            (source + 'about', 'Eucalyptus', [unrelated]),
            (source, None, [unrelated]),
        ):
            with self.subTest(url=url, company=company):
                extracted = crawl.extract_page(html, url, company_name=company)
                rows = crawl.extract_profile_media_leads('Eucalyptus', {
                    **extracted, 'final_url': url, 'checked_at': '2026-11-30',
                }, 'homepage')
                self.assertEqual([r['candidate_url'] for r in rows], expected)
                self.assertTrue(all(r['review_required'] and r['source_url'] == url for r in rows))
                self.assertNotIn(ig, [r['url'] for r in extracted['links']])
                self.assertNotIn('founder_card_links', extracted)
                self.assertEqual(crawl.company_profile_observation({'name': 'Eucalyptus', 'website': source}, {
                    **extracted, 'final_url': url, 'checked_at': '2026-11-30',
                }).get('organization_social_claims', []), [])

    def test_go1_homepage_footer_icons_are_exact_review_leads(self):
        # Reduced from the public homepage inspected after run 60. The saved
        # run contains extracted metadata, not the raw HTML from that run.
        source = 'https://www.go1.com/'
        linkedin = 'https://www.linkedin.com/company/go1/'
        youtube = 'https://www.youtube.com/channel/UCL0rzER3FHXQMjAziF31wgA'

        def anchor(url, *, extra='', css='flex h-5 items-center'):
            return (f'<a target="_blank" class="{css}" rel="noreferrer" href="{url}" {extra}>'
                    '<svg viewBox="0 0 24 24"><path d="M0 0"/></svg></a>')

        html = (
            f'<link rel="preload" href="{linkedin}"><nav>{anchor(linkedin)}</nav><footer>'
            + anchor(linkedin) + anchor(youtube) + anchor(youtube)
            + anchor('https://www.linkedin.com/in/somebody/')
            + anchor('https://www.youtube.com/@somebody')
            + anchor(youtube + '?v=1') + '</footer>'
        )
        for url, company, page, expected in (
            (source, 'Go1', html, [linkedin, youtube]),
            (source, 'Go1', f'<nav>{anchor(linkedin)}</nav><main>{anchor(youtube)}</main>', []),
            (source, 'Go1', f'<footer>{anchor(linkedin, extra="hidden")}</footer>', []),
            (source, 'Go1', f'<footer aria-hidden="true">{anchor(youtube)}</footer>', []),
            (source, 'Go1', f'<footer>{anchor(youtube, css="unrelated")}</footer>', []),
            (source, 'Go1', f'<footer>{anchor(linkedin, extra='aria-label="Company LinkedIn"')}</footer>', [linkedin]),
            (source + 'about-us', 'Go1', html, []),
            ('https://example.com/', 'Example', html, []),
            (source, None, html, []),
        ):
            with self.subTest(url=url, company=company, expected=expected):
                extracted = crawl.extract_page(page.encode(), url, company_name=company)
                rows = crawl.extract_profile_media_leads('Go1', {
                    **extracted, 'final_url': url, 'checked_at': '2026-12-04',
                }, 'homepage')
                self.assertEqual([r['candidate_url'] for r in rows], expected)
                self.assertTrue(all(r['kind'] == 'social' and r['review_required']
                                    and r['source_url'] == url for r in rows))

    def test_360learning_footer_image_alts_are_scoped_review_leads(self):
        source = 'https://360learning.com/'
        linkedin = 'https://www.linkedin.com/company/360learning/'
        instagram = 'https://www.instagram.com/360learningsuite/'
        youtube = 'https://www.youtube.com/channel/UCFnvDYsEPBZjEnYEm4Er72w'
        def icon(url, alt, extra=''):
            return f'<a href="{url}" {extra}><img alt="{alt}" src="/icon.svg"></a>'
        li = icon(linkedin, 'Linkedin logo to access 360Learning Linkedin page')
        ig = icon(instagram, 'Instagram logo to access 360Learning Instagram channel')
        yt = icon(youtube, 'YouTube logo to access 360Learning YouTube channel')
        good = f'<footer>{li}{ig}{yt}{ig}</footer>'
        bad = ('<footer><section aria-hidden="true">' + li + '</section>'
               + ig.replace('<img', '<img hidden')
               + yt.replace('<a ', '<a hidden ')
               + li.replace('</a>', '<img alt="Different platform"></a>')
               + ig.replace('360Learning Instagram channel', 'Another company Instagram channel')
               + yt.replace(youtube, youtube + '?share=1')
               + li.replace('www.linkedin.com', 'www.linkedin.com.example.org')
               + '<template>' + li + '</template></footer><main>' + yt + '</main>')
        for url, company, markup, expected in (
            (source, '360Learning', good, [linkedin, instagram, youtube]),
            (source, '360Learning', bad, []),
            (source, 'Another firm', good, []),
            (source, None, good, []),
            (source + 'about', '360Learning', good, []),
            ('https://www.360learning.com/', '360Learning', good, []),
        ):
            with self.subTest(url=url, company=company, expected=expected):
                page = {'final_url':url, 'checked_at':'2026-12-07',
                        **crawl.extract_page(markup.encode(), url, company_name=company)}
                leads = [r for r in crawl.extract_profile_media_leads('360Learning', page, 'homepage')
                         if r['kind'] == 'social']
                self.assertEqual([r['candidate_url'] for r in leads], expected)
                self.assertTrue(all(r['review_required'] and r['source_url']==url for r in leads))
                self.assertFalse(set(expected) & {r['url'] for r in page['links']})
                self.assertNotIn('founder_card_links', page)

    def test_terria_visible_author_card_stages_only_the_scoped_http_profile(self):
        # Reduced 30 November capture: ba1eb1bd6d1fcf4c5ba99eca20f44b8b817661753252327572adc24589f3cbea.
        source = crawl.TERRIA_AUTHOR_ARTICLE
        raw = 'http://www.linkedin.com/in/ana-belgun-05967253'
        https = 'https://' + raw.removeprefix('http://')
        official = 'https://www.linkedin.com/company/terria/'
        canonical = f'<head><link rel="canonical" href="{source}"></head>'
        card = ('<div class="blog-item-author-profile-wrapper" data-content-field="author">'
                '<a href="/insights?author=reviewed"><span class="author-name">Ana Belgun</span></a>'
                '<div class="author-bio"><p><strong>Co-Founder/CEO</strong></p></div>'
                f'<a href="{raw}" class="author-website">{raw}</a></div>')
        baseline = f'<footer><a href="{official}">LinkedIn</a></footer>'
        company = {'name': 'Terria', 'website': 'https://terria.com/', 'founders': [{'name': 'Ana Belgun'}]}
        for case, visible, origin, markup, record in (
            ('valid', card, source, canonical, company),
            ('template', f'<template>{card}</template>', source, canonical, company),
            ('hidden', f'<div hidden>{card}</div>', source, canonical, company),
            ('hidden role', card.replace('<strong>', '<strong aria-hidden="true">'), source, canonical, company),
            ('split cards', card.replace('Co-Founder/CEO', 'Advisor') + card.replace('Ana Belgun', 'Another Person'), source, canonical, company),
            ('outside card', card.replace('<a href="' + raw, '</div><a href="' + raw), source, canonical, company),
            ('staff', card.replace('Co-Founder/CEO', 'Advisor'), source, canonical, company),
            ('redirect', card.replace(raw, raw + '?redirect=other'), source, canonical, company),
            ('userinfo', card.replace('www.linkedin.com', 'lookalike@www.linkedin.com'), source, canonical, company),
            ('lookalike', card.replace('www.linkedin.com', 'www.linkedin.com.example.org'), source, canonical, company),
            ('link text mismatch', card.replace(raw + '</a>', 'different</a>'), source, canonical, company),
            ('wrong canonical', card, source, canonical.replace(source, 'https://terria.com/insights/another'), company),
            ('another article', card, source + '-copy', canonical.replace(source, source + '-copy'), company),
            ('no reviewed roster', card, source, canonical, dict(company, founders=[])),
            ('not company mode', card, source, canonical, dict(company, name=None)),
        ):
            with self.subTest(case=case):
                data = crawl.extract_page((markup + '<body>' + visible + baseline + '</body>').encode(),
                                          origin, company_name=record['name'])
                page = dict(data, final_url=origin, checked_at='2026-11-30')
                rows = list(crawl.observed_founder_social_cards(record, page))
                observed = [(r['name'], r['candidate_url'], r['observed_url'], r['status'], r['review_required'])
                            for r in rows]
                self.assertEqual(observed, [('Ana Belgun', https, raw, 'not_fetched', True)] if case == 'valid' else [])
                self.assertEqual([r['url'] for r in data['profile_social_links']], [official])
                self.assertNotIn(https, [r['url'] for r in data['links']])

    def test_company_home_review_queue_collapses_only_bare_linkedin_slash_duplicates(self):
        source = 'https://www.skykraft.com.au/'
        plain = 'https://www.linkedin.com/company/skykraft-pty-ltd'
        tracked = plain + '/?trk=source'
        other = [
            tracked, plain + '?trk=source',
            plain.replace('www.', 'au.') + '/',
            plain.replace('skykraft-', 'Skykraft-') + '/',
            plain + '/posts', plain + '/posts/',
            'https://www.linkedin.com/in/example', 'https://www.linkedin.com/in/example/',
            'https://www.youtube.com/@skykraft', 'https://www.youtube.com/@skykraft/',
        ]
        links = [plain, plain + '/', *other]
        body = ('<body>' + ''.join(f'<a href="{url}">Profile {i}</a>'
                                 for i, url in enumerate(links)) + '</body>').encode()
        def extract(source, company=None):
            return crawl.extract_page(body, source, company_name=company)
        company = extract(source, 'Skykraft')
        self.assertEqual([r['url'] for r in company['profile_social_links']], [plain, *other])
        self.assertEqual(company['profile_social_links'][0]['text'], 'Profile 0')
        reverse = crawl.extract_page(
            f'<a href="{plain}/">First</a><a href="{plain}">Second</a>'.encode(),
            source, company_name='Skykraft')
        self.assertEqual(reverse['profile_social_links'], [{'url': plain + '/', 'text': 'First'}])
        self.assertEqual([r['url'] for r in company['links']], links, 'raw evidence is unchanged')
        self.assertEqual([r['url'] for r in extract(source)['profile_social_links']], links)
        self.assertEqual([r['url'] for r in extract(source + 'about', 'Skykraft')['profile_social_links']], links)
        self.assertEqual([r['url'] for r in extract(source + '?preview=1', 'Skykraft')['profile_social_links']], links)

    def test_team_image_reused_alt_is_review_evidence_not_identity(self):
        # FloodMapp /our-team reuses "Peter" beside several different named
        # staff cards. Preserve the label and URLs, without promoting either
        # role or portrait. A nearby, uniquely labelled image is unchanged.
        source='https://example.com/our-team'
        html=b'''<div><img alt="Peter" src="/juliette.webp"><p>Juliette Murphy</p></div>
        <div><img alt=" peter " src="/ryan.webp"><p>Ryan Prosser</p></div>
        <div><img alt="Ada Example" src="/ada.webp"><p>Ada Example</p></div>
        <img alt="Ada Example" src="/ada.webp?size=large">
        <img alt="Ada Example" src="/ada.webp">
        <template><img alt="Ada Example" src="/inactive.webp"></template>'''
        page={'final_url':source,'checked_at':'2026-11-22',**crawl.extract_page(html,source)}
        rows=crawl.extract_profile_media_leads('Example',page,'people')
        self.assertEqual([row['name'] for row in rows],['Peter',' peter ','Ada Example','Ada Example'])
        self.assertEqual([row.get('label_distinct_image_paths') for row in rows],[2,2,None,None])
        self.assertTrue(all(row['kind']=='image' and row['review_required'] for row in rows))
        self.assertEqual(list(crawl.professional_bio_observations(
            {'name':'Example','founders':[{'name':'Juliette Murphy'},{'name':'Ryan Prosser'}]},
            page,set())),[])

    def test_profile_media_dedupes_identical_image_leads_before_cap(self):
        first = {'url': 'https://example.com/ada.jpg?size=large', 'alt': 'Ada Example'}
        different_caption = {**first, 'alt': 'Different source caption'}
        different_size = {**first, 'url': 'https://example.com/ada.jpg?size=small'}
        page = {'final_url': 'https://example.com/team', 'checked_at': '2026-11-21',
                'image_candidates': [first] * 100 + [different_caption, different_size],
                'links': [{'url': 'https://www.linkedin.com/in/ada', 'text': 'LinkedIn'}]}
        rows = crawl.extract_profile_media_leads('Example', page, 'people')
        self.assertEqual([(row['kind'], row['candidate_url'], row['name']) for row in rows], [
            ('image', first['url'], first['alt']),
            ('image', different_caption['url'], different_caption['alt']),
            ('image', different_size['url'], different_size['alt']),
            ('social', 'https://www.linkedin.com/in/ada', 'LinkedIn'),
        ])
        other_page = {**page, 'final_url': 'https://example.com/about'}
        other_rows = crawl.extract_profile_media_leads('Example', other_page, 'about')
        self.assertEqual([row['source_url'] for row in other_rows], [other_page['final_url']] * 4)
        self.assertTrue(all(row['review_required'] for row in rows + other_rows))
        distinct_images = [{'url': f'https://example.com/{i}.png'} for i in range(101)]
        many_rows = crawl.extract_profile_media_leads('Example', {**page, 'image_candidates': distinct_images}, 'people')
        self.assertEqual(len(many_rows), 101)
        self.assertEqual(many_rows[99]['candidate_url'], distinct_images[99]['url'])
        self.assertEqual(many_rows[100]['kind'], 'social')

    def test_directory_coverage_counts_unmatched_and_failed_without_claiming_completeness(self):
        pages=[{'name':'Source','pages':[{'status':'ok','final_url':'https://example.com/'},{'status':'skipped'}]}]
        candidates=[{'source_name':'Source','existing_lead_exact':True},{'source_name':'Source','existing_lead_exact':False}]
        report=crawl.directory_coverage(pages,candidates,[],1)
        self.assertTrue(report['truncated'])
        self.assertEqual(report['sources'][0]['unmatched_names'],1)
        self.assertEqual(report['sources'][0]['pages_skipped_or_failed'],1)
        self.assertEqual(report['returned_candidates'],1)
    def test_request_url_encodes_spaces_without_double_encoding_or_losing_query(self):
        self.assertEqual(crawl.normalize_request_url('https://example.com/artesian logos/a%20b.png?q=one two&x=1'), 'https://example.com/artesian%20logos/a%20b.png?q=one%20two&x=1')
        with self.assertRaises(crawl.CrawlError):
            crawl.normalize_request_url('https://example.com/bad\npath')
    def test_captured_logo_resolution_is_reported_without_decoding(self):
        png=b'\x89PNG\r\n\x1a\n'+b'\x00\x00\x00\rIHDR'+(32).to_bytes(4,'big')+(32).to_bytes(4,'big')
        self.assertEqual(crawl.logo_resolution(png,'png'),{'width':32,'height':32,'quality':'small raster'})
        self.assertEqual(crawl.logo_resolution(b'<svg/>','svg'),{'quality':'vector'})
        self.assertEqual(crawl.logo_resolution(b'bad','png'),{'quality':'unknown'})
    def test_partner_update_candidates_require_matching_approved_identity_and_success(self):
        approved=[{'name':'Example','url':'https://example.com/'}]
        page={'status':'ok','url':'https://example.com/','final_url':'https://example.com/','checked_at':'2026-01-01','metadata':{'description':'  Venture capital  for founders. '}}
        snapshot={'mode':'logos','results':[{'name':'Example','url':'https://example.com/','pages':[page]},{'name':'Other','url':'https://example.com/','pages':[page]}]}
        candidates=crawl.partner_update_candidates(snapshot,approved)['candidates']
        self.assertEqual(len(candidates),1)
        self.assertTrue(candidates[0]['review_required'])
        self.assertEqual(candidates[0]['suggested_record']['description'],'Venture capital for founders.')
        self.assertNotIn('reviewed_at',candidates[0]['suggested_record'])
        page['status']='skipped'
        self.assertEqual(crawl.partner_update_candidates(snapshot,approved)['candidates'],[])
    def test_lazy_logo_variants_icons_and_metadata_are_candidates(self):
        source=b'''<head><meta itemprop="logo" content="/meta.svg"><link rel="apple-touch-icon" href="/touch.png"></head><body><img class="brandLogo" data-src="/lazy.svg" src="data:image/gif;base64,R0lG" data-srcset="/small.svg 1x, https://cdn.example.com/large.svg 2x"><img alt="company logo" srcset="data:image/png;base64,AAAA 1x, /invalid.png 2x"></body>'''
        rows=crawl.extract_page(source,'https://example.com/')['logo_candidates']
        urls={row['url']:row for row in rows}
        self.assertEqual(set(urls),{'https://example.com/lazy.svg','https://example.com/small.svg','https://cdn.example.com/large.svg','https://example.com/touch.png','https://example.com/meta.svg'})
        self.assertEqual(urls['https://example.com/touch.png']['kind'],'site-icon')
        self.assertEqual(urls['https://example.com/meta.svg']['kind'],'metadata-logo')
        self.assertFalse(urls['https://cdn.example.com/large.svg']['same_host'])
        self.assertTrue(all(row['review_required'] for row in rows))
    def test_floodmapp_wix_srcset_preserves_complete_logo_urls(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/floodmapp-wix-logo-srcset.json').read_text())
        rows = crawl.extract_page(fixture['html'].encode(), fixture['source'])['logo_candidates']
        self.assertEqual([row['url'] for row in rows], fixture['expected_logo_urls'])
        self.assertTrue(all(row['review_required'] and not row['same_host'] for row in rows))
        self.assertTrue(all(row['evidence']['home_link'] for row in rows))
        class NoRequests:
            def request(self, *_args, **_kwargs):
                raise AssertionError('Unapproved asset host must not reach transport')
        with tempfile.TemporaryDirectory() as tmp:
            staged = crawl.stage_logo_candidates(
                [{'name':'FloodMapp','asset_hosts':[], 'pages':[
                    {'status':'ok','final_url':fixture['source'],'logo_candidates':rows}]}],
                types.SimpleNamespace(out=Path(tmp),logo_limit=2), NoRequests(), subject='company')
        self.assertEqual([r['status'] for r in staged], ['not_fetched', 'not_fetched'])
        self.assertTrue(all('External asset host' in r['reason'] for r in staged))

    def test_srcset_caps_variants_and_does_not_salvage_invalid_descriptors(self):
        valid = ', '.join(f'/logo-{i}.svg {i+1}x' for i in range(9))
        html = f'<img class="logo" srcset="{valid}">'.encode()
        rows = crawl.extract_page(html, 'https://example.com/')['logo_candidates']
        self.assertEqual([row['url'] for row in rows], [f'https://example.com/logo-{i}.svg' for i in range(8)])
        html = b'<img class="logo" srcset="/invalid.svg 2x extra, /one.svg, /two.svg 200w, /bad.svg foo(/fragment, /ghost.svg), /three.svg .5x">'
        rows = crawl.extract_page(html, 'https://example.com/')['logo_candidates']
        self.assertEqual([row['url'] for row in rows], [
            'https://example.com/one.svg', 'https://example.com/two.svg', 'https://example.com/three.svg'])

    def test_brand_candidates_precede_portfolio_and_preserve_evidence(self):
        portfolio=''.join('<img class="portfolio-logo" src="/portfolio-%s.png">' % n for n in range(60))
        html=('<html><body>'+portfolio+'<header><a href="/"><img alt="Example logo" src="/brand.svg"></a></header><link rel="icon" href="/icon.png"></body></html>').encode()
        rows=crawl.extract_page(html,'https://example.com/')['logo_candidates']
        self.assertEqual(rows[0]['url'],'https://example.com/brand.svg')
        self.assertTrue(rows[0]['evidence']['home_link'])
        self.assertTrue(rows[0]['evidence']['in_header_or_nav'])
        self.assertEqual(rows[1]['url'],'https://example.com/icon.png')
        self.assertTrue(any('portfolio-' in row['url'] for row in rows))
        self.assertTrue(all(row['review_required'] for row in rows))
    def test_footer_logo_is_staged_before_icons_but_remains_unreviewed(self):
        html=b'<img class="portfolio-logo" src="/portfolio.svg"><link rel="icon" href="/icon.png"><footer><img class="logo" src="/footer-logo.svg"></footer>'
        rows=crawl.extract_page(html,'https://example.com/')['logo_candidates']
        self.assertEqual([row['url'].rsplit('/',1)[-1] for row in rows],['footer-logo.svg','icon.png','portfolio.svg'])
        self.assertTrue(rows[0]['evidence']['in_footer'])
        self.assertTrue(all(row['review_required'] for row in rows))

    def test_unrelated_external_home_link_does_not_increase_priority(self):
        html=b'<a href="https://other.example/"><img class="logo" src="/other.svg"></a><link rel="icon" href="/own.png">'
        rows=crawl.extract_page(html,'https://example.com/')['logo_candidates']
        self.assertEqual(rows[0]['kind'],'site-icon')
        self.assertFalse(rows[1]['evidence']['home_link'])

    def test_directory_table_cells_exclude_nested_tables_and_hidden_text(self):
        source=b'''<table><tr><th>Partner</th><th>Type</th></tr><tr><td><a href="https://example.org">Example <b>Ventures</b></a><script>hidden</script><table><tr><td>nested</td></tr></table></td><td>Venture Capital</td></tr></table>'''
        rows=crawl.extract_page(source,'https://example.com/')['tables'][0]['rows']
        self.assertEqual(rows[1][0]['text'],'Example Ventures')
        self.assertEqual(rows[1][0]['links'],['https://example.org'])
        self.assertEqual(rows[1][1]['text'],'Venture Capital')
    def test_logo_candidates_retain_provenance_and_do_not_assume_social_art_is_a_logo(self):
        source=b'''<html><head><link rel="icon" href="/favicon.png"><meta property="og:image" content="https://cdn.example.com/social.png"><script type="application/ld+json">{"@type":"Organization","name":"Example","logo":{"url":"/brand.svg"}}</script></head><body><img class="site-logo" src="/logo.png" alt="Example logo"></body></html>'''
        rows=crawl.extract_page(source,'https://example.com/')['logo_candidates']
        self.assertEqual([row['kind'] for row in rows],['structured-logo','site-icon','page-logo-image','social-image'])
        self.assertTrue(all(row['review_required'] and row['source']=='https://example.com/' for row in rows))
        self.assertFalse(rows[-1]['same_host'])
    def test_page_metadata_jsonld_and_bounded_same_host_follow(self):
        source=b'''<html lang="en"><head><title>Startup Program</title><meta name="description" content="Cloud credits"><meta property="og:image" content="https://example.com/logo.png"><link rel="icon" href="/favicon.svg"><script type="application/ld+json">{"@type":"Organization","name":"Example","foundingDate":"2020","url":"https://example.com/"}</script><script>alert('not visible')</script></head><body><h1>Credits for startups</h1><p>Eligibility requires a product.</p><a href="/apply">Apply now</a><a href="https://other.test/apply">Apply elsewhere</a></body></html>'''
        got=crawl.extract_page(source,'https://example.com/program')
        self.assertEqual(got['title'],'Startup Program')
        self.assertEqual(got['metadata']['description'],'Cloud credits')
        self.assertEqual(got['structured_data'][0]['foundingDate'],'2020')
        self.assertTrue(any('Eligibility' in x for x in got['signals']))
        self.assertFalse(any('not visible' in x for x in got['signals']))
        self.assertEqual(crawl.follow_links(got,'https://example.com/program',2),['https://example.com/apply'])
        self.assertEqual(crawl.follow_links(got,'https://example.com/program',0),[])
    def test_nested_program_links_and_categorised_evidence(self):
        source=b'''<li><a href="/startup-accelerator"><h3>Frontier Accelerator</h3></a><p>Up to $20,000 in credits for seed startups.</p><p>Applications close 2026-12-01.</p><p>A matching cash contribution is required.</p></li>'''
        got=crawl.extract_page(source,'https://example.com/programs')
        link=next(x for x in got['links'] if x.get('url')=='https://example.com/startup-accelerator')
        self.assertEqual(link['text'],'Frontier Accelerator')
        self.assertIn('seed startups',link['context'])
        self.assertIn('benefits',got['evidence'])
        self.assertIn('duration_and_deadlines',got['evidence'])
        self.assertIn('equity_and_cost',got['evidence'])
        self.assertTrue(all(item['source']=='https://example.com/programs' for rows in got['evidence'].values() for item in rows))
    def test_supplied_excerpts_are_explicitly_marked_as_partial(self):
        result=crawl.process_text_captures({'documents':[{'name':'Example','url':'https://example.com/program','acquisition':'search excerpt','text':'L5: Up to $5,000 in startup credits.\nL6: Credits expire in 12 months.'}]})
        row=result['results'][0]
        self.assertEqual(row['status'],'provided_text')
        self.assertEqual(row['coverage'],'partial excerpt')
        self.assertIn('benefits',row['evidence'])
        self.assertIn('not direct crawler fetches',result['warning'])
        self.assertTrue(any('$5,000' in item['mention'] for item in row['amount_mentions']))
        self.assertTrue(all(not item['context'].startswith('L5:') for item in row['amount_mentions']))

class HeadcountTests(unittest.TestCase):
    def test_saved_staff_mentions_keep_scope_date_and_qualifiers(self):
        url = 'https://example.com/news/team'
        excerpt = (
            'As of January 2020, Example reported more than 130 employees. '
            'It reported 109 people across Australian operations. '
            'Example has between 110 and 125 staff. '
            'Example reports 10k+ employees worldwide. '
            'Example reports 10k+ employees worldwide.'
        )
        packet = crawl.process_text_captures({'documents': [
            {'name': 'Example', 'url': url, 'acquisition': 'saved review', 'text': excerpt},
        ]})
        mentions = packet['results'][0]['headcount_mentions']
        self.assertEqual([row['mention'] for row in mentions], [
            'more than 130 employees', '109 people', 'between 110 and 125 staff', '10k+ employees',
        ])
        self.assertTrue(all(row['source'] == url for row in mentions))
        self.assertEqual(mentions[0]['context'], 'As of January 2020, Example reported more than 130 employees.')
        self.assertEqual(mentions[1]['context'], 'It reported 109 people across Australian operations.')
        self.assertTrue(all(row['employer_attribution'] == 'unbound' for row in mentions))

    def test_workforce_mentions_exclude_flow_forecasts_and_eligibility(self):
        controls = (
            'Example will have 150 employees next year.',
            'Example might employ 150 staff.',
            'Example plans to hire 130 staff.',
            'Example laid off 120 employees.',
            'Eligible startups have fewer than 500 employees.',
            'Example has 90 people at its launch.',
            'Example has 90 staff positions.',
            'New funding created 80 jobs.',
            'Example reported 1.5 people.',
            'Example has 130 staff from Acme working on its premises.',
            'Example has 130 staff supplied by a labour agency.',
            'Example plans to employ 109 people across its Australian operations and will expand elsewhere.',
        )
        self.assertEqual(crawl.extract_headcount_mentions(controls, 'https://example.com/'), [])

    def test_growth_quotes_keep_change_wording_and_stay_unbound(self):
        url = 'https://example.com/news/team'
        sentences = [
            '“We’ve grown from seven to 130 staff,” said Example co-founder.',
            '“We have grown from a team of 7 in May 2020 to 130 staff,” said Example co-founder.',
            '“We grew from seven staff to 130,” said Example co-founder.',
            'As of May 2025, Example had between 120 and 130 staff.',
            'As of May 2025, Example employed between 120 and 130 staff.',
        ]
        mentions = crawl.extract_headcount_mentions(sentences, url)
        self.assertEqual([row['mention'] for row in mentions], [
            'We’ve grown from seven to 130 staff',
            'We have grown from a team of 7 in May 2020 to 130 staff',
            'We grew from seven staff to 130',
            'between 120 and 130 staff',
            'between 120 and 130 staff',
        ])
        self.assertEqual([row['context'] for row in mentions], sentences)
        self.assertEqual([row.get('employer_attribution') for row in mentions], [
            'unbound', 'unbound', 'unbound', 'unbound', None,
        ])
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Example', page), mentions[-1:])

    def test_ambiguous_workforce_counts_remain_unbound_in_saved_page(self):
        url = 'https://example.com/'
        sentences = [
            'Ready Company has 130 employees of its customers enrolled in the training programme.',
            'Ready Company has 130 staff who work for Acme on its premises.',
            'Ready Company reported a team of 130 staff at the site.',
            'It currently employs 130 staff.',
        ]
        mentions = crawl.extract_headcount_mentions(sentences, url)
        self.assertEqual([row['context'] for row in mentions], sentences)
        self.assertEqual([row['employer_attribution'] for row in mentions], ['unbound'] * len(sentences))
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Ready Company', page), [])

    def test_negated_conditional_and_question_counts_are_excluded(self):
        sentences = [
            'Ready Company does not employ 100 staff.',
            'Ready Company doesn’t employ 100 staff.',
            'Ready Company no longer employs 100 staff.',
            'If Ready Company employs 100 staff, it qualifies.',
            'Does Ready Company employ 100 staff?',
            '“Does Ready Company employ 100 staff?” asked a reporter.',
            'It is unclear whether we have grown from seven to 100 staff.',
        ]
        self.assertEqual(crawl.extract_headcount_mentions(sentences, 'https://example.com/'), [])

    def test_explicit_ownership_supports_named_workforce_counts(self):
        url = 'https://example.com/'
        sentences = [
            'Ready Company’s global workforce was about 130 staff.',
            'Ready Company reported its headcount of more than 130 employees.',
            'Ready Company employs 130 staff, not including contractors.',
        ]
        mentions = crawl.extract_headcount_mentions(sentences, url)
        self.assertEqual([row['context'] for row in mentions], sentences)
        self.assertEqual([row['mention'] for row in mentions], [
            'about 130 staff', 'more than 130 employees', '130 staff',
        ])
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Ready Company', page), mentions)

    def test_diraq_possessive_team_lower_bound_survives_html_and_profile_staging(self):
        url = 'https://www.diraq.com/about'
        sentence = (
            "Diraq’s 130+ team brings together the world's best quantum talent with operations "
            "in Australia and the United States."
        )
        html = f'<p>{sentence}</p><h2>Employees</h2><h2>130 +</h2><h2>Patents</h2><h2>60 +</h2>'
        page = {**crawl.extract_page(html.encode(), url), 'final_url': url, 'checked_at': '2026-11-19T12:00:00Z'}
        expected = [{'mention': '130+ team', 'context': sentence, 'source': url}]
        self.assertEqual(page['headcount_mentions'], expected)
        candidate = crawl.company_profile_observation({'name': 'Diraq', 'website': url}, page)
        self.assertEqual(candidate['headcount_mentions'], expected)
        self.assertTrue(candidate['review_required'])
        self.assertEqual(crawl.company_headcount_mentions('Diraq Labs', page), [])

    def test_possessive_team_requires_an_attributed_prose_observation(self):
        url = 'https://example.com/about'
        attributed = 'As of May 2025, Ready Company’s 118+ team spans Australia and the United States.'
        other = 'Another Company’s 130+ team works in Sydney.'
        mentions = crawl.extract_headcount_mentions([other, attributed], url)
        self.assertEqual([row['context'] for row in mentions], [other, attributed])
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Ready Company', page), mentions[-1:])

        fragments = b'<h2>Employees</h2><h2>130 +</h2><h2>Patents</h2><h2>60 +</h2>'
        self.assertNotIn('headcount_mentions', crawl.extract_page(fragments, url))
        controls = (
            'Ready Company’s 130+ patents span several fields.',
            'Ready Company’s 130+ team projects span its research programmes.',
            'Ready Company’s 130+ team of customer employees works in Sydney.',
            'Ready Company’s customer’s 130+ team works in Sydney.',
            'Our 130+ team works in Sydney.',
            'Ready Company’s 130+ team will work in Sydney.',
            'If Ready Company’s 130+ team works in Sydney, it may qualify.',
        )
        self.assertEqual(crawl.extract_headcount_mentions(controls, url), [])

    def test_global_team_lower_bound_preserves_issuer_scope_and_review_status(self):
        url = (
            'https://www.diraq.com/newsdesk/diraq-signs-38m-letter-of-intent-with-the-us-department-of-commerce-'
            'under-chips-act-to-scale-domestic-quantum-computing-processors-using-silicon-spin-technology'
        )
        # The reconstruction keeps the source's founding preface, scope and office list structure.
        sentence = (
            'Founded in Sydney, Diraq has more than 100 team members globally, '
            'with operations in Palo Alto, Melbourne, and Chicago.'
        )
        html = (
            '<time>21 May</time><h2>About Diraq</h2>'
            f'<p>{sentence.replace("100", "<strong>100</strong>")}</p>'
        )
        page = {**crawl.extract_page(html.encode(), url), 'final_url': url, 'checked_at': '2026-11-19T12:00:00Z'}
        expected = [{'mention': 'more than 100 team members globally', 'context': sentence, 'source': url}]
        self.assertEqual(page['headcount_mentions'], expected)
        candidate = crawl.company_profile_observation({'name': 'Diraq', 'website': 'https://www.diraq.com/'}, page)
        self.assertTrue(candidate['review_required'])
        self.assertEqual(candidate['headcount_mentions'], expected)
        self.assertEqual(crawl.company_headcount_mentions('Diraq Labs', page), [])

    def test_global_team_bound_requires_direct_subject_scope_and_quantity(self):
        url = 'https://example.com/about'
        quantity = 'more than 100 team members globally'
        another = f'Founded in Sydney, Acme has {quantity}.'
        observed = f'Diraq has {quantity} and plans to expand its office.'
        explicit = 'Diraq has at least 100 team members globally.'
        plus = 'Diraq has 100+ team members globally.'
        mentions = crawl.extract_headcount_mentions([another, observed, explicit, plus], url)
        self.assertEqual([row['context'] for row in mentions], [another, observed, explicit, plus])
        self.assertEqual([row['mention'] for row in mentions], [
            quantity, quantity, 'at least 100 team members globally', '100+ team members globally',
        ])
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Diraq', page), mentions[1:])

        generic, = crawl.extract_headcount_mentions(['Diraq has more than 100 employees globally.'], url)
        self.assertEqual(generic['employer_attribution'], 'unbound')
        self.assertEqual(crawl.company_headcount_mentions('Diraq', {**page, 'headcount_mentions': [generic]}), [])
        controls = (
            'Diraq has more than 100 people globally.',
            'Diraq has more than 100 team members.',
            'Diraq has 100 team members globally.',
            'Diraq has more than 100 team members from its customers globally.',
            f'Diraq has {quantity} who work for its partners.',
            f'Diraq has {quantity} seconded from its partners.',
            f'Diraq has {quantity}, with operations in Sydney and a team of contractors.',
            f'Diraq has {quantity}, with operations in Sydney and Contractors.',
            f'Diraq has {quantity}, with operations in Melbourne and Partner Teams.',
            f'Diraq has {quantity}, including PhD students.',
            f'Diraq has {quantity} and contractors.',
            f"Diraq's careers page says it plans to have {quantity}.",
            f'Diraq has {quantity}?',
            f'Founded in Sydney by Diraq, Acme has {quantity}.',
            f'Founded in Sydney, a partner of Diraq has {quantity}.',
        )
        self.assertEqual(crawl.extract_headcount_mentions(controls, url), [])
        separate = f'Diraq has {quantity}. Separately, it supervises 12 PhD students in Sydney.'
        self.assertEqual(crawl.extract_headcount_mentions([separate], url, 'Diraq'), [
            {'mention': quantity, 'context': f'Diraq has {quantity}.', 'source': url},
        ])

    def test_joint_staff_and_students_remains_unbound_with_full_source_scope(self):
        url = (
            'https://www.nrf.gov.au/news-and-media-releases/'
            'national-reconstruction-fund-corporation-backs-next-generation-quantum-computing-startup-'
            'diraq-20-million-equity-investment'
        )
        published = 'Founded in 2022 and spun out of UNSW, Sydney, Diraq currently employs over 70 staff and PhD students in Sydney.'
        named = 'Diraq employs more than 70 staff and PhD students in Sydney.'
        punctuated = 'Diraq employs over 70 staff, and doctoral students in Sydney.'
        employees = 'As of May 2025, Diraq employed more than 70 employees in Sydney.'
        separate = 'Diraq employs 70 staff and supports four PhD students in Sydney.'
        sentences = [published, named, punctuated, employees, separate]
        mentions = crawl.extract_headcount_mentions(sentences, url)
        self.assertEqual([row['mention'] for row in mentions], [
            'over 70 staff and PhD students', 'more than 70 staff and PhD students',
            'over 70 staff, and doctoral students', 'more than 70 employees', '70 staff',
        ])
        self.assertEqual([row['context'] for row in mentions], sentences)
        self.assertEqual([row.get('employer_attribution') for row in mentions], ['unbound', 'unbound', 'unbound', None, None])
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Diraq', page), mentions[3:])

    def test_immediate_workforce_lists_and_inclusions_keep_shared_count_unbound(self):
        url = 'https://example.com/workforce'
        mixed = (
            'over 70 staff, PhD students and contractors',
            'over 70 staff and postgraduate students',
            'over 70 staff and contractors',
            'over 70 staff, doctoral students, and independent contractors',
            'over 70 staff, including postgraduate students',
            'over 70 staff including contractors',
            'over 70 staff, including 12 PhD students',
        )
        independent = (
            'over 70 staff and separately supervises 12 PhD students',
            'over 70 staff and 12 contractors',
            'over 70 staff and operates a research site',
            'over 70 staff, including engineers',
            'over 70 staff, including full-time employees',
        )
        sentences = [f'Diraq employs {phrase} in Sydney.' for phrase in (*mixed, *independent)]
        mentions = crawl.extract_headcount_mentions(sentences, url)
        self.assertEqual([row['context'] for row in mentions], sentences)
        self.assertEqual([row['mention'] for row in mentions], list(mixed) + ['over 70 staff'] * len(independent))
        self.assertEqual([row.get('employer_attribution') for row in mentions],
                         ['unbound'] * len(mixed) + [None] * len(independent))
        page = {'final_url': url, 'headcount_mentions': mentions}
        self.assertEqual(crawl.company_headcount_mentions('Diraq', page), mentions[len(mixed):])

    def test_named_observed_headcount_preserves_scope_and_later_plan(self):
        url = 'https://example.com/news/team'
        text = (
            'As of 8 July 2026, Example currently employs 109 people across its Australian operations, '
            'with plans to expand later.'
        )
        mentions = crawl.extract_headcount_mentions([text], url, 'Example')
        self.assertEqual(mentions, [{'mention': '109 people', 'context': text, 'source': url}])
        forecast = 'Example is planning to have 109 people in its Australian operations.'
        self.assertEqual(crawl.extract_headcount_mentions([forecast], url), [])

    def test_headcount_mentions_are_bounded_and_preserve_explicit_zero(self):
        rows = [f'Example employs {index} staff.' for index in range(20)]
        got = crawl.extract_headcount_mentions(rows, 'https://example.com/')
        self.assertEqual(len(got), crawl.MAX_HEADCOUNT_MENTIONS)
        self.assertEqual(got[0]['mention'], '0 staff')


class TransportTests(unittest.TestCase):
    def test_robots_paths_are_rejected_before_dns_or_network(self):
        transport=crawl.Transport()
        paths=['/robots.txt','/ROBOTS.TXT?x=1','/%72obots%2Etxt','/%2572obots.txt',
               '/nested%2frobots.txt','/a/../robots.txt','/robots.txt;version=1',
               '/robots.txt/extra','/robots.txt.','/a%5crobots.txt']
        with patch.object(crawl.socket,'getaddrinfo') as dns, patch.object(transport.opener,'open') as request:
            for path in paths:
                with self.subTest(path=path), self.assertRaisesRegex(crawl.CrawlError,'disabled by source policy'):
                    transport.request('https://example.com'+path)
            dns.assert_not_called()
            request.assert_not_called()

    def test_deeply_encoded_paths_fail_closed_before_network(self):
        transport=crawl.Transport()
        for suffix in ['72obots.txt','61bout']:
            url='https://example.com/%'+('25'*10000)+suffix
            with patch.object(crawl.socket,'getaddrinfo') as dns, patch.object(transport.opener,'open') as request:
                with self.assertRaisesRegex(crawl.CrawlError,'encoding exceeds'):
                    transport.request(url)
                dns.assert_not_called()
                request.assert_not_called()

    def test_ordinary_source_urls_keep_their_meaning(self):
        for path in ['/robotics','/robots.txt-guide','/robots.txt.png','/?topic=robots.txt','/about#robots.txt']:
            with self.subTest(path=path):
                result=crawl.normalize_request_url('https://example.com'+path)
                self.assertEqual(result,('https://example.com'+path).split('#')[0])

    def test_redirect_to_robots_is_rejected_before_second_request(self):
        class Response:
            status=302
            headers={'Location':'/%2572obots%252Etxt'}
            def __enter__(self): return self
            def __exit__(self,*args): pass
        transport=crawl.Transport()
        with patch.object(crawl.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]), patch.object(transport.opener,'open',return_value=Response()) as request:
            with self.assertRaisesRegex(crawl.CrawlError,'disabled by source policy'):
                transport.request('https://example.com/start')
            self.assertEqual(request.call_count,1)
            self.assertEqual(request.call_args.args[0].full_url,'https://example.com/start')

    def test_redirects_cannot_escape_host_or_skip_redirect_guard(self):
        class Response:
            status=302
            def __init__(self,location): self.headers={'Location':location}
            def __enter__(self): return self
            def __exit__(self,*args): pass
        t=crawl.Transport(); calls=[]
        def request_to(location):
            t.opener.open=lambda *args,**kwargs: (calls.append(args[0].full_url) or Response(location))
        with patch.object(crawl.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]), patch.object(crawl.time,'sleep'):
            request_to('https://other.example/private')
            with self.assertRaisesRegex(crawl.CrawlError,'leaves the approved'): t.request('https://example.com/start')
            self.assertEqual(len(calls),1)
            calls.clear(); request_to('/blocked')
            def deny(_): raise crawl.CrawlError('redirect denied by guard')
            with self.assertRaisesRegex(crawl.CrawlError,'redirect denied'): t.request('https://example.com/start',redirect_guard=deny)
            self.assertEqual(len(calls),1)

    def test_conditional_request_sends_validators_and_returns_304(self):
        class Response:
            status=304
            headers={'ETag':'"v2"'}
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,*args): raise AssertionError('a 304 has no body to read')
        transport=crawl.Transport(); seen=[]
        def open_capture(req,**kwargs):
            seen.append(req); return Response()
        with patch.object(crawl.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]), patch.object(crawl.time,'sleep'), patch.object(transport.opener,'open',side_effect=open_capture):
            status,headers,body,final=transport.request('https://example.com/start',validators={'etag':'"v1"','last_modified':'Wed, 01 Jan 2026 00:00:00 GMT'})
        self.assertEqual((status,body,final),(304,b'','https://example.com/start'))
        self.assertEqual(seen[0].get_header('If-none-match'),'"v1"')
        self.assertEqual(seen[0].get_header('If-modified-since'),'Wed, 01 Jan 2026 00:00:00 GMT')

    def test_validators_are_not_forwarded_across_a_redirect(self):
        class Response:
            def __init__(self,status,headers,body=b''):
                self.status=status; self.headers=headers; self._body=body
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,*args): return self._body
        responses=[Response(302,{'Location':'/next'}),Response(200,{'Content-Type':'text/html'},b'ok')]
        transport=crawl.Transport(); seen=[]
        def open_capture(req,**kwargs):
            seen.append(req); return responses.pop(0)
        with patch.object(crawl.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]), patch.object(crawl.time,'sleep'), patch.object(transport.opener,'open',side_effect=open_capture):
            status,headers,body,final=transport.request('https://example.com/start',validators={'etag':'"v1"'})
        self.assertEqual(status,200)
        self.assertEqual(seen[0].get_header('If-none-match'),'"v1"')
        self.assertIsNone(seen[1].get_header('If-none-match'))

class PortraitsReuseTests(unittest.TestCase):
    """F4: portraits consumes the company-profiles snapshot of the same
    run instead of re-crawling every company page a second time."""

    def _workspace(self, tmp, snapshot=None):
        root = Path(tmp)
        (root / 'data').mkdir(parents=True)
        (root / 'data' / 'startup-research.json').write_text(json.dumps(
            {'startups': [{'name': 'Example', 'website': 'https://example.com'}]}),
            encoding='utf-8')
        approved = root / 'seeds.csv'
        approved.write_text(
            'partner,official_website,approved,asset_hosts\n'
            'Example,https://example.com,yes,\n', encoding='utf-8')
        out = root / 'crawl-out'
        out.mkdir()
        if snapshot is not None:
            (out / crawl.COMPANY_PROFILES_SNAPSHOT).write_text(
                json.dumps(snapshot), encoding='utf-8')
        args = types.SimpleNamespace(out=out, approved=approved, follow=2,
                                     limit=0, partner=None)
        return root, args

    def _snapshot(self, generated_at=None, names=('Example',)):
        return {
            'version': 1, 'mode': 'company-profiles',
            'generated_at': generated_at or crawl.utc_now(),
            'results': [{'name': name, 'url': 'https://example.com',
                         'pages': [{'url': 'https://example.com',
                                    'status': 'ok'}]} for name in names],
            'candidates': [{'kind': 'company-profile', 'name': 'Example',
                            'company': 'Example'}],
        }

    def test_portraits_reuses_company_profiles_snapshot_without_fetching(self):
        class NoFetchTransport:
            def request(self, *args, **kwargs):
                raise AssertionError('portraits must not fetch pages '
                                     'company-profiles already fetched')
        with tempfile.TemporaryDirectory() as tmp:
            root, args = self._workspace(tmp, snapshot=self._snapshot())
            with patch.object(crawl, 'ROOT', root), \
                    patch.object(crawl, 'crawl_company_profiles',
                                 side_effect=AssertionError(
                                     'reuse must not re-crawl')):
                result = crawl.crawl_portraits(args, NoFetchTransport())
        self.assertEqual(result['mode'], 'portraits')
        self.assertEqual(result['reused_company_profiles']['snapshot'],
                         crawl.COMPANY_PROFILES_SNAPSHOT)
        self.assertEqual([row['name'] for row in result['results']],
                         ['Example'])
        self.assertEqual(result['results'][0]['pages'][0]['status'], 'ok')
        self.assertEqual(result['coverage']['pages_attempted'], 1)

    def test_portraits_without_snapshot_crawls_as_before(self):
        raw = {'results': [{'name': 'Example', 'pages': []}],
               'candidates': [{'kind': 'company-profile', 'name': 'Example'}]}
        with tempfile.TemporaryDirectory() as tmp:
            root, args = self._workspace(tmp)
            with patch.object(crawl, 'ROOT', root), \
                    patch.object(crawl, 'crawl_company_profiles',
                                 return_value=raw) as crawl_profiles:
                result = crawl.crawl_portraits(args, object())
        crawl_profiles.assert_called_once()
        self.assertNotIn('reused_company_profiles', result)

    def test_portraits_ignores_stale_or_mismatched_snapshot(self):
        raw = {'results': [], 'candidates': []}
        stale = self._snapshot(generated_at='2020-01-01T00:00:00+00:00')
        mismatched = self._snapshot(names=('Somebody Else',))
        for snapshot in (stale, mismatched):
            with tempfile.TemporaryDirectory() as tmp:
                root, args = self._workspace(tmp, snapshot=snapshot)
                with patch.object(crawl, 'ROOT', root), \
                        patch.object(crawl, 'crawl_company_profiles',
                                     return_value=raw) as crawl_profiles:
                    result = crawl.crawl_portraits(args, object())
            crawl_profiles.assert_called_once()
            self.assertNotIn('reused_company_profiles', result)


class WorkflowTests(unittest.TestCase):
    def test_company_location_crawl_saves_distinct_review_candidates(self):
        home = 'https://example.com/'
        contact = home + 'en-au/contact-us'
        pages = {
            home: b'''
              <a href="https://elsewhere.example/contact">Contact</a>
              <a href="mailto:team@example.com">Contact us</a>
              <a href="/news/contact">Contact news</a>
              <a href="/en-au/contact-us">Contact us</a>
              <p>Example is headquartered in <strong>St. Louis</strong>, United States.</p>
              <p>Example was headquartered in Melbourne, Australia.</p>
              <p>Example is not headquartered in Paris.</p>
              <p>Another company is headquartered in Berlin.</p>
              <p>Example's regional headquarters: Perth, Australia.</p>
              <p>Example is headquartered in Darwin until its next expansion.</p>
              <p>Example will be headquartered in Brisbane.</p>
              <script type="application/ld+json">
                {"@type":"Organization","name":"Example","url":"https://example.com/",
                "address":"Copenhagen, Denmark"}
              </script>
              <div hidden><p>Example is headquartered in Stockholm.</p></div>
              <blockquote><p>We are headquartered in Madrid.</p></blockquote>
            ''',
            contact: b'''
              <section><h2>Co-headquarters</h2><p>Sydney, Australia and London, United Kingdom</p></section>
              <dl><dt>Principal place of business</dt><dd>Fremantle, Australia</dd></dl>
              <section><h2>Headquarters</h2><button>Office search</button><p>Perth</p></section>
              <section><h2>Headquarters</h2></section><section><p>Adelaide</p></section>
              <address>Principal executive office: 100 First Street<br>St. Louis, United States</address>
              <p>We are based in Auckland, New Zealand.</p>
              <p aria-hidden="true">Headquarters: Toronto, Canada</p>
              <p style="display: none">Headquarters: Ottawa, Canada</p>
            ''',
        }
        calls = []

        class FixtureTransport:
            def __init__(self, _delay):
                pass

            def request(self, url, allowed_host=None, **kwargs):
                calls.append((url, allowed_host))
                return 200, {'Content-Type': 'text/html'}, pages[url], url

        sampler = crawl._sampler()
        tracked_state = sampler.DEFAULT_STATE_PATH
        original_state = tracked_state.read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'data').mkdir()
            state_path = root / 'data/crawl-source-state.json'
            catalogue = root / 'data/catalogue.json'
            catalogue.write_text('{}')
            overlay = root / 'data/startup-research.json'
            researched = json.dumps({'startups': [{'name': 'Example', 'website': home}]})
            overlay.write_text(researched)
            seeds = root / 'approved.csv'
            seeds.write_text(f'partner,official_website,approved\nExample,{home},yes\n')
            with patch.object(crawl, 'ROOT', root), patch.object(crawl, 'CATALOGUE', catalogue), \
                    patch.object(crawl, 'Transport', FixtureTransport):
                self.assertEqual(crawl.main([
                    'company-profiles', '--approved', str(seeds), '--out', str(root / 'packets'),
                    '--follow', '1',
                ]), 0)
            packet = json.loads((root / 'packets/latest-company-profiles.json').read_text())
            self.assertEqual(overlay.read_text(), researched)
            sampled = json.loads(state_path.read_text())['sources']
            self.assertEqual(set(sampled), {home})
            self.assertEqual(sampled[home]['total_runs'], 1)
            self.assertEqual(sampled[home]['last_status'], 200)

        self.assertEqual(tracked_state.read_bytes(), original_state)
        self.assertEqual(calls, [(home, 'example.com'), (contact, 'example.com')])
        profiles = [row for row in packet['candidates'] if row['kind'] == 'company-profile']
        for page, candidate in zip(packet['results'][0]['pages'], profiles, strict=True):
            self.assertEqual(candidate['source_url'], page['final_url'])
            self.assertEqual(candidate['checked_at'], page['checked_at'])
            self.assertEqual(candidate['location_mentions'], page['location_mentions'])
            self.assertTrue(candidate['review_required'])
        self.assertEqual(
            [(row['kind'], row['location'], row['time_scope']) for row in profiles[0]['location_mentions']],
            [('headquarters', 'St. Louis, United States', 'unspecified'),
             ('headquarters', 'Melbourne, Australia', 'historical')],
        )
        self.assertEqual(
            [(row['kind'], row['location'], row['source']) for row in profiles[1]['location_mentions']],
            [('co-headquarters', 'Sydney, Australia and London, United Kingdom', contact),
             ('business-base', 'Fremantle, Australia', contact),
             ('headquarters', '100 First Street St. Louis, United States', contact),
             ('business-base', 'Auckland, New Zealand', contact)],
        )
        self.assertNotIn('country', profiles[1]['location_mentions'][0])

    def test_company_location_mentions_require_attribution_and_are_bounded(self):
        source = 'https://example.com/news/company-update'
        named = b'<p>Example is based in Singapore.</p>'
        anonymous = b'<p>Headquarters: Berlin, Germany.</p><p>We are based in Melbourne.</p>'
        result = crawl.extract_page(anonymous + named, source, company_name='Example')
        self.assertEqual(len(result['location_mentions']), 1)
        self.assertEqual(result['location_mentions'][0]['context'], 'Example is based in Singapore.')
        self.assertNotIn('location_mentions', crawl.extract_page(named, source))
        repeated = [
            f'Example is headquartered in City {index}.' for index in range(crawl.MAX_LOCATION_MENTIONS + 4)
        ]
        mentions = crawl.extract_location_mentions([*repeated[:1], *repeated], source, 'Example')
        self.assertEqual(len(mentions), crawl.MAX_LOCATION_MENTIONS)
        self.assertEqual(mentions[1]['location'], 'City 1')

    def test_company_profile_mode_retains_subject_claims_without_fetching_assets(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,allowed_host=None,**kwargs):
                self.calls.append(url)
                html=b'''<meta name="description" content="Source description"><script type="application/ld+json">{"@type":"Person","name":"Ada","jobTitle":"Researcher","image":"https://cdn.example/ada.jpg","sameAs":["https://www.linkedin.com/in/ada"]}</script><img alt="Ada" src="/ada.jpg"><a href="https://www.linkedin.com/company/example">LinkedIn</a><img class="logo" src="/logo.svg">'''
                return 200,{'Content-Type':'text/html'},html,url
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'approved.csv'
            path.write_text('partner,official_website,approved\nExample,https://example.com/,yes\n')
            args=types.SimpleNamespace(approved=path,partner=None,limit=0,follow=0)
            transport=Fake()
            result=crawl.crawl_company_profiles([{'name':'Example','website':'https://example.com/'}],args,transport)
            self.assertEqual(transport.calls,['https://example.com/'])
            self.assertEqual(result['mode'],'company-profiles')
            self.assertTrue(all(row['company']=='Example' and row['review_required'] and 'partner' not in row for row in result['candidates']))
            profile=next(row for row in result['candidates'] if row['kind']=='company-profile')
            self.assertEqual(profile['description'],'Source description')
            self.assertEqual(profile['structured_subjects'][0]['jobTitle'],'Researcher')
            self.assertEqual(profile['structured_subjects'][0]['name'],'Ada')
            self.assertEqual(profile['logo_candidates'][0]['url'],'https://example.com/logo.svg')
            self.assertEqual(result['coverage']['unreviewed_candidates'],len(result['candidates']))
            self.assertTrue(profile['source_url'] and profile['checked_at'])

    def test_company_logos_stage_from_the_same_homepage_only_when_enabled(self):
        # Minimized Run 54 Alloovium evidence: two official marks, press
        # coverage logos and icons. Use fixture bytes, never fetch the assets.
        home = 'https://alloovium.com/'
        structured = home + 'logo.png'
        header = home + 'home/images/alloovium-orange-black.svg'
        html = b'''<script type="application/ld+json">{"@type":"Organization","name":"Alloovium","url":"https://alloovium.com/","logo":"/logo.png"}</script>
        <header><a href="/"><img class="logo" alt="Alloovium" src="/home/images/alloovium-orange-black.svg"></a></header>
        <link rel="icon" href="/alloovium-icon.png">
        <img alt="The Australian" class="logo" src="/home/images/The%20Australian%20Logo.svg">
        <meta property="og:image" content="/social.png"><a href="/about">About</a>'''
        calls = []
        def request(url, allowed_host, **kwargs):
            calls.append((url, allowed_host))
            if url == home:
                return 200, {'Content-Type': 'text/html'}, html, url
            if url == home + 'about':
                return 200, {'Content-Type': 'text/html'}, b'<meta name="logo" content="/other.png">', url
            if url == structured:
                return 200, {}, b'\x89PNG\r\n\x1a\nfixture', url
            if url == header:
                return 200, {}, b'<svg xmlns="http://www.w3.org/2000/svg"/>', url
            self.fail(f'Unexpected request: {url}')
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = out / 'approved.csv'
            path.write_text(f'partner,official_website,approved\nAlloovium,{home},yes\n')
            args = types.SimpleNamespace(approved=path, partner=None, limit=0, follow=1,
                                         out=out, logo_limit=2, stage_company_logos=True)
            result = crawl.crawl_company_profiles([{'name': 'Alloovium', 'website': home}],
                                                    args, types.SimpleNamespace(request=request))
            self.assertEqual(calls, [(url, 'alloovium.com') for url in (home, home+'about', structured, header)])
            self.assertEqual([p['status'] for p in result['results'][0]['pages']], ['ok', 'ok'])
            rows = {r['kind']: r for r in result['company_logo_candidates']}
            for kind, url in [('structured-logo', structured), ('page-logo-image', header)]:
                row = next(r for r in result['company_logo_candidates'] if r['url'] == url)
                self.assertEqual((row['company'], row['kind'], row['status']), ('Alloovium', kind, 'captured'))
                self.assertTrue(row['review_required'])
                self.assertEqual(Path(row['file']).suffix, '.bin')
                self.assertTrue(Path(row['file']).is_file())
            self.assertEqual(rows['site-icon']['status'], 'not_fetched')
            self.assertEqual(rows['social-image']['status'], 'not_fetched')
            self.assertEqual(result['coverage']['company_logos']['distinct_captured_files'], 2)
            self.assertNotIn('partner', rows['structured-logo'])
            outside = next(row for row in result['company_logo_candidates'] if 'Australian' in row['url'])
            self.assertEqual(outside['reason'], 'Logo outside site branding requires separate review')

    def test_company_logo_capture_does_not_fetch_branded_product_art(self):
        # Run 54: the Wise nav alt explicitly describes payment cards rather
        # than a standalone logo. Preserve the observation without fetching it.
        home = 'https://wise.com/'
        mark = home + 'public-resources/assets/logos/wise-personal/logo.png'
        promo = home + 'public-resources/assets/global-navigation/gn_personal_eda.webp'
        lockup = home + 'brand/lockup.svg'
        html = b'''<html><head>
        <script type="application/ld+json">{"@type":"Organization","name":"Wise","url":"https://wise.com","logo":"/public-resources/assets/logos/wise-personal/logo.png"}</script>
        </head><body><nav>
        <img src="/public-resources/assets/global-navigation/gn_personal_eda.webp" alt="Wise payment cards in bright green featuring the Wise logo, a chip, and a contactless symbol.">
        <a href="/"><img src="/brand/lockup.svg" alt="Wordmark with the Wise logo"></a>
        </nav></body></html>'''
        page = {'status': 'ok', 'final_url': home, **crawl.extract_page(html, home, company_name='Wise')}
        calls = []
        def request(url, host, **kwargs):
            calls.append(url)
            return 200, {}, b'<svg>' + url.encode() + b'</svg>', url
        with tempfile.TemporaryDirectory() as tmp:
            rows = crawl.stage_logo_candidates([{'name': 'Wise', 'pages': [page]}],
                types.SimpleNamespace(out=Path(tmp), logo_limit=2),
                types.SimpleNamespace(request=request), subject='company')
        self.assertEqual(calls, [mark, lockup])
        by_url = {row['url']:row for row in rows}
        self.assertEqual(by_url[promo]['status'], 'not_fetched')
        self.assertEqual(by_url[promo]['reason'], 'Image label describes artwork containing a logo')
        self.assertIn('payment cards', by_url[promo]['evidence']['alt'])
        self.assertTrue(by_url[promo]['review_required'])
        self.assertEqual(by_url[lockup]['status'], 'captured')

    def test_company_logo_label_distinguishes_a_mark_from_a_scene(self):
        # Independent Run 54 examples: a team photo and a sponsored stadium
        # scene should not become logos even after a layout puts them in nav.
        for alt, expected in (
            ('Large group of smiling people wearing black ARKEUS polo shirts posing outside a building, holding a sign with the ARKEUS logo.', True),
            ('A packed stadium crowd at a Rabbitohs game, with the Puralink logo on the big screen', True),
            ('Puralink logo with transparent background', False),
            ('Wise logo showing the new brand colours', False),
            ('', False),
        ):
            with self.subTest(alt=alt):
                self.assertEqual(crawl.logo_depicted_in_artwork({'alt': alt}), expected)

    def test_company_logo_asset_hosts_and_document_scopes_still_gate_capture(self):
        home = 'https://example.com/'
        external = 'https://cdn.example.org/official.svg'
        page = {
            'status': 'ok', 'final_url': home,
            'logo_candidates': [{'url': external, 'kind': 'structured-logo', 'same_host': False,
                                 'source': home, 'review_required': True}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            args = types.SimpleNamespace(out=Path(tmp), logo_limit=2)
            request = unittest.mock.Mock(return_value=(200, {}, b'<svg/>', external))
            transport = types.SimpleNamespace(request=request)
            source = {'name': 'Example', 'pages': [page]}
            def stage(**fields):
                return crawl.stage_logo_candidates([{**source, **fields}], args,
                                                   transport, subject='company')[0]
            self.assertEqual(stage()['reason'], 'External asset host requires separate review')
            self.assertEqual(stage(asset_hosts=['cdn.example.org'], crawl_scope={})['reason'],
                             'Scoped document approval does not authorize asset downloads')
            request.assert_not_called()
            self.assertEqual(stage(asset_hosts=['cdn.example.org'])['status'], 'captured')
            self.assertEqual(request.call_count, 1)
            self.assertEqual(request.call_args.args, (external, 'cdn.example.org'))

    def test_company_about_links_and_accessible_icon_socials_are_discovered(self):
        page=crawl.extract_page(b'<a href="/about">About</a><a href="https://x.com/Example" aria-label="X (Twitter)"><svg></svg></a><a href="https://youtube.com/@Example" title="YouTube"></a>', 'https://example.com/')
        self.assertEqual(crawl.profile_landing_links(page,'https://example.com/',2),[])
        self.assertEqual(crawl.profile_landing_links(page,'https://example.com/',2,include_about=True),[{'kind':'about','url':'https://example.com/about'}])
        page.update(final_url='https://example.com/',checked_at='2026-11-17')
        self.assertEqual([row['name'] for row in crawl.extract_profile_media_leads('Example',page,'homepage')],['X (Twitter)','YouTube'])

    def test_flowgo_automated_hold_stops_before_transport(self):
        from unittest.mock import Mock
        request = Mock()
        args = types.SimpleNamespace(
            approved=crawl.ROOT / 'data/company-profile-seeds.csv',
            mode='company-profiles', partner='FlowGo', limit=1, follow=0,
        )
        with self.assertRaisesRegex(crawl.CrawlError, 'No approved partner websites matched'):
            crawl.crawl_company_profiles(crawl._load_tracked_startups(), args,
                                         types.SimpleNamespace(request=request))
        request.assert_not_called()

    def test_company_profile_rejects_unknown_identity_or_changed_host_before_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'approved.csv'
            args=types.SimpleNamespace(approved=path,partner=None,limit=0,follow=0)
            class NoFetch:
                def request(self,*args,**kwargs): raise AssertionError('Must not fetch')
            for name,url in [('Unknown','https://example.com/'),('Example','https://other.example/')]:
                path.write_text(f'partner,official_website,approved\n{name},{url},yes\n')
                with self.assertRaises(crawl.CrawlError):
                    crawl.crawl_company_profiles([{'name':'Example','website':'https://example.com/'}],args,NoFetch())

    def test_profile_crawl_follows_only_approved_host_and_stages_unverified_links(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,allowed_host=None,**kwargs):
                self.calls.append((url,allowed_host))
                pages={
                    'https://example.com/':b'<a href="/team">Our Team</a><a href="https://evil.test/portfolio">Portfolio</a><a href="/companies">Companies</a>',
                    'https://example.com/team':b'<li><a href="/team/jane-doe">Jane Doe</a> Partner</li><a href="https://evil.test/people/person">Outside Person</a>',
                    'https://example.com/companies':b'<a href="/companies/acme">Acme</a><a href="/companies">Companies</a>'
                }
                return 200,{'Content-Type':'text/html'},pages[url],url
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'approved.csv'
            path.write_text('partner,qid,official_website,approved\nExample,,https://example.com/,yes\n')
            args=types.SimpleNamespace(approved=path,partner=None,limit=0,follow=2)
            transport=Fake()
            got=crawl.crawl_profiles({'partnerLeads':['Example']},args,transport)
            self.assertEqual([url for url,_ in transport.calls],['https://example.com/','https://example.com/team','https://example.com/companies'])
            self.assertTrue(all(host=='example.com' for _,host in transport.calls))
            self.assertTrue(all('/robots.txt' not in url for url,_ in transport.calls))
            leads=got['candidates']
            self.assertEqual([r['name'] for r in leads],['Jane Doe','Acme'])
            self.assertTrue(all(r['review_required'] for r in leads))
            self.assertEqual(leads[0]['source_url'],'https://example.com/team')
            self.assertIn('Partner',leads[0]['context'])
            self.assertEqual(got['mode'],'profiles')
            self.assertEqual(got['coverage']['fetch_status'],'all_succeeded')
            self.assertEqual(got['coverage']['pages_succeeded'],3)
            self.assertEqual(got['coverage']['unreviewed_candidates'],2)
    def test_profile_headshot_binding_preserves_same_page_evidence_before_dedupe(self):
        fixture = Path(__file__).parent / 'fixtures/team-image-dedupe-crawl-46.json'
        home, team = json.loads(fixture.read_text())['observations'].items()
        class Fake:
            def request(self, url, allowed_host=None, **kwargs):
                if url not in (home[0], team[0]):
                    raise AssertionError(f'Unexpected fetch: {url}')
                return 200, {'Content-Type': 'text/html'}, b'', url

        for repeat in (True, False):
            with self.subTest(repeat=repeat), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'approved.csv'
                path.write_text(f'partner,qid,official_website,approved\nArtesian,,{home[0]},yes\n')
                args = types.SimpleNamespace(approved=path, partner=None, limit=0, follow=1)
                def observations(body, url, **kwargs):
                    if url == home[0]:
                        return {**home[1], 'profile_links': [{'url': team[0], 'text': 'Our team'}]}
                    return {**team[1], 'image_candidates': team[1]['image_candidates'] if repeat else []}
                with patch.object(crawl, 'extract_page', side_effect=observations):
                    result = crawl.crawl_profiles({'partnerLeads': ['Artesian']}, args, Fake())
                people = [r for r in result['candidates'] if r['kind'] == 'people']
                images = [r for r in result['candidates'] if r['kind'] == 'image']
                self.assertEqual(len(people), 1)
                self.assertEqual(len(images), 1)
                self.assertEqual(images[0]['source_url'], home[0])
                self.assertEqual(result['coverage']['profile_headshot_bindings'], int(repeat))
                if repeat:
                    self.assertEqual(people[0]['headshot_candidate']['source_url'], team[0])
                    self.assertEqual(people[0]['headshot_candidate']['status'], 'not_fetched')
                else:
                    self.assertNotIn('headshot_candidate', people[0])

    def test_profile_index_selection_rejects_external_and_individual_links(self):
        page={'profile_links':[
            {'url':'https://other.test/team','text':'Team'},
            {'url':'https://example.com/team/jane','text':'Team member'},
            {'url':'https://example.com/team','text':'Meet the team'},
            {'url':'https://example.com/companies','text':'Our companies'}
        ]}
        self.assertEqual(crawl.profile_landing_links(page,'https://example.com/',2),[
            {'kind':'people','url':'https://example.com/team'},
            {'kind':'companies','url':'https://example.com/companies'}])
        self.assertEqual(crawl.profile_landing_links(page,'https://example.com/',0),[])

    def test_saved_profile_index_routes_outrank_theme_and_portal(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures' /
                              'profile-index-selection-crawl-46.json').read_text())
        expected = {
            'Main Sequence': ['/our-people', '/portfolio'],
            'Rampersand': ['/team.html', '/portfolio.html'],
            'Airtree': ['/team', '/companies'],
        }
        for name, page in fixture['observations'].items():
            with self.subTest(source=name):
                base = page['base'].rstrip('/')
                self.assertEqual(crawl.profile_landing_links(page, page['base'], 2), [
                    {'kind': kind, 'url': base + path}
                    for kind, path in zip(('people', 'companies'), expected[name])])
                self.assertEqual(crawl.profile_landing_links(page, page['base'], 1), [
                    {'kind': 'people', 'url': base + expected[name][0]}])

    def test_profile_index_priority_does_not_admit_unapproved_or_detail_paths(self):
        base = 'https://example.com/'
        page = {'profile_links': [
            {'url': 'https://elsewhere.test/team', 'text': 'Team'},
            {'url': 'https://user@example.com/portfolio', 'text': 'Portfolio'},
            {'url': base + 'team/sam', 'text': 'Team member'},
            {'url': base + 'portfolio/sam', 'text': 'Portfolio company'},
            {'url': base + 'about/people-at-work?tab=staff', 'text': 'Our team'},
        ]}
        self.assertEqual(crawl.profile_landing_links(page, base, 2), [
            {'kind': 'people', 'url': base + 'about/people-at-work?tab=staff'}])

    def test_directory_discovery_preserves_provenance_without_following_candidates(self):
        class Fake:
            delay=1
            def __init__(self): self.calls=[]
            def request(self,url,*args,**kwargs):
                self.calls.append(url)
                if url.endswith('/robots.txt'): return 404,{},b'',url
                html=b'''<table><tr><th>Navigation</th></tr></table><table><tr><th>Partner</th><th>Type</th></tr><tr><td><a href="https://new.example/">Example Ventures</a></td><td>Venture Capital, Startup Ecosystem Partner</td></tr><tr><td>8VC</td><td>Venture Capital</td></tr><tr><td>8VC</td><td>Venture Capital</td></tr><tr><td>Example Retail</td><td>Retail</td></tr></table>'''
                return 200,{'Content-Type':'text/html'},html,url
        registry={'sources':[{'id':'one','name':'Official directory','url':'https://example.com/partners','scope':'Not specified','provider':'Example provider','name_column':'Partner','type_column':'Type','accepted_types':['Venture Capital','Accelerator/Incubator','Startup Ecosystem Partner']}]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        transport=Fake(); result=crawl.crawl_partner_directories(registry,{'partnerLeads':['8VC']},args,transport)
        self.assertEqual([item['name'] for item in result['candidates']],['Example Ventures','8VC'])
        candidate=result['candidates'][0]
        self.assertEqual(candidate['source_url'],'https://example.com/partners')
        self.assertEqual(candidate['source_scope'],'Not specified')
        self.assertEqual(candidate['provider'],'Example provider')
        self.assertTrue(candidate['checked_at'])
        self.assertEqual(candidate['website_candidate'],'https://new.example/')
        self.assertFalse(candidate['existing_lead_exact'])
        self.assertTrue(result['candidates'][1]['existing_lead_exact'])
        self.assertTrue(all(item['review_required'] for item in result['candidates']))
        self.assertEqual(transport.calls,['https://example.com/partners'])
    def test_featured_headings_and_paragraph_context_are_bounded_leads(self):
        pages={
            'https://example.com/aws':b'<h2>Featured Activate Providers</h2><h3>Accel</h3><h3>Carta</h3><h2>Frequently asked questions</h2><h3>Not a provider</h3>',
            'https://example.com/vic':b'<p><a href="https://boab.example/">Boab AI</a> and <a href="https://other.example/">Other</a> will each receive up to $400,000 to deliver pre-accelerator programs.</p><p><a href="https://noise.example/">News</a> is unrelated.</p>',
            'https://example.com/claim':b'<title>Investor update</title><h1>Joins the Microsoft for Startups Investor Network</h1>'
        }
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs): return 200,{},pages[url],url
        registry={'sources':[
            {'id':'aws','name':'AWS','url':'https://example.com/aws','provider':'AWS','scope':'World','format':'heading_section','section_title':'Featured Activate Providers','section_level':'h2','entry_level':'h3','reported_type':'Featured provider'},
            {'id':'vic','name':'Victoria','url':'https://example.com/vic','provider':'LaunchVic','scope':'Victoria','format':'context_links','context_phrase':'will each receive up to $400,000 to deliver pre-accelerator programs','reported_type':'Funded recipient'},
            {'id':'ms','name':'Claim','url':'https://example.com/claim','provider':'Microsoft','scope':'Unknown','format':'self_report','claim_phrase':'Microsoft for Startups Investor Network','claim_name':'Henson Venture Partners','reported_type':'Self-reported'}
        ]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        result=crawl.crawl_partner_directories(registry,{'partnerLeads':['Accel']},args,Fake())
        self.assertEqual([row['name'] for row in result['candidates']],['Accel','Carta','Boab AI','Other','Henson Venture Partners'])
        self.assertEqual(result['candidates'][2]['website_candidate'],'https://boab.example/')
        self.assertTrue(result['candidates'][0]['existing_lead_exact'])
        self.assertTrue(all(row['review_required'] for row in result['candidates']))
        self.assertEqual(result['notes'],[])

    def test_directory_missing_table_is_reported(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                return (404,{},b'',url) if url.endswith('/robots.txt') else (200,{'Content-Type':'text/html'},b'<main>Directory loaded by script</main>',url)
        registry={'sources':[{'id':'one','name':'Directory','url':'https://example.com/','scope':'Not specified','provider':'Provider','name_column':'Partner','type_column':'Type','accepted_types':['Venture Capital']}]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        result=crawl.crawl_partner_directories(registry,{'partnerLeads':[]},args,Fake())
        self.assertEqual(result['candidates'],[])
        self.assertIn('No matching partner table',result['notes'][0]['message'])
    def test_directory_leads_can_be_enriched_without_losing_source_or_auto_approval(self):
        lead={'name':'=Example Ventures','reported_type':'Venture Capital','provider':'Provider','source_name':'Directory','source_url':'https://example.com/directory','source_scope':'Not specified','checked_at':'2026-11-12','website_candidate':'','existing_lead_exact':False}
        responses=[{'search':[{'id':'Q42','label':'Example Ventures'}]}, {'entities':{'Q42':{'claims':{}}}}]
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)/'directory.csv'; review=Path(tmp)/'review.csv'
            crawl.write_partner_directory_review_csv(directory,{'candidates':[lead]})
            args=types.SimpleNamespace(partner=None,limit=0,candidates=5,leads=directory)
            with patch.object(crawl,'api_json',side_effect=responses): result=crawl.discover({'partnerLeads':[]},args,object())
            self.assertEqual(result['results'][0]['partner'],'=Example Ventures')
            self.assertEqual(result['results'][0]['directory_source']['url'],'https://example.com/directory')
            crawl.write_review_csv(review,result)
            with review.open(newline='') as handle: row=next(csv.DictReader(handle))
            self.assertEqual(row['partner'],"'=Example Ventures")
            self.assertEqual(row['directory_checked_at'],'2026-11-12')
            self.assertEqual(row['approved'],'')
    def test_logo_capture_stages_only_approved_host_candidates(self):
        class Fake:
            delay=1
            calls=[]
            def request(self,url,*args,**kwargs):
                self.calls.append(url)
                if url.endswith('/robots.txt'): return 200,{},b'User-agent: *\nDisallow: /blocked.png\n',url
                return 200,{'Content-Type':'image/png'},b'\x89PNG\r\n\x1a\nexample',url
        with tempfile.TemporaryDirectory() as tmp:
            snapshot={'results':[{'name':'Example','pages':[{'status':'ok','final_url':'https://example.com/','logo_candidates':[
                {'url':'https://example.com/logo.png','kind':'page-logo-image','source':'https://example.com/','same_host':True,'review_required':True},
                {'url':'https://example.com/blocked.png','kind':'site-icon','source':'https://example.com/','same_host':True,'review_required':True},
                {'url':'https://cdn.example.com/logo.png','kind':'structured-logo','source':'https://example.com/','same_host':False,'review_required':True},
                {'url':'https://example.com/share.png','kind':'social-image','source':'https://example.com/','same_host':True,'review_required':True}]}]}]}
            transport=Fake();result=crawl.stage_partner_logos(snapshot,types.SimpleNamespace(out=Path(tmp),logo_limit=3),transport)
            by_url={r['url']:r['status'] for r in result['candidates']}
            self.assertEqual(by_url,{'https://example.com/logo.png':'captured','https://example.com/blocked.png':'duplicate','https://cdn.example.com/logo.png':'not_fetched','https://example.com/share.png':'not_fetched'})
            captured=next(r for r in result['candidates'] if r['url']=='https://example.com/logo.png')
            self.assertTrue(Path(captured['file']).name.endswith('.bin'))
            coverage=result['coverage']
            self.assertEqual((coverage['page_observations'],coverage['successful_page_observations']), (1,1))
            self.assertEqual(coverage['logo_candidates'],{
                'observed':4,'capture_attempted':2,'captured':1,'duplicate':1,
                'skipped':0,'not_fetched':2,'distinct_captured_files':1,
            })
            self.assertIn('https://example.com/blocked.png',transport.calls)
            self.assertFalse(any('/robots.txt' in url for url in transport.calls))
            self.assertNotIn('https://cdn.example.com/logo.png',transport.calls)
            self.assertNotIn('https://example.com/share.png',transport.calls)
    def test_duplicate_logo_bytes_do_not_use_unique_slots_and_attempts_are_bounded(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,*args,**kwargs):
                self.calls.append(url)
                payload=b'<svg xmlns="http://www.w3.org/2000/svg">'+(b'unique' if url.endswith('/third.svg') else b'duplicate')+b'</svg>'
                return 200,{},payload,url
        with tempfile.TemporaryDirectory() as tmp:
            def candidate(n):
                return {'url':'https://example.com/'+n,'kind':'page-logo-image','source':'https://example.com/','same_host':True}
            page={'status':'ok','final_url':'https://example.com/','logo_candidates':[candidate(n) for n in ('first.svg','second.svg','third.svg')]}
            transport=Fake()
            rows=crawl.stage_partner_logos({'results':[{'name':'Example','pages':[page]}]},types.SimpleNamespace(out=Path(tmp),logo_limit=2),transport)['candidates']
            self.assertEqual([row['status'] for row in rows],['captured','duplicate','captured'])
            self.assertEqual(len(transport.calls),3)
            self.assertEqual(rows[0]['sha256'],rows[1]['sha256'])
            page['logo_candidates']=[candidate(str(n)+'.svg') for n in range(10)]
            transport=Fake()
            rows=crawl.stage_partner_logos({'results':[{'name':'Example','pages':[page]}]},types.SimpleNamespace(out=Path(tmp),logo_limit=2),transport)['candidates']
            self.assertEqual(len(transport.calls),6)
            self.assertEqual(rows[-1]['reason'],'Per-site attempt limit reached')

    def test_logo_coverage_does_not_confuse_page_failure_or_identical_files_with_coverage(self):
        asset=lambda status, **kw: {'status':status, **kw}
        page={'status':'ok'}
        results=[{'pages':[page,{'status':'skipped'}]},{'pages':[page]}]
        candidates=[
            asset('captured',sha256='same'),asset('captured',sha256='same'),
            asset('duplicate',sha256='same'),asset('skipped'),asset('not_fetched'),
        ]
        coverage=crawl.logo_capture_coverage(results,candidates)
        self.assertEqual(coverage['fetch_status'],'partial')
        self.assertEqual(coverage['failed_page_observations'],1)
        self.assertEqual(coverage['page_observations'],3)
        self.assertEqual(coverage['successful_page_observations'],2)
        self.assertIn('may reuse', coverage['note'])
        self.assertNotIn('pages_attempted',coverage)
        self.assertEqual(coverage['logo_candidates'],{
            'observed':5,'capture_attempted':4,'captured':2,'duplicate':1,
            'skipped':1,'not_fetched':1,'distinct_captured_files':1,
        })
        empty=crawl.logo_capture_coverage([],[])
        self.assertEqual(empty['fetch_status'],'not_attempted')
        self.assertTrue(all(value==0 for value in empty['logo_candidates'].values()))


    def test_approved_asset_host_requires_exact_host(self):
        class Fake:
            delay=1
            def __init__(self): self.calls=[]
            def request(self,url,allowed_host=None,**kwargs):
                self.calls.append((url,allowed_host))
                if url.endswith('/robots.txt'): return 200,{},b'User-agent: *\nDisallow: /blocked.png\n',url
                return 200,{'Content-Type':'image/png'},b'\x89PNG\r\n\x1a\nexample',url
        with tempfile.TemporaryDirectory() as tmp:
            def candidate(url):
                return {'url':url,'kind':'page-logo-image','source':'https://example.com/','same_host':False,'review_required':True}
            snapshot={'results':[{'name':'Example','asset_hosts':['cdn.example.com'],'pages':[{'status':'ok','final_url':'https://example.com/','logo_candidates':[
                candidate('https://cdn.example.com/logo.png'),
                candidate('https://cdn.example.com/blocked.png'),
                candidate('https://other.example.com/logo.png')
            ]}]}]}
            transport=Fake()
            result=crawl.stage_partner_logos(snapshot,types.SimpleNamespace(out=Path(tmp),logo_limit=3),transport)
            self.assertEqual([r['status'] for r in result['candidates']],['captured','duplicate','not_fetched'])
            self.assertFalse(any('/robots.txt' in url for url,_ in transport.calls))
            self.assertIn(('https://cdn.example.com/logo.png','cdn.example.com'),transport.calls)
            self.assertIn(('https://cdn.example.com/blocked.png','cdn.example.com'),transport.calls)
            self.assertFalse(any(url.startswith('https://other.example.com') for url,_ in transport.calls))

    def test_icon_file_is_staged_as_opaque_bytes(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                if url.endswith('/robots.txt'): return 404,{},b'',url
                return 200,{'Content-Type':'image/x-icon'},bytes.fromhex('000001000100')+b'placeholder',url
        with tempfile.TemporaryDirectory() as tmp:
            snapshot={'results':[{'name':'Example','pages':[{'status':'ok','final_url':'https://example.com/','logo_candidates':[
                {'url':'https://example.com/favicon.ico','kind':'site-icon','source':'https://example.com/','same_host':True}
            ]}]}]}
            result=crawl.stage_partner_logos(snapshot,types.SimpleNamespace(out=Path(tmp),logo_limit=1),Fake())
            self.assertEqual(result['candidates'][0]['status'],'captured')
            self.assertEqual(result['candidates'][0]['format'],'ico')
            self.assertTrue(result['candidates'][0]['file'].endswith('.bin'))

    def test_capture_limit_prefers_richer_icon_over_favicon(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                if url.endswith('/robots.txt'): return 404,{},b'',url
                return 200,{},b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',url
        with tempfile.TemporaryDirectory() as tmp:
            def item(path):
                return {'url':'https://example.com/'+path,'kind':'site-icon','source':'https://example.com/','same_host':True}
            snapshot={'results':[{'name':'Example','pages':[{'status':'ok','final_url':'https://example.com/','logo_candidates':[item('favicon.ico'),item('brand.svg')]}]}]}
            rows=crawl.stage_partner_logos(snapshot,types.SimpleNamespace(out=Path(tmp),logo_limit=1),Fake())['candidates']
            self.assertEqual([(row['url'].rsplit('/',1)[-1],row['status']) for row in rows],[('brand.svg','captured'),('favicon.ico','not_fetched')])

    def test_capture_limit_prefers_structured_logo_over_favicons(self):
        # Regression: the first candidates under --logo-limit were favicons,
        # so the structured logo stayed not_fetched (Wing VC in Nov 2026).
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                return 200,{},b'\x89PNG\r\n\x1a\nexample',url
        with tempfile.TemporaryDirectory() as tmp:
            def item(path,kind):
                return {'url':'https://example.com/'+path,'kind':kind,'source':'https://example.com/','same_host':True}
            snapshot={'results':[{'name':'Example','pages':[{'status':'ok','final_url':'https://example.com/','logo_candidates':[
                item('favicon.png','site-icon'),item('touch.png','site-icon'),item('brand.png','structured-logo'),item('header.png','page-logo-image')]}]}]}
            rows=crawl.stage_partner_logos(snapshot,types.SimpleNamespace(out=Path(tmp),logo_limit=1),Fake())['candidates']
            self.assertEqual([(row['url'].rsplit('/',1)[-1],row['status']) for row in rows],
                             [('brand.png','captured'),('header.png','not_fetched'),('favicon.png','not_fetched'),('touch.png','not_fetched')])

    def test_headshot_staging_fetches_only_approved_portrait_hosts(self):
        class Fake:
            delay=1
            def request(self,url,allowed_host=None,*args,**kwargs):
                if 'linkedin.com' in url: raise AssertionError('LinkedIn must never be fetched')
                return 200,{},b'\x89PNG\r\n\x1a\nexample',url
        bio={'company':'Example Co','name':'Alex Example','role':'Founder','checked_at':'2026-11-21T00:00:00Z',
             'headshot_candidate':{'candidate_url':'https://example.com/team/alex.png','source_url':'https://example.com/team','status':'not_fetched'}}
        external=dict(bio,headshot_candidate={'candidate_url':'https://cdn.other.com/alex.png','source_url':'https://example.com/team','status':'not_fetched','reason':'External asset host requires separate review'})
        social=dict(bio,headshot_candidate={'candidate_url':'https://www.linkedin.com/in/alex','source_url':'https://example.com/team','status':'not_fetched'})
        scoped=dict(bio,headshot_candidate={'candidate_url':'https://example.com/team/alex.png','source_url':'https://example.com/team','status':'not_fetched'})
        result={'candidates':[bio,external,social,scoped]}
        scopes={'Example Co':{'version':1,'allowed_urls':['https://example.com/team'],'denied_urls':[],'max_follow':1}}
        with tempfile.TemporaryDirectory() as tmp:
            rows=crawl.stage_headshots({'candidates':[bio,external,social]}, {}, types.SimpleNamespace(out=Path(tmp)), Fake())
            self.assertEqual([row['status'] for row in rows],['captured','not_fetched','not_fetched'])
            self.assertEqual(rows[0]['format'],'png')
            self.assertTrue(Path(rows[0]['file']).name.endswith('.bin'))
            self.assertEqual(rows[1]['reason'],'External asset host requires separate review')
            self.assertEqual(rows[2]['reason'],'Social hosts are never fetched as headshots')
            scoped_rows=crawl.stage_headshots(result, scopes, types.SimpleNamespace(out=Path(tmp)), Fake())
            self.assertEqual(scoped_rows[-1]['reason'],'Scoped document approval does not authorize asset downloads')

    def test_portrait_coverage_separates_alt_leads_from_bio_and_staging_rows(self):
        site = 'https://example.com'
        page = {'url': site, 'status': 'ok', 'image_candidates': [{'alt': 'Photo of Ada Example'}]}
        alt = {'kind': 'image', 'name': 'Photo of Ada Example', 'candidate_url': site + '/ada.png'}
        other_image = {'kind': 'image', 'name': 'Office building'}
        social = {'kind': 'social', 'name': 'LinkedIn'}
        bios = []
        for company, path, reason in (
            ('Example', '/ada.png', 'Rights and image review required'),
            ('Scoped', '/scoped.png', 'Rights and image review required'),
            ('Example', '/unavailable.png', 'Rights and image review required'),
            ('Example', '', 'External asset host requires separate review'),
        ):
            bio = {'kind': 'professional-bio', 'name': 'Ada Example', 'company': company,
                   'source_url': site, 'review_required': True}
            if path:
                bio['headshot_candidate'] = {'candidate_url': site + path, 'source_url': site,
                                              'status': 'not_fetched', 'reason': reason}
            else:
                bio['headshot_candidate'] = {'candidate_url': 'https://external.example/ada.png',
                                              'source_url': site, 'status': 'not_fetched', 'reason': reason}
            bios.append(bio)
        bios.append({'kind': 'professional-bio', 'name': 'Bio without an image', 'company': 'Example'})
        press_lead = {'kind': 'press-kit-portrait-lead', 'candidate_url': site+'/press-lead.png',
                      'status': 'not_fetched', 'review_required': True}
        raw = {'results': [{'name': 'Example', 'pages': [page]},
                           {'name': 'Scoped', 'crawl_scope': {'version': 1}, 'pages': []}],
               'candidates': [alt, other_image, social, *bios, press_lead]}
        body = b'\x89PNG\r\n\x1a\nsynthetic'
        transport = object()

        def fetch(client, url):
            self.assertIs(client, transport)
            if url == site + '/ada.png':
                return body, 'png', url
            if url == site + '/unavailable.png':
                raise crawl.CrawlError('Unavailable in mocked transport')
            self.fail(f'Unexpected portrait staging target: {url}')

        with tempfile.TemporaryDirectory() as tmp, patch.object(crawl, 'crawl_company_profiles',
                return_value=raw), patch.object(crawl, 'fetch_image_bytes', side_effect=fetch) as requested:
            result = crawl.crawl_portraits(types.SimpleNamespace(out=Path(tmp)), transport)
            self.assertEqual([item.args[1] for item in requested.call_args_list],
                             [site + '/ada.png', site + '/unavailable.png'])
            self.assertEqual(result['results'][0]['pages'], [page])
            self.assertEqual(result['candidates'][0], {**alt, 'headshot': True, 'person_name': 'Ada Example'})
            self.assertEqual(result['candidates'][1:8], [social, *bios, press_lead])
            staged = result['candidates'][8:]
            self.assertEqual([row['status'] for row in staged],
                             ['captured', 'not_fetched', 'skipped', 'not_fetched'])
            self.assertTrue(all(row['review_required'] for row in staged))
            files = list((Path(tmp) / 'portrait-files').glob('*.bin'))
            self.assertEqual([f.read_bytes() for f in files], [body])

        self.assertEqual(result['coverage']['unreviewed_candidates'], 12)
        self.assertEqual(result['coverage']['portraits'], {
            'alt_label_leads': 1, 'excluded_image_observations': 1,
            'founder_caption_matches': 0, 'founder_caption_without_photo_reference': 0,
            'other_or_unresolved_person_captions': 1,
            'professional_bio_rows': 5, 'bio_headshot_candidates': 4, 'press_kit_portrait_leads': 1,
            'staging_rows': 4, 'staging_attempted': 2, 'captured': 1,
            'not_fetched': 2, 'skipped': 1, 'staged_bytes': len(body),
        })

    def test_portrait_coverage_reports_explicit_zero_staging_for_label_only(self):
        candidates = [{'kind': 'image', 'name': 'Photo of Ada Example'},
                      {'kind': 'company-profile', 'name': 'Example'}]
        with (patch.object(crawl, 'crawl_company_profiles',
                           return_value={'results': [], 'candidates': candidates}),
              patch.object(crawl, 'stage_headshots', return_value=[]) as stage):
            result = crawl.crawl_portraits(object(), object())
        self.assertEqual(stage.call_args.args[0]['candidates'], result['candidates'])
        self.assertEqual(result['coverage']['unreviewed_candidates'], 2)
        self.assertEqual(result['coverage']['portraits'], {
            'alt_label_leads': 1, 'excluded_image_observations': 0,
            'founder_caption_matches': 0, 'founder_caption_without_photo_reference': 0,
            'other_or_unresolved_person_captions': 1,
            'professional_bio_rows': 0, 'bio_headshot_candidates': 0, 'press_kit_portrait_leads': 0,
            'staging_rows': 0, 'staging_attempted': 0, 'captured': 0,
            'not_fetched': 0, 'skipped': 0, 'staged_bytes': 0,
        })

    def test_saved_portrait_captions_separate_founders_from_other_people(self):
        fixture = Path(__file__).parent / 'fixtures' / 'portrait-caption-roster-crawl-59.json'
        raw = json.loads(fixture.read_text())['rows']
        kept, excluded = crawl.filter_portrait_headshots(raw)
        roster = [
            {'name': name, 'photo_url': 'recorded'}
            for name in ('Jeremy O’Brien', 'Terry Rudolph', 'Pete Shadbolt', 'Mark Thompson')
        ]
        issuer = {'name': 'PsiQuantum', 'website': 'https://www.psiquantum.com/', 'founders': roster}
        self.assertEqual(excluded, 0)
        self.assertEqual(crawl.portrait_alt_roster_coverage(kept, [issuer]), {
            'founder_caption_matches': 4, 'founder_caption_without_photo_reference': 0,
            'other_or_unresolved_person_captions': 16,
        })
        self.assertTrue(all('headshot_candidate' not in row for row in kept))

    def test_roster_caption_counts_only_unique_same_issuer_nonconflicting_names(self):
        founder = {'name': 'Ada Example'}
        issuer = {'name': 'Example', 'website': 'https://example.com/', 'founders': [founder]}
        ada = {'company': 'Example', 'kind': 'image', 'name': 'Photo of Dr. Ada Example',
               'source_url': 'https://example.com/team'}
        rows = [ada, {**ada, 'source_url': 'https://elsewhere.example/team'},
                {**ada, 'label_distinct_image_paths': 2}, {**ada, 'company': 'Other'},
                {**ada, 'name': 'Photo of Ada E. Example'}, {**ada, 'kind': 'social'}]
        kept, _ = crawl.filter_portrait_headshots(rows)
        counts = crawl.portrait_alt_roster_coverage(kept, [issuer])
        self.assertEqual(counts, {'founder_caption_matches': 1,
                                  'founder_caption_without_photo_reference': 1,
                                  'other_or_unresolved_person_captions': 4})
        issuer['founders'].append({'name': 'Prof. Ada Example'})
        counts = crawl.portrait_alt_roster_coverage(kept, [issuer])
        self.assertEqual(counts, {'founder_caption_matches': 0,
                                  'founder_caption_without_photo_reference': 0,
                                  'other_or_unresolved_person_captions': 5})

    def test_headshot_person_name_accepts_photo_of_a_person(self):
        self.assertEqual(crawl.headshot_person_name('Photo of Jane Smith'), 'Jane Smith')
        self.assertEqual(crawl.headshot_person_name('Photo of Prof. Jeremy O\'Brien'), 'Prof. Jeremy O\'Brien')
        self.assertEqual(crawl.headshot_person_name('Photo of The Honorable Stephen E. Biegun'),
                         'The Honorable Stephen E. Biegun')
        self.assertEqual(crawl.headshot_person_name('Photo of Ludwig van Beethoven'), 'Ludwig van Beethoven')
        self.assertEqual(crawl.headshot_person_name('  Photo of  Niklas Zennström '), 'Niklas Zennström')

    def test_headshot_person_name_rejects_page_imagery(self):
        # Logo, facility, hero/news captions and empty or missing alt text
        # never name a person, even when they begin with 'Photo of'.
        for label in ('', 'PsiQuantum', 'Logo Placeholder', 'Brisbane site',
                      'PsiQuantum headquarters in Palo Alto, California',
                      'Aerial view of the site under construction',
                      'Photo of the team', 'Photo of Brisbane site',
                      'Photo of Fab 8 in Malta, New York', None, 42):
            self.assertIsNone(crawl.headshot_person_name(label), label)

    def test_portrait_filter_keeps_only_photo_of_images(self):
        def image(name, url):
            return {'kind': 'image', 'name': name, 'candidate_url': url,
                    'source_url': 'https://example.com/about', 'review_required': True}
        rows = [image('Photo of Jane Smith', 'https://example.com/jane.jpg'),
                image('Example Co', 'https://example.com/logo.png'),
                image('Example headquarters in Palo Alto, California', 'https://example.com/hq.jpg'),
                image('Example unveils new platform', 'https://example.com/hero.jpg'),
                image('', 'https://example.com/blank.jpg'),
                {'kind': 'social', 'name': 'LinkedIn',
                 'candidate_url': 'https://www.linkedin.com/company/example',
                 'source_url': 'https://example.com/about', 'review_required': True}]
        kept, excluded = crawl.filter_portrait_headshots(rows)
        self.assertEqual(excluded, 4)
        self.assertEqual([row['kind'] for row in kept], ['image', 'social'])
        self.assertTrue(kept[0]['headshot'])
        self.assertEqual(kept[0]['person_name'], 'Jane Smith')
        self.assertNotIn('headshot', kept[1])

    def test_portrait_filter_psiquantum_shaped_page_yields_headshot_subset(self):
        # Shaped like PsiQuantum's /about page in crawl #46: a block of
        # 'Photo of <name>' team headshots mixed with facility photography.
        source = 'https://example.com/about'
        html = b'''<img alt="Example headquarters in Palo Alto, California" src="/hq.jpg">
        <img alt="Photo of Victor Peng" src="/victor.jpg">
        <img alt="Photo of Fariba Danesh" src="/fariba.jpg">
        <img alt="Aerial view of the site under construction" src="/aerial.jpg">
        <img alt="Photo of Dr. Pete Shadbolt" src="/pete.jpg">
        <img alt="Logo Placeholder" src="/logo.png">'''
        page = {'final_url': source, 'checked_at': '2026-11-23',
                **crawl.extract_page(html, source)}
        rows = crawl.extract_profile_media_leads('Example', page, 'about')
        kept, excluded = crawl.filter_portrait_headshots(rows)
        self.assertEqual(excluded, 3)
        self.assertEqual([row['person_name'] for row in kept],
                         ['Victor Peng', 'Fariba Danesh', 'Dr. Pete Shadbolt'])
        self.assertTrue(all(row['headshot'] for row in kept))

    def test_profile_headshot_binding_matches_photo_of_to_people_row(self):
        source = 'https://example.com/team'
        people = {'partner': 'Example', 'kind': 'people', 'name': 'Jane Smith',
                  'candidate_url': 'https://example.com/team/jane-smith',
                  'source_url': source, 'review_required': True}
        image = {'partner': 'Example', 'kind': 'image', 'name': 'Photo of Jane Smith',
                 'candidate_url': 'https://example.com/jane.jpg',
                 'source_url': source, 'review_required': True}
        bindings = crawl.bind_profile_headshot_candidates([people, image])
        self.assertEqual(bindings, 1)
        candidate = people['headshot_candidate']
        self.assertEqual(candidate['candidate_url'], 'https://example.com/jane.jpg')
        self.assertEqual(candidate['status'], 'not_fetched')
        self.assertTrue(candidate['review_required'])
        self.assertEqual(candidate['reason'], 'Rights and image review required')
        self.assertEqual(image['person_name'], 'Jane Smith')
        self.assertEqual(image['bound_person'], 'Jane Smith')

    def test_profile_headshot_binding_requires_same_page_and_person_alt(self):
        source = 'https://example.com/team'
        people = {'partner': 'Example', 'kind': 'people', 'name': 'Jane Smith',
                  'candidate_url': 'https://example.com/team/jane-smith',
                  'source_url': source, 'review_required': True}
        other_page = {'partner': 'Example', 'kind': 'image',
                      'name': 'Photo of Jane Smith',
                      'candidate_url': 'https://example.com/jane.jpg',
                      'source_url': 'https://example.com/about',
                      'review_required': True}
        not_a_person = {'partner': 'Example', 'kind': 'image',
                        'name': 'Photo of the team',
                        'candidate_url': 'https://example.com/team.jpg',
                        'source_url': source, 'review_required': True}
        bindings = crawl.bind_profile_headshot_candidates(
            [people, other_page, not_a_person])
        self.assertEqual(bindings, 0)
        self.assertNotIn('headshot_candidate', people)

    def test_profile_team_name_headshots_replay_saved_examples(self):
        fixture = Path(__file__).parent / 'fixtures/team-image-name-crawl-46.json'
        rows = json.loads(fixture.read_text())['candidates']
        self.assertEqual(crawl.bind_profile_headshot_candidates(rows), 3)
        for row in (item for item in rows if item['kind'] == 'people'):
            self.assertEqual(row['headshot_candidate']['binding_evidence'],
                             'team-alt-and-profile-slug')
            self.assertEqual(row['headshot_candidate']['status'], 'not_fetched')
            self.assertTrue(row['headshot_candidate']['review_required'])

    def test_profile_team_name_headshot_requires_unambiguous_local_evidence(self):
        source = 'https://example.com/team'
        person = {'partner': 'Example', 'kind': 'people', 'name': 'Jane Smith',
                  'candidate_url': source + '/jane-smith', 'source_url': source}
        image = {'partner': 'Example', 'kind': 'image', 'page_kind': 'people',
                 'name': 'Jane Smith', 'candidate_url': 'https://example.com/jane.jpg',
                 'source_url': source}
        cases = [
            [{**image, 'page_kind': 'homepage'}],
            [{**image, 'source_url': 'https://example.com/about'}],
            [{**image, 'partner': 'Other'}],
            [{**image, 'label_distinct_image_paths': 2}],
            [image, {**image, 'candidate_url': image['candidate_url'] + '?v=2'}],
            [image, {**image, 'name': 'Alice Smith'}],
            [image, {**person, 'candidate_url': source + '/second-jane-smith'}],
        ]
        for images in cases:
            with self.subTest(images=images):
                target = person.copy()
                self.assertEqual(crawl.bind_profile_headshot_candidates(
                    [target, *(row.copy() for row in images)]), 0)
                self.assertNotIn('headshot_candidate', target)
        for url in ('https://other.example/team/jane-smith', source + '/alice-smith'):
            self.assertEqual(crawl.bind_profile_headshot_candidates(
                [{**person, 'candidate_url': url}, image.copy()]), 0)
        explicit = {**image, 'name': 'Photo of Jane Smith',
                    'candidate_url': 'https://example.com/explicit.jpg'}
        self.assertEqual(crawl.bind_profile_headshot_candidates(
            [person, image.copy(), explicit]), 1)
        self.assertEqual(person['headshot_candidate']['binding_evidence'],
                         'explicit-photo-alt')

    def test_profile_headshot_binding_asset_host_eligibility(self):
        source = 'https://example.com/team'
        def rows(host):
            people = {'partner': 'Example', 'kind': 'people', 'name': 'Jane Smith',
                      'candidate_url': 'https://example.com/team/jane-smith',
                      'source_url': source, 'review_required': True}
            image = {'partner': 'Example', 'kind': 'image',
                     'name': 'Photo of Jane Smith',
                     'candidate_url': f'https://{host}/jane.jpg',
                     'source_url': source, 'review_required': True}
            return people, image
        people, image = rows('images.squarespace-cdn.com')
        crawl.bind_profile_headshot_candidates(
            [people, image], {'Example': ['images.squarespace-cdn.com']})
        self.assertEqual(people['headshot_candidate']['reason'],
                         'Rights and image review required')
        people, image = rows('images.squarespace-cdn.com')
        crawl.bind_profile_headshot_candidates([people, image])
        self.assertEqual(people['headshot_candidate']['reason'],
                         'External asset host requires separate review')

    def test_company_profile_seeds_carry_psiquantum_asset_hosts(self):
        research = json.loads(
            (crawl.ROOT / 'data/startup-research.json').read_text())
        seeds = crawl.load_approved_csv(
            crawl.ROOT / 'data/company-profile-seeds.csv',
            {row['name'] for row in research['startups']},
            require_qid=False)
        psi = next(s for s in seeds if s['name'] == 'PsiQuantum')
        self.assertIn('static1.squarespace.com', psi['asset_hosts'])
        self.assertIn('images.squarespace-cdn.com', psi['asset_hosts'])

    def test_approved_asset_host_rejects_urls_and_local_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'review.csv'
            for host in ('https://cdn.example.com/x','cdn.example.com:443','localhost','127.0.0.1'):
                path.write_text('partner,qid,official_website,approved,asset_hosts\nAIR,Q42,https://example.com/,yes,'+host+'\n')
                with self.assertRaises(crawl.CrawlError): crawl.load_approved_csv(path,{'AIR'})

    def test_reviewed_site_seed_may_omit_qid_but_import_must_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'review.csv'
            path.write_text(chr(10).join(['partner,qid,official_website,approved','AIR,,https://example.com/,yes','']))
            self.assertEqual(crawl.load_approved_csv(path,{'AIR'},require_qid=False)[0]['url'],'https://example.com/')
            with self.assertRaises(crawl.CrawlError): crawl.load_approved_csv(path,{'AIR'})
            with self.assertRaises(crawl.CrawlError): crawl.load_approved_csv(path,{'Other'},require_qid=False)

    def test_untrusted_csv_cells_cannot_become_spreadsheet_formulas(self):
        for value in ('=1+1',' +cmd','@sum(A1:A2)','-1+2','\ttext'):
            self.assertTrue(crawl.csv_safe(value).startswith("'"))
        self.assertEqual(crawl.csv_safe('ordinary startup'),'ordinary startup')

    def test_sites_crawls_extra_sources_and_follows_links(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                if url.endswith('/robots.txt'): return 200,{},b'User-agent: *\nDisallow: /blocked\n',url
                return 200,{'Content-Type':'text/html'},b'<title>Program</title><a href="/blocked">Eligibility</a>',url
        catalogue={'opportunities':[{'id':'one','name':'One','url':'https://example.com/start','extra':['https://example.com/terms']}], 'partnerLeads':[]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=1,partners_only=False)
        result=crawl.crawl_sites(catalogue,args,Fake())['results'][0]['pages']
        self.assertEqual([p['status'] for p in result],['ok','ok','ok'])
        self.assertEqual(result[2]['url'],'https://example.com/blocked')
    def test_site_and_logo_extraction_need_a_body_even_with_stored_validators(self):
        # Run 51 captured this Startmate structured-logo URL. The HTML is
        # reconstructed and the conditional 304 simulated, not a live response.
        home='https://www.startmate.com/'
        asset=('https://cdn.prod.website-files.com/67a04d9737a8868afb7c6687/'
               '68bbd2ddd9282a20f3dbe452_Untitled%20(98%20x%2098%20px)%20(256%20x%20256%20px).png')
        control='https://example.com/'
        home_html=('<title>Startmate</title><script type="application/ld+json">'
                   +json.dumps({'@type':'Organization','name':'Startmate','logo':asset})
                   +'</script><a href="/accelerator">Accelerator programme</a>').encode()
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,host,**kwargs):
                self.calls.append((url,host,kwargs.get('validators')))
                if kwargs.get('validators'): return 304,{},b'',url
                if url==home: return 200,{'Content-Type':'text/html','ETag':'"v1"'},home_html,url
                if url==home+'accelerator': return 200,{},b'<title>Accelerator</title>',url
                if url==control: return 200,{},b'<title>Control</title>',url
                raise AssertionError(url)
        catalogue={'opportunities':[{'id':'startmate','name':'Startmate','url':home},
                                     {'id':'control','name':'Control','url':control}], 'partnerLeads':[]}
        state={'version':1,'sources':{home:{'etag':'"v1"','last_modified':'Wed, 01 Jan 2025 00:00:00 GMT',
                                            'consecutive_failures':0}}}
        with tempfile.TemporaryDirectory() as tmp:
            for mode in ('sites','logos'):
                with self.subTest(mode=mode):
                    transport=Fake()
                    args=types.SimpleNamespace(mode=mode,only=[],approved=None,limit=0,
                                               follow=1,partners_only=False,out=Path(tmp),logo_limit=3)
                    result=crawl.crawl_sites(catalogue,args,transport,source_state=state)
                    rows={row['name']:row for row in result['results']}
                    self.assertEqual([(p['url'],p['status']) for p in rows['Startmate']['pages']],
                                     [(home,'ok'),(home+'accelerator','ok')])
                    self.assertEqual(rows['Startmate']['pages'][0]['etag'],'"v1"')
                    self.assertEqual(rows['Control']['pages'][0]['title'],'Control')
                    self.assertCountEqual(transport.calls,[(home,'www.startmate.com',None),
                        (home+'accelerator','www.startmate.com',None),(control,'example.com',None)])
                    if mode=='logos':
                        rows['Startmate']['asset_hosts']=['cdn.prod.website-files.com']
                        with patch.object(crawl,'fetch_image_bytes',return_value=(b'test-png','png',asset)) as fetch:
                            captured=crawl.stage_partner_logos(result,args,transport)['candidates']
                        self.assertEqual([(row['url'],row['kind'],row['status'],row['review_required'])
                                          for row in captured],[(asset,'structured-logo','captured',True)])
                        self.assertEqual(fetch.call_count,1)

    def test_sites_does_not_count_an_unsolicited_304_as_extracted_or_retry_it(self):
        from scripts import crawl_sampling
        url='https://example.com/start'
        catalogue={'opportunities':[{'id':'one','name':'One','url':url}], 'partnerLeads':[]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=1,partners_only=False)
        transport=types.SimpleNamespace(request=unittest.mock.Mock(return_value=(304,{},b'',url)))
        state={'version':1,'sources':{url:{'etag':'"v1"','consecutive_failures':0}}}
        result=crawl.crawl_sites(catalogue,args,transport,source_state=state)
        transport.request.assert_called_once_with(url,'example.com')
        page=result['results'][0]['pages'][0]
        self.assertEqual((page['status'],page['reason']),('skipped','HTTP 304 without a saved page body'))
        self.assertNotIn('logo_candidates',page)
        crawl_sampling.record_run_outcomes(state,result['results'],[])
        self.assertEqual(state['sources'][url]['last_failure_status'],304)
        self.assertEqual(state['sources'][url]['consecutive_failures'],1)

    def test_site_extraction_preserves_host_pause_after_429(self):
        class Response:
            status=429
            headers={}
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def read(self,*args): raise AssertionError('a 429 body must not be read')
        url='https://example.com/start'
        catalogue={'opportunities':[{'id':'one','name':'One','url':url,
                                     'extra':['https://example.com/terms']}], 'partnerLeads':[]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=1,partners_only=False)
        transport=crawl.Transport()
        state={'version':1,'sources':{url:{'etag':'"v1"','consecutive_failures':0}}}
        with patch.object(crawl.socket,'getaddrinfo',return_value=[(0,0,0,'',('93.184.216.34',443))]), patch.object(transport.opener,'open',return_value=Response()) as request:
            pages=crawl.crawl_sites(catalogue,args,transport,source_state=state)['results'][0]['pages']
        self.assertEqual(request.call_count,1)
        self.assertIsNone(request.call_args.args[0].get_header('If-none-match'))
        self.assertIn('rate limited (429)',pages[0]['reason'])
        self.assertIn('host paused after rate limit',pages[1]['reason'])

    def test_program_discovery_keeps_candidates_unapproved(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                if url.endswith('/robots.txt'): return 404,{},b'',url
                return 200,{'Content-Type':'text/html'},b'<li><a href="/founder-program"><h3>Founder Program</h3></a><p>For seed founders.</p></li>',url
        registry={'sources':[{'id':'one','name':'Official directory','url':'https://example.com/programs','scope':'Australia'}]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        result=crawl.crawl_program_directories(registry,args,Fake())
        candidate=result['candidates'][0]
        self.assertEqual(candidate['label'],'Founder Program')
        self.assertEqual(candidate['source_scope'],'Australia')
        self.assertTrue(candidate['review_required'])
    def test_program_discovery_preserves_each_source_and_page_observation(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,allowed_host=None,**kwargs):
                self.calls.append((url,allowed_host))
                html=b'<a href="https://program.example/startup#one">Founder Program</a><a href="https://program.example/startup#two">Founder Program</a>'
                if url.endswith('/national'):
                    html+=b'<a href="/eligibility">Eligibility</a>'
                return 200,{'Content-Type':'text/html'},html,url
        registry={'sources':[
            {'id':'national','name':'Directory','url':'https://example.com/national','scope':'Australia'},
            {'id':'regional','name':'Directory','url':'https://example.com/regional','scope':'Victoria'},
        ]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=1,partners_only=False)
        transport=Fake()
        with patch.object(crawl,'utc_now',return_value='2026-11-17T03:00:00+00:00'):
            result=crawl.crawl_program_directories(registry,args,transport)
        observations=result['candidates']
        self.assertEqual([(c['source_id'],c['source_url'],c['source_scope']) for c in observations],[
            ('national','https://example.com/national','Australia'),
            ('national','https://example.com/eligibility','Australia'),
            ('regional','https://example.com/regional','Victoria'),
        ])
        self.assertTrue(all(c['checked_at']=='2026-11-17T03:00:00+00:00' for c in observations))
        self.assertTrue(all(c['review_required'] and 'eligibility' not in c for c in observations))
        self.assertEqual(transport.calls,[
            ('https://example.com/national','example.com'),
            ('https://example.com/eligibility','example.com'),
            ('https://example.com/regional','example.com'),
        ])
        self.assertEqual([s['observed_candidates'] for s in result['coverage']['sources']],[2,1])
        self.assertEqual(result['coverage']['observed_candidates'],3)
        with tempfile.TemporaryDirectory() as tmp:
            review=Path(tmp)/'programs.csv'
            crawl.write_program_review_csv(review,result)
            with review.open(newline='') as handle: rows=list(csv.DictReader(handle))
        self.assertEqual([(r['source_id'],r['source_url'],r['checked_at']) for r in rows],
                         [(c['source_id'],c['source_url'],c['checked_at']) for c in observations])
        self.assertTrue(all(r['approved']=='' for r in rows))

    def test_program_coverage_distinguishes_failed_from_empty_success_and_partial(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,*args,**kwargs):
                self.calls.append(url)
                if url.endswith('/failed'): raise crawl.CrawlError('DNS lookup failed')
                if url.endswith('/partial'):
                    return 200,{},b'<a href="/failed">Eligibility</a>',url
                return 200,{},b'<main>No relevant links in this response</main>',url
        registry={'sources':[{'id':name,'name':name,'url':'https://example.com/'+name,'scope':'Unknown'}
                             for name in ('empty','failed','partial')]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=1,partners_only=False)
        transport=Fake(); result=crawl.crawl_program_directories(registry,args,transport)
        self.assertEqual(result['candidates'],[])
        report=result['coverage']
        self.assertEqual(report['fetch_status'],'partial')
        self.assertEqual([s['fetch_status'] for s in report['sources']],['all_succeeded','none_succeeded','partial'])
        self.assertEqual(transport.calls,['https://example.com/empty','https://example.com/failed','https://example.com/partial'])
        self.assertEqual(report['pages_attempted'],3)
        self.assertEqual(report['pages_succeeded'],2)
        self.assertEqual(report['pages_skipped_or_failed'],1)
        self.assertEqual(report['page_observations'],4)
        self.assertEqual(report['reused_page_observations'],1)
        self.assertEqual(report['sources'][2]['failed_page_observations'],1)
        self.assertEqual(report['returned_candidates'],0)
        self.assertFalse(report['truncated'])
        self.assertNotIn('no programmes',report['note'].lower())

    def test_program_coverage_reports_cap_and_omitted_source_observations(self):
        sources=[{'id':str(n),'name':'Same display name','url':f'https://example.com/{n}','scope':'Unknown'} for n in range(5)]
        rows=[{**s,'pages':[{'status':'ok','url':s['url'],'final_url':s['url'],'checked_at':'2026-11-17T03:00:00Z',
                            'links':[{'text':f'Founder Program {n}','url':f'https://program.example/{n}'} for n in range(250)]}]} for s in sources]
        with patch.object(crawl,'crawl_sites',return_value={'results':rows}):
            result=crawl.crawl_program_directories({'sources':sources},object(),object())
        report=result['coverage']
        self.assertEqual(len(result['candidates']),1000)
        self.assertEqual(report['observed_candidates'],1250)
        self.assertEqual(report['returned_candidates'],1000)
        self.assertEqual(report['unreviewed_candidates'],1000)
        self.assertEqual(report['omitted_candidates'],250)
        self.assertEqual(report['candidate_limit'],1000)
        self.assertTrue(report['truncated'])
        self.assertEqual([s['observed_candidates'] for s in report['sources']],[250]*5)
        self.assertEqual([s['returned_candidates'] for s in report['sources']],[250]*4+[0])
        self.assertEqual([s['omitted_candidates'] for s in report['sources']],[0]*4+[250])
        with patch.object(crawl,'crawl_sites',return_value={'results':rows[:4]}):
            boundary=crawl.crawl_program_directories({'sources':sources[:4]},object(),object())
        self.assertFalse(boundary['coverage']['truncated'])

    def test_program_shared_page_retains_source_attribution_but_counts_one_fetch(self):
        class Fake:
            def __init__(self): self.calls=[]
            def request(self,url,*args,**kwargs):
                self.calls.append(url)
                return 200,{},b'<a href="/founder-program">Founder Program</a>',url
        registry={'sources':[{'id':name,'name':name,'url':'https://example.com/directory','scope':name}
                             for name in ('national','regional')]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        transport=Fake(); result=crawl.crawl_program_directories(registry,args,transport)
        self.assertEqual(transport.calls,['https://example.com/directory'])
        self.assertEqual([c['source_id'] for c in result['candidates']],['national','regional'])
        self.assertEqual(result['coverage']['pages_attempted'],1)
        self.assertEqual(result['coverage']['pages_succeeded'],1)
        self.assertEqual(result['coverage']['page_observations'],2)
        self.assertEqual(result['coverage']['reused_page_observations'],1)
        self.assertEqual(result['coverage']['sources'][1]['new_fetch_attempts'],0)
        self.assertEqual(result['coverage']['sources'][1]['successful_page_observations'],1)

    def test_named_heading_link_uses_following_programme_description(self):
        class Fake:
            delay=1
            def request(self,url,*args,**kwargs):
                if url.endswith('/robots.txt'): return 404,{},b'',url
                html=b'<h3><a href="https://health.example/">ANDHealth</a></h3><p>ACTIVATE is a six-month accelerator for Victorian health startups.</p>'
                return 200,{'Content-Type':'text/html'},html,url
        registry={'sources':[{'id':'one','name':'Official directory','url':'https://example.com/programs','scope':'Australia'}]}
        args=types.SimpleNamespace(only=[],approved=None,limit=0,follow=0,partners_only=False)
        result=crawl.crawl_program_directories(registry,args,Fake())
        self.assertEqual(result['candidates'][0]['label'],'ANDHealth')
        self.assertIn('accelerator',result['candidates'][0]['context'])
        self.assertEqual(result['candidates'][0]['program_url'],'https://health.example/')
    def test_discovery_keeps_ambiguous_candidates_unverified(self):
        responses=[{'search':[{'id':'Q42','label':'AIR','description':'an airline'}]}, {'entities':{'Q42':{'claims':{'P856':[{'mainsnak':{'datavalue':{'value':'https://example.com'}},'rank':'normal'}]}}}}]
        args=types.SimpleNamespace(partner=None,limit=0,candidates=5)
        with patch.object(crawl,'api_json',side_effect=responses):
            result=crawl.discover({'partnerLeads':['AIR']},args,object())
        self.assertIn('unverified',result['warning'].lower())
        candidate=result['results'][0]['candidates'][0]
        self.assertEqual(candidate['properties']['official_website'],['https://example.com'])
        self.assertNotIn('approved',candidate)
    def test_discovery_splits_oversized_entity_batches(self):
        responses=[{'search':[{'id':'Q1','label':'A'}, {'id':'Q2','label':'B'}]},
                   crawl.CrawlError('response exceeds size limit'),
                   {'entities':{'Q1':{'claims':{}}}}, {'entities':{'Q2':{'claims':{}}}}]
        args=types.SimpleNamespace(partner=None,limit=0,candidates=5)
        with patch.object(crawl,'api_json',side_effect=responses) as api:
            result=crawl.discover({'partnerLeads':['AIR']},args,object())
        self.assertEqual(len(result['results'][0]['candidates']),2)
        self.assertEqual(api.call_count,4)
    def test_review_requires_explicit_selection_and_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'review.csv'
            with path.open('w',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['partner','qid','official_website','description','approved']);w.writeheader()
                w.writerow({'partner':'AIR','qid':'Q42','official_website':'https://example.com','description':'A candidate','approved':''})
            self.assertEqual(crawl.load_approved_csv(path,{'AIR'}),[])
            with path.open('a',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['partner','qid','official_website','description','approved']);w.writerow({'partner':'AIR','qid':'Q42','official_website':'https://example.com','approved':'yes'})
            self.assertEqual(crawl.load_approved_csv(path,{'AIR'})[0]['qid'],'Q42')
            with path.open('a',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['partner','qid','official_website','description','approved']);w.writerow({'partner':'AIR','qid':'Q43','official_website':'https://other.com','approved':'yes'})
            with self.assertRaises(crawl.CrawlError): crawl.load_approved_csv(path,{'AIR'})
    def test_import_preserves_existing_reviewed_records_and_uses_matching_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'data').mkdir()
            (root/'data/catalogue.json').write_text(json.dumps({'partnerLeads':['AIR','Acrew'],'opportunities':[]}))
            (root/'data/partners-reviewed.json').write_text(json.dumps({'Acrew':{'website':'https://acrew.example','description':'existing'}}))
            review=root/'review.csv'
            review.write_text('partner,qid,official_website,description,approved\nAIR,Q42,https://example.com,manual description,yes\n')
            snapshot=root/'sites.json'
            snapshot.write_text(json.dumps({'results':[{'id':'partner:Q42','name':'AIR','url':'https://example.com','pages':[{'status':'ok','url':'https://example.com','final_url':'https://example.com/','checked_at':'2026-11-11','metadata':{'description':'site description'}}]}]}))
            with patch.object(crawl,'ROOT',root), patch.object(crawl,'CATALOGUE',root/'data/catalogue.json'):
                self.assertEqual(crawl.main(['apply-reviewed','--approved',str(review),'--snapshot',str(snapshot),'--out',str(root/'out')]),0)
            saved=json.loads((root/'data/partners-reviewed.json').read_text())
            self.assertEqual(saved['Acrew']['description'],'existing')
            self.assertEqual(saved['AIR']['site_description'],'site description')
            self.assertEqual(saved['AIR']['source'],'https://www.wikidata.org/wiki/Q42')

if __name__=='__main__': unittest.main()
