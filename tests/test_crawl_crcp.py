import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

URL = ('https://business.gov.au/grants-and-programs/cooperative-research-centres-'
       'projects-crcp-grants/crc-projects-selection-round-outcomes')
HTML = (Path(__file__).parent / 'fixtures' / 'crcp-reviewed-selection.html').read_bytes()


def extract(body=HTML, url=URL):
    return crawl.extract_page(body, url).get('grant_selection_candidates', [])


class CrcpGrantSelectionTest(unittest.TestCase):
    def test_sites_packet_preserves_distinct_award_and_project_columns(self):
        calls = []

        class Offline:
            def request(self, url, allowed_host=None, **kwargs):
                calls.append(url)
                return 200, {'Content-Type': 'text/html'}, HTML, url

        args = types.SimpleNamespace(partners_only=False, only=None, approved=None, limit=1,
                                     follow=0, mode='sites')
        packet = crawl.crawl_sites({'opportunities': [{'id': 'test', 'name': 'CRC-P', 'url': URL}]},
                                   args, Offline())
        self.assertEqual(calls, [URL])
        page = packet['results'][0]['pages'][0]
        rows = page.get('grant_selection_candidates', [])
        self.assertEqual({(r['programme_round'], r['lead_partner'], r['grant_amount'], r['total_project_value'])
                          for r in rows}, {(17, 'Eyes Of AI Pty Ltd', 2200000, 6715000),
                                          (19, 'Q-CTRL Pty Ltd', 3000000, 8911341)})
        eyes = next(r for r in rows if r['programme_round'] == 17)
        self.assertEqual(eyes['project_period_as_listed'], '1 Jul 2025 – 30 Apr 2028')
        self.assertEqual(eyes['other_project_partners'], ['Commonwealth Scientific and Industrial Research Organisation',
                                                        'The University of Sydney', '3Shape Australia Pty Ltd'])
        self.assertTrue(all(r['review_required'] and r['currency'] == 'AUD' and r['source_url'] == URL
                            and r['kind'] == 'public-grant-selection'
                            and not set(r) & {'amount', 'stage', 'round', 'closed_on', 'announced_on',
                                              'paid_on', 'investors', 'recipient_amount'} for r in rows))

    def test_drops_wrong_document_and_unbound_round(self):
        self.assertEqual(extract(url=URL.replace('business.gov.au', 'business.gov.au.example')), [])
        self.assertEqual(extract(HTML.replace(b'rel="canonical"', b'rel="alternate"')), [])
        self.assertEqual([r['programme_round'] for r in extract(HTML.replace(b'Round 17', b'Round 16'))], [19])
        self.assertEqual(extract(HTML.replace(b'class="table-caption"', b'class="other"')), [])

    def test_fails_closed_on_row_cell_and_visibility_changes(self):
        old = b'<th>Total Grant Amount</th>'
        self.assertEqual(extract(HTML.replace(old, b'<th>Total Project Value</th>')), [])
        self.assertEqual(extract(HTML.replace(old, b'<th colspan="2">Total Grant Amount</th>')), [])
        for body in [
            HTML.replace(b'Eyes Of AI Pty Ltd<br>', b'Example lead Pty Ltd<br> Eyes Of AI Pty Ltd<br>'),
            HTML.replace(b'<td>Eyes Of AI Pty Ltd', b'<td><span hidden>Eyes Of AI Pty Ltd</span>'),
            HTML.replace(b'$2,200,000', b'$7,200,000'),
            HTML.replace(b'<td>$2,200,000</td>', b'<td hidden>$2,200,000</td>'),
            HTML.replace(b'$2,200,000', b'USD 2,200,000'),
            HTML.replace(b'Eyes Of AI Pty Ltd<br>', b'Eyes Of AI Pty Ltd\n'),
            HTML.replace(b'Perio-Detect:', b'Another project:'),
            HTML.replace(b'<td>$2,200,000</td>', b'<td> <span aria-hidden="true">$2,200,000</span></td>'),
        ]:
            with self.subTest(body=body[:60]):
                self.assertEqual([r['programme_round'] for r in extract(body)], [19])

    def test_duplicate_reviewed_row_is_ambiguous(self):
        start=HTML.rfind(b'<tr>', 0, HTML.index(b'Perio-Detect:'))
        end=HTML.index(b'</tr>',start)+len(b'</tr>')
        duplicated=HTML[:end]+HTML[start:end]+HTML[end:]
        self.assertEqual([r['programme_round'] for r in extract(duplicated)], [19])
