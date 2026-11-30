import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

ROOT = 'https://www.airtree.vc'
COMPANIES = ROOT + '/companies'


def result(name, pages, duplicates=0):
    return {'name': name, 'url': f'https://{name.casefold()}.example/',
            'pages': pages, 'duplicates_dropped': duplicates}


def page(status='ok', batch=None):
    row = {'status': status}
    if batch is not None:
        row['profile_lead_coverage'] = batch
        row['profile_kind'] = 'companies'
    return row


def batch(eligible, returned, omitted=0, unresolved=0):
    return {'eligible_within_retained_links': eligible, 'returned': returned,
            'omitted_by_lead_limit': omitted, 'profile_links_at_limit': False,
            'unresolved_name_within_retained_links': unresolved}


class ProfileRunAuditTests(unittest.TestCase):
    def test_classes_are_reported_separately_per_source(self):
        results = [
            result('Airtree', [page(), page(batch=batch(60, 58, omitted=2, unresolved=3)),
                               page(status='skipped')], duplicates=4),
            result('Startmate', [page(batch=batch(10, 10))]),
        ]
        candidates = [{'partner': 'Airtree', 'name': f'C{i}'} for i in range(58)]
        candidates += [{'partner': 'Startmate', 'name': 'S1'},
                       {'partner': 'Other', 'name': 'X'}]
        audit = crawl.profile_run_audit(results, candidates)
        airtree, startmate = audit['sources']
        self.assertEqual(airtree['source_pages'], 3)
        self.assertEqual(airtree['pages_ok'], 2)
        self.assertEqual(airtree['failed'], 1)
        self.assertEqual(airtree['discovered'], 60)
        self.assertEqual(airtree['already_known'], 4)
        self.assertEqual(airtree['ambiguous'], 3)
        self.assertEqual(airtree['accepted'], 58)
        self.assertEqual(airtree['omitted_by_lead_limit'], 2)
        self.assertEqual(startmate['discovered'], 10)
        self.assertEqual(startmate['accepted'], 1)
        totals = audit['totals']
        self.assertEqual(totals['discovered'], 70)
        self.assertEqual(totals['accepted'], 59)
        self.assertEqual(totals['failed'], 1)
        self.assertEqual(totals['ambiguous'], 3)
        self.assertEqual(totals['already_known'], 4)

    def test_unmeasured_source_stays_zero_not_invented(self):
        audit = crawl.profile_run_audit([result('Quiet', [page()])], [])
        source = audit['sources'][0]
        self.assertEqual(source['pages_measured'], 0)
        self.assertEqual(source['discovered'], 0)
        self.assertEqual(source['accepted'], 0)
        self.assertIn('not published facts', audit['note'])

    def test_missing_unresolved_key_counts_as_zero(self):
        legacy = {'eligible_within_retained_links': 5, 'returned': 5,
                  'omitted_by_lead_limit': 0, 'profile_links_at_limit': False}
        audit = crawl.profile_run_audit([result('Legacy', [page(batch=legacy)])], [])
        self.assertEqual(audit['sources'][0]['ambiguous'], 0)
        self.assertEqual(audit['sources'][0]['discovered'], 5)

    def test_profiles_flow_carries_run_audit(self):
        markup = '''
          <div portfolio-item="" role="listitem" class="portfolio-cards-x w-dyn-item">
            <div class="portfolio-gridview">
              <div fs-cmsfilter-field="name" class="text-labels-medium">Everlab</div>
              <div class="text-labels-small is-p ch40">Longer lives.</div>
              <div class="text-labels-small ch40">Series A, 2026</div>
            </div>
          </div>'''

        class Transport:
            delay = 1

            def request(self, url, host):
                if url == ROOT + '/':
                    return 200, {'Content-Type': 'text/html'}, b'<a href="/companies">Companies</a>', url
                if url == COMPANIES:
                    return 200, {'Content-Type': 'text/html'}, markup.encode(), url
                raise AssertionError('unexpected fetch')

        with tempfile.TemporaryDirectory() as directory:
            approved = Path(directory) / 'partners.csv'
            approved.write_text('partner,qid,official_website,approved\nAirtree,,https://www.airtree.vc/,yes\n')
            args = types.SimpleNamespace(approved=approved, partner=None, limit=0, follow=2)
            report = crawl.crawl_profiles({'partnerLeads': ['Airtree']}, args, Transport())
        audit = report['run_audit']
        self.assertEqual(audit['totals']['source_pages'], 2)
        self.assertEqual(audit['totals']['failed'], 0)
        self.assertEqual(audit['totals']['discovered'], 1)
        self.assertEqual(audit['totals']['accepted'], 1)
        self.assertEqual(audit['sources'][0]['source'], 'Airtree')


if __name__ == '__main__':
    unittest.main()
