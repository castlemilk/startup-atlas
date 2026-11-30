import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

ROOT = 'https://www.airtree.vc'
COMPANIES = ROOT + '/companies'
PAGE2 = COMPANIES + '?5b82a742_page=2'


def card(name, description, partnered, founded, category):
    """Trimmed copy of the real Webflow CMS card markup shape."""
    return f'''
    <div open-popup-item="" hov-img="" portfolio-item="" role="listitem"
         class="portfolio-cards-cd3-ct4-cl3-cp4 card-hover--arrow w-dyn-item">
      <div class="portfolio-gridview"><div class="card is-reg">
        <div class="img-abs-wrap is-square"><img src="https://cdn.example/logo.png" alt="" class="img-abs"/></div>
      </div><div class="w-layout-vflex cards-infos-wrap-mt1-gv1-5">
        <div class="w-layout-vflex card-infos-top-gv0-5">
          <div company-name="" class="w-layout-hflex horizontal-wrap-gh0-5">
            <div company-tags="" class="w-dyn-list"><div role="list" class="tags-color-dot-wrap w-dyn-items">
              <div role="listitem" class="colour-dot-item w-dyn-item">
                <div class="category-text"><div class="text-labels-medium">{category}</div></div>
                <div class="dot is-port-tag"><div fs-cmsfilter-field="sector" class="hide">{category}</div></div>
              </div></div></div>
            <div fs-cmsfilter-field="name" class="text-labels-medium">{name}</div>
            <div fs-cmsfilter-field="funding" class="text-labels-medium hide">Early-stage</div>
          </div>
          <div class="text-labels-small is-p ch40">{description}</div>
          <div class="text-labels-small ch40">{partnered}</div>
        </div></div></div>
      <div class="portfolio-listview"><div class="list-pv1"><div class="section-grid">
        <div class="cd6 ct3-cl3-cp2 list-title"><div class="company-name-list"></div></div>
        <div class="cd2 ct3-cl2-cp1"><div class="text-labels-medium">{founded}</div></div>
        <div class="cd2 ct2-cp1-is-alignright"><div class="text-labels-medium">{partnered}</div></div>
        <div hide-t="" class="cd2"><div class="portfolio-category-listview"></div></div>
      </div></div></div>
      <a href="/companies/slug-not-a-candidate" class="cms-link w-inline-block"></a>
    </div>'''


EVERLAB = card('Everlab', 'Helping people live longer, healthier lives.',
               'Series A, 2026', '2023', 'Consumer &amp; Commerce')
LEGORA = card('Legora', 'The AI workspace for exceptional lawyers.',
              'Seed, 2025', '2023', 'AI &amp; ML')


def page(markup, url=COMPANIES):
    return {**crawl.extract_page(markup.encode(), url), 'final_url': url, 'checked_at': '2026-12-01'}


