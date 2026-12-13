"""Replay reduced issuer footer observations without fetching social pages."""
import unittest

from scripts.crawl import extract_page


BUG = 'https://www.bugcrowd.com/'
EME = 'https://www.emesent.com/'
BUG_LINKS = ['https://x.com/bugcrowd?lang=en', 'https://www.instagram.com/bugcrowd/',
             'https://www.youtube.com/channel/UCo1NHk_bgbAbDBc4JinrXww']
EME_LINKS = ['https://www.facebook.com/emesent/', 'https://x.com/emesent/',
             'https://www.instagram.com/emesent_official/']


def packet(url, name, links, attrs, *, canonical=None, region='footer', hide=False):
    canon = canonical or url
    fixture = f'<head><link rel="canonical" href="{canon}"></head><{region}>'
    fixture += '<div hidden>' if hide else ''
    fixture += ''.join(f'<a href="{u}" {attrs}><svg></svg></a>' for u in links)
    fixture += '</div>' if hide else ''
    fixture += f'</{region}>'
    parsed = extract_page(fixture.encode(), url, company_name=name)
    return [entry['url'] for entry in parsed['profile_social_links']]


class CompanyFooterSocialIcons(unittest.TestCase):
    def test_saved_bugcrowd_and_emesent_footer_links(self):
        self.assertEqual(packet(BUG, 'Bugcrowd', BUG_LINKS, 'class="social-link"'), BUG_LINKS)
        self.assertEqual(packet(EME, 'Emesent', EME_LINKS, 'target="_blank" rel="noopener"'), EME_LINKS)

    def test_labelled_video_remains_an_observation_without_becoming_an_icon(self):
        video = 'https://www.youtube.com/watch?v=fixture'
        body = (f'<head><link rel="canonical" href="{EME}"></head>'
                f'<main><a href="{video}">Example product video</a></main>'
                f'<footer><a href="{EME_LINKS[0]}" target="_blank" rel="noopener"></a></footer>')
        links = extract_page(body.encode(), EME, company_name='Emesent')['profile_social_links']
        self.assertEqual(links, [
            {'url': video, 'text': 'Example product video'},
            {'url': EME_LINKS[0], 'text': 'Facebook (issuer footer icon)'},
        ])

    def test_ownership_context_and_exact_literal_links_are_required(self):
        for url, name, links, attrs in (
            (BUG, 'Bugcrowd', BUG_LINKS, 'class="social-link"'),
            (EME, 'Emesent', EME_LINKS, 'target="_blank" rel="noopener"'),
        ):
            cases = [
                (url, 'Wrong company', links, attrs, {}),
                (url+'news', name, links, attrs, {}),
                (url, name, links, attrs, {'canonical':'https://other.example/'}),
                (url, name, links, attrs, {'region':'main'}),
                (url, name, links, attrs, {'hide':True}),
                (url, name, links, '', {}),
                (url, name, [links[0]+'#other'], attrs, {}),
                (url, name, ['https://www.youtube.com/watch?v=fixture'], attrs, {}),
            ]
            for p_url,p_name,p_links,p_attrs,opts in cases:
                with self.subTest(origin=url, test=opts, observed=p_links):
                    self.assertEqual(packet(p_url,p_name,p_links,p_attrs,**opts), [])
