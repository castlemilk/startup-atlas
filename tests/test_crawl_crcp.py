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
                                          (19, 'Q-CTRL Pty Ltd', 3000000, 8911341),
                                          (19, 'Facere Australia Pty Ltd', 2995205, 6931771),
                                          (19, 'Originsnext Pty Ltd', 2576882, 7211707)})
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
        self.assertEqual([r['programme_round'] for r in extract(HTML.replace(b'Round 17', b'Round 16'))], [19, 19, 19])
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
                self.assertEqual([r['programme_round'] for r in extract(body)], [19, 19, 19])

    def test_duplicate_reviewed_row_is_ambiguous(self):
        start=HTML.rfind(b'<tr>', 0, HTML.index(b'Perio-Detect:'))
        end=HTML.index(b'</tr>',start)+len(b'</tr>')
        duplicated=HTML[:end]+HTML[start:end]+HTML[end:]
        self.assertEqual([r['programme_round'] for r in extract(duplicated)], [19, 19, 19])

    def test_second_reviewed_round_19_project_requires_its_own_exact_row(self):
        title = b'Agentic AI for Hospital Workflow Automation: Admission to Discharge'
        start = HTML.rfind(b'<tr>', 0, HTML.index(title))
        end = HTML.index(b'</tr>', start) + len(b'</tr>')
        row = HTML[start:end]
        result = extract()
        fac, = [r for r in result if r['lead_partner'] == 'Facere Australia Pty Ltd']
        self.assertEqual(fac['project_period_as_listed'], '01 Oct 2026 - 30 Sep 2029')
        self.assertEqual(fac['other_project_partners'], ['Advara Heartcare Pty Ltd', 'Deakin University',
                                                          'RMIT', 'Wyvern Health Limited'])
        controls = [r for r in result if r != fac]
        self.assertEqual([r['lead_partner'] for r in controls], ['Eyes Of AI Pty Ltd', 'Q-CTRL Pty Ltd', 'Originsnext Pty Ltd'])
        for name, changed in (
            ('different title', row.replace(title, b'A different hospital project')),
            ('wrong first partner', row.replace(b'Facere Australia Pty Ltd<br>', b'Another Pty Ltd<br>Facere Australia Pty Ltd<br>')),
            ('duplicate', row + row),
            ('swapped monetary values', row.replace(b'$2,995,205', b'AMOUNT')
                                           .replace(b'$6,931,771', b'$2,995,205')
                                           .replace(b'AMOUNT', b'$6,931,771')),
            ('hidden grant', row.replace(b'<td>$2,995,205', b'<td hidden>$2,995,205')),
        ):
            with self.subTest(name=name):
                self.assertNotEqual(changed, row)
                self.assertEqual(extract(HTML[:start] + changed + HTML[end:]), controls)


    def test_agriguard_requires_exact_project_and_visible_lead(self):
        title = b'AgriGuard: Agentic AI for Commodities Export Compliance'
        lead = b'Originsnext Pty Ltd'
        start = HTML.rfind(b'<tr>', 0, HTML.index(title))
        end = HTML.index(b'</tr>', start) + len(b'</tr>')
        row = HTML[start:end]
        result = extract()
        grant, = [r for r in result if r['lead_partner'] == lead.decode()]
        self.assertEqual(grant['other_project_partners'], ['CSIRO', 'FTI Consulting (Australia) Pty Ltd'])
        self.assertEqual(grant['project_period_as_listed'], '01 Oct 2026 - 30 Sep 2029')
        controls = [r for r in result if r != grant]
        self.assertEqual([r['lead_partner'] for r in controls],
                         ['Eyes Of AI Pty Ltd', 'Q-CTRL Pty Ltd', 'Facere Australia Pty Ltd'])
        for label, changed in (
            ('unbound title', row.replace(title, b'AgriGuard: Different project')),
            ('wrong lead order', row.replace(lead, b'CSIRO<br>' + lead)),
            ('duplicate title', row + row),
            ('hidden amount', row.replace(b'<td>$2,576,882', b'<td hidden>$2,576,882')),
            ('inverted values', row.replace(b'$2,576,882', b'AMOUNT')
                                   .replace(b'$7,211,707', b'$2,576,882')
                                   .replace(b'AMOUNT', b'$7,211,707')),
        ):
            with self.subTest(label=label):
                self.assertNotEqual(changed, row)
                self.assertEqual(extract(HTML[:start] + changed + HTML[end:]), controls)


class CrcpHalocellSelectionTest(unittest.TestCase):
    html = (Path(__file__).parent / 'fixtures' / 'crcp-halocell-selection.html').read_bytes()

    def test_keeps_two_projects_and_their_source_legal_names_separate(self):
        legacy, current = extract(self.html)
        self.assertEqual(
            [(r['programme_round'], r['lead_partner'], r['grant_amount'], r['total_project_value'],
              r['other_project_partners'], r['project_period_as_listed']) for r in (legacy, current)],
            [(14, 'Greatcell Energy Limited', 2028773, 5264049,
              ['Queensland University of Technology', 'First Graphene Limited'], '1 Jul 2023 - 30 Jun 2026'),
             (19, 'Halocell Energy Limited', 2928698, 7636589,
              ['Greatcell Solar Materials Pty Ltd', 'Queensland University of Technology',
               'The University of Queensland'], '01 Sep 2026 - 31 Aug 2029')],
        )
        self.assertTrue(all(r['review_required'] and 'recipient_amount' not in r for r in (legacy, current)))
        self.assertEqual(extract(self.html.replace(b'Halocell Energy Limited', b'Halocell Energy Ltd')),
                         [legacy, dict(current, lead_partner='Halocell Energy Ltd')])
        self.assertEqual(extract(self.html.replace(b'Greatcell Energy Limited Queensland',
                                                  b'Greatcell Energy Limited<br>Queensland')), [legacy, current])

    def test_wrong_lead_and_alias_duplicate_do_not_hide_other_project(self):
        legacy, current = extract(self.html)
        title = b'Sovereign manufacturing of lead-free perovskite solar modules'
        start = self.html.rfind(b'<tr>', 0, self.html.index(title))
        end = self.html.index(b'</tr>', start) + len(b'</tr>')
        row = self.html[start:end]
        for changed in (
            row.replace(b'Halocell Energy Limited<br>', b'Greatcell Solar Materials Pty Ltd<br>Halocell Energy Limited<br>'),
            row.replace(b'Halocell Energy Limited', b'Dyesol Limited'),
            row.replace(b'Halocell Energy Limited<br>', b'Halocell Energy Limited<br>Halocell Energy Ltd<br>'),
            row + row.replace(b'Halocell Energy Limited', b'Halocell Energy Ltd'),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual(row, changed)
                self.assertEqual(extract(self.html[:start] + changed + self.html[end:]), [legacy])
        for wrong in (b'Greatcell Solar Materials Pty Ltd', b'Greatcell Solar Limited', b'Dyesol Limited'):
            self.assertEqual(extract(self.html.replace(b'Greatcell Energy Limited', wrong)), [current])
        self.assertEqual(extract(self.html.replace(b'Queensland University of Technology<br>',
                                                  b'An unrelated company<br>', 1)), [current])
