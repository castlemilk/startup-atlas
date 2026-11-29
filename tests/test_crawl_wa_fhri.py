import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

URL = ('https://fhrifund.health.wa.gov.au/News-and-Events/2022/06/20/'
       'Investment-in-innovation-projects-to-improve-mental-health-in-children-and-young-people')
# Minimized from the 29 November public capture. Keep the real span container,
# td/h3 header cells, exact reviewed row and an adjacent equal-dollar award.
BODY = b'''<div id="divMainContent" role="main">
<div class="news-date"><span id="newsDate">23/06/2022</span></div>
<div class="news-content"><span id="newsContent">
<p>More than $547,000 has been awarded to 11 innovation projects across Australia through Stage 1 of the Innovation Challenge 2021: Child and Youth Mental Health program.</p>
<p>Stage 2 offers up to $1.5 million to competitive applicants.</p>
<table><tbody>
<tr><td><h3>Innovation Lead</h3></td><td><h3>Responsible Entity</h3></td>
<td><h3>Innovation Feasibility Activity Title</h3></td><td><h3>Funding Awarded</h3></td></tr>
<tr><td>Louise Metcalf</td><td>Gheorg Pty Ltd</td>
<td><span>An AI enhanced mental health care app, delivering a collaborative, measurement based, dynamic care system for children</span></td><td>$50,000</td></tr>
<tr><td>Felicity Roux</td><td>Media on Mars</td>
<td>My Vital Cycles App - Linking Menstrual and Mental Health</td><td>$50,000</td></tr>
</tbody></table></span></div></div>'''


def evidence(body=BODY, url=URL):
    return crawl.extract_page(body, url).get('grant_selection_candidates', [])


class WaFhriAwardTests(unittest.TestCase):
    def test_stage_one_award_is_a_review_candidate_not_financing(self):
        award, = evidence()
        self.assertEqual(award, {
            'kind': 'public-grant-selection',
            'programme': 'Innovation Challenge 2021: Child and Youth Mental Health',
            'programme_stage': 1,
            'innovation_lead': 'Louise Metcalf',
            'responsible_entity': 'Gheorg Pty Ltd',
            'activity_title': 'An AI enhanced mental health care app, delivering a collaborative, measurement based, dynamic care system for children',
            'grant_amount': 50000,
            'currency': 'AUD',
            'source_url': URL,
            'review_required': True,
        })

    def test_scope_header_and_recipient_fail_closed(self):
        r0 = BODY.index(b'<tr><td>Louise')
        r1 = BODY.index(b'</tr>', r0) + len(b'</tr>')
        duplicate = BODY[:r1] + BODY[r0:r1] + BODY[r1:]
        for case in (
            BODY.replace(b'id="newsContent"', b'id="differentContent"'),
            BODY.replace(b'role="main"', b'role="complementary"'),
            BODY.replace(b'<p>More than', b'<p aria-hidden="true">More than'),
            BODY.replace(b'Stage 1 of', b'Stage 2 of'),
            BODY.replace(b'Funding Awarded', b'Total Project Cost'),
            BODY.replace(
                b'<td><h3>Responsible Entity</h3></td>',
                b'<td><h3>Funding Awarded</h3></td>', 1
            ).replace(b'<td><h3>Funding Awarded</h3></td></tr>',
                      b'<td><h3>Responsible Entity</h3></td></tr>'),
            BODY.replace(b'Louise Metcalf', b'Unknown lead'),
            BODY.replace(b'Gheorg Pty Ltd', b'Gheorg Holdings Pty Ltd'),
            BODY.replace(b'dynamic care system', b'separate care system'),
            BODY.replace(b'<td>Gheorg Pty Ltd</td>', b'<td><span hidden>Gheorg Pty Ltd</span></td>'),
            BODY.replace(b'<td>$50,000</td>', b'<td><span style="visibility:hidden">$50,000</span></td>', 1),
            BODY.replace(b'<td>$50,000</td>', b'<td colspan="1">$50,000</td>', 1),
            BODY.replace(b'<td>$50,000</td>', b'<td>$52,000</td>', 1),
            BODY.replace(b'<td>$50,000</td>', b'<td><table></table>$50,000</td>', 1),
            BODY.replace(b'<td>Louise Metcalf</td>', b'<td><span>Louise Metcalf</td>'),
            BODY.replace(b'<table><tbody>', b'<table hidden><tbody>'),
            BODY.replace(b'<p>More than', b'<p>No awards were made, despite previous reports that more than'),
            duplicate,
            BODY + BODY,
            b'<html><head><link rel="canonical" href="https://[bad"></head><body>' + BODY + b'</body></html>',
            b'<html><head><link rel="canonical" href="https://example.com/other"></head><body>' + BODY + b'</body></html>',
        ):
            with self.subTest(sample=case[:100]):
                self.assertEqual(evidence(case), [])

    def test_nearby_url_or_other_host_does_not_trigger(self):
        for url in (URL + '?mirror=1', URL.replace('/20/', '/23/'),
                    URL.replace('fhrifund.health.wa.gov.au', 'other.example')):
            self.assertEqual(evidence(url=url), [])


if __name__ == '__main__':
    unittest.main()