class AirtreePortfolioTests(unittest.TestCase):
    def test_card_fields_extracted_with_page_as_candidate_url(self):
        rows, coverage = crawl.profile_lead_batch('Airtree', page(EVERLAB + LEGORA), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Everlab', 'Legora'])
        everlab = rows[0]
        self.assertEqual(everlab['candidate_url'], COMPANIES)
        self.assertEqual(everlab['source_url'], COMPANIES)
        self.assertEqual(everlab['description'], 'Helping people live longer, healthier lives.')
        self.assertEqual(everlab['context'], everlab['description'])
        # The partnered stage+year stays one un-split string, never a round.
        self.assertEqual(everlab['partnered'], 'Series A, 2026')
        self.assertEqual(everlab['portfolio_card_text'], 'Series A, 2026')
        self.assertNotIn('round', everlab)
        self.assertEqual(everlab['founded'], '2023')
        self.assertEqual(everlab['category'], 'Consumer & Commerce')
        self.assertEqual(everlab['name_evidence'], 'portfolio-card-company-name')
        self.assertTrue(all(r['review_required'] for r in rows))
        # The empty cms-link overlay never becomes a per-company URL.
        self.assertNotIn('slug-not-a-candidate', str(rows))
        self.assertEqual(coverage, {'eligible_within_retained_links': 2, 'returned': 2,
                                    'omitted_by_lead_limit': 0, 'profile_links_at_limit': False,
                                    'unresolved_name_within_retained_links': 0})

    def test_pagination_variant_is_recognised_but_other_queries_are_not(self):
        rows, _ = crawl.profile_lead_batch('Airtree', page(EVERLAB, PAGE2), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Everlab'])
        self.assertEqual(rows[0]['candidate_url'], PAGE2)
        for url in [COMPANIES + '?sort=other', COMPANIES + '?5b82a742_page=2&sort=x',
                    ROOT + '/companies/everlab', 'https://other.example/companies']:
            with self.subTest(url=url):
                self.assertEqual(crawl.extract_profile_leads('Airtree', page(EVERLAB, url), 'companies'), [])

    def test_duplicate_cards_dedupe_and_conflicts_are_not_guessed(self):
        rows, coverage = crawl.profile_lead_batch(
            'Airtree', page(EVERLAB + EVERLAB + LEGORA), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Everlab', 'Legora'])
        self.assertEqual(coverage['eligible_within_retained_links'], 2)
        conflict = card('Everlab', 'A different description entirely.',
                        'Series A, 2026', '2023', 'Consumer &amp; Commerce')
        rows, coverage = crawl.profile_lead_batch('Airtree', page(EVERLAB + conflict), 'companies')
        self.assertEqual(rows, [])
        self.assertEqual(coverage['unresolved_name_within_retained_links'], 1)

    def test_missing_name_and_investment_label_cards_are_skipped(self):
        nameless = card('', 'No name on this card.', 'Seed, 2024', '2024', 'Software')
        badge = card('Series A, 2026', 'Stage text in the name slot.', 'Seed, 2024', '2024', 'Software')
        rows, coverage = crawl.profile_lead_batch('Airtree', page(nameless + badge + LEGORA), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Legora'])
        self.assertEqual(coverage['unresolved_name_within_retained_links'], 2)

    def test_structure_drift_does_not_crash_and_partial_cards_still_yield(self):
        drifted = '''
          <div portfolio-item="" role="listitem" class="portfolio-cards-x w-dyn-item">
            <div class="portfolio-gridview"><div class="unexpected"><span>
              <div fs-cmsfilter-field="name" class="text-labels-medium">Drift Co</div>
              <div class="text-labels-small is-p ch40">Survives reshaped wrappers.</div>
            </span></div></div>
          </div>
          <div portfolio-item="" class="portfolio-cards-y w-dyn-item"><p>Unclosed card
          <div class="totally-new-layout"><h2>Not a card at all</h2><p>Loose text</p></div>
          </li></ul garbage
        '''
        rows, _ = crawl.profile_lead_batch('Airtree', page(drifted), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Drift Co'])
        self.assertEqual(rows[0]['description'], 'Survives reshaped wrappers.')
        self.assertNotIn('partnered', rows[0])
        self.assertEqual(crawl.extract_profile_leads('Airtree', page('<p>no cards</p>'), 'companies'), [])
        self.assertEqual(crawl.extract_profile_leads('Airtree', page('<<< broken'), 'companies'), [])

    def test_profiles_flow_fetches_only_homepage_and_companies_page(self):
        class Transport:
            delay = 1

            def __init__(self):
                self.calls = []

            def request(self, url, host):
                self.calls.append((url, host))
                if url == ROOT + '/':
                    return 200, {'Content-Type': 'text/html'}, b'<a href="/companies">Companies</a>', url
                if url == COMPANIES:
                    return 200, {'Content-Type': 'text/html'}, (EVERLAB + LEGORA).encode(), url
                raise AssertionError('Must not fetch per-company pages')

        with tempfile.TemporaryDirectory() as directory:
            approved = Path(directory) / 'partners.csv'
            approved.write_text('partner,qid,official_website,approved\nAirtree,,https://www.airtree.vc/,yes\n')
            args = types.SimpleNamespace(approved=approved, partner=None, limit=0, follow=2)
            transport = Transport()
            report = crawl.crawl_profiles({'partnerLeads': ['Airtree']}, args, transport)
        self.assertEqual(transport.calls, [(ROOT + '/', 'www.airtree.vc'), (COMPANIES, 'www.airtree.vc')])
        self.assertEqual([c['name'] for c in report['candidates']], ['Everlab', 'Legora'])
        self.assertTrue(all(c['candidate_url'] == COMPANIES for c in report['candidates']))
        self.assertEqual(report['coverage']['profile_leads_by_kind']['companies']['returned'], 2)


if __name__ == '__main__':
    unittest.main()
