import sys
import tempfile
import types
import unittest
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

PRESS = 'https://merchmix.co/press'
OLD = ('https://merchmix.co/retail-tech-innovation-of-the-week-merchmix-enters-pilot-'
       'with-fashion-and-pharmacy-retailers')
COMPANY = {'name': 'Merchmix', 'website': 'https://merchmix.co/'}
HTML = (Path(__file__).parent / 'fixtures' / 'merchmix-press-links.html').read_bytes()


def replay(body=HTML, seed=PRESS, final=PRESS, company=COMPANY):
    calls = []

    class Offline:
        def request(self, url, allowed_host=None, **kwargs):
            calls.append(url)
            return 200, {'Content-Type': 'text/html'}, body, final

    with tempfile.TemporaryDirectory() as tmp:
        approved = Path(tmp) / 'approved.csv'
        approved.write_text(f"partner,official_website,approved\n{company['name']},{seed},yes\n")
        result = crawl.crawl_company_profiles([company], types.SimpleNamespace(
            approved=approved, partner=None, limit=0, follow=2), Offline())
    return calls, result, [row for row in result['candidates'] if row['kind'] == 'newsroom-link']


class MerchmixPressTest(unittest.TestCase):
    def test_redirect_recovers_review_links_without_follow_or_publication_date(self):
        for seed in (PRESS, OLD):
            with self.subTest(seed=seed):
                calls, result, rows = replay(seed=seed)
                self.assertEqual(calls, [seed])
                self.assertEqual(len(rows), 4)
                self.assertEqual({urlsplit(r['candidate_url']).hostname for r in rows},
                                 {'www.einpresswire.com', 'retailtechinnovationhub.com'})
                self.assertTrue(all(row['source_url'] == PRESS and row['requested_url'] == seed
                                    and row['review_required'] and row['status'] == 'not_fetched'
                                    and 'published_on' not in row and 'date_evidence' not in row for row in rows))
                self.assertTrue(any('881151018' in row['candidate_url'] for row in rows))
                self.assertFalse(any(r['kind'] == 'newsroom-article' for r in result['candidates']))

    def test_rejects_wrong_company_document_or_unbound_markup(self):
        for body, final, company in [
            (HTML, PRESS, {**COMPANY, 'name': 'Another company'}),
            (HTML, 'https://merchmix.co/blog', COMPANY),
            (HTML.replace(b'coverage', b'footer'), PRESS, COMPANY),
            (HTML.replace(b'<main>', b'<nav>').replace(b'</main>', b'</nav>'), PRESS, COMPANY),
            (HTML.replace(b'<li>', b'<li aria-hidden="true">'), PRESS, COMPANY),
            (HTML.replace(b'<section id="coverage">', b'<section id="coverage" hidden>'), PRESS, COMPANY),
            (HTML.replace(b'rel="canonical"', b'rel="alternate"'), PRESS, COMPANY),
            (HTML.replace(b'<ul>', b'<ul><template>').replace(b'</ul>', b'</template></ul>'), PRESS, COMPANY),
        ]:
            with self.subTest(final=final, company=company['name'], body=body[:50]):
                self.assertEqual(replay(body, final=final, company=company)[2], [])

    def test_rejects_mismatched_labels_and_nonarticle_links(self):
        body = HTML.replace(b'EIN Presswire (original release)', b'AP News')
        body = body.replace(b'retailtechinnovationhub.com/home', b'retailtechinnovationhub.com.evil.example/home')
        self.assertEqual(replay(body)[2], [])
        body = HTML.replace(b'<a href=', b'<a aria-label="EIN Presswire (original release)" href=')
        body = body.replace(b'EIN Presswire (original release)</a>', b'</a>')
        body = body.replace(b'fashion-and-pharmacy"', b'fashion-and-pharmacy?token=not-an-article"')
        self.assertEqual(replay(body)[2], [])
