import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crawl

ROOT = 'https://www.startmate.com'
DEMODAY = ROOT + '/demo-day'


def card(name, description):
    """Trimmed copy of the real Webflow demo-day card markup shape."""
    return f'''
    <div role="listitem" class="dd-card w-dyn-item">
      <div class="dd-card-mark"><img src="https://cdn.example/logo.png" alt="{name}" class="dd-card-logo"/></div>
      <h3 class="dd-card-co">{name}</h3>
      <p class="dd-card-what">{description}</p>
      <a rel="noopener" data-ddlink="intro" data-co="{name}" target="_blank"
         href="mailto:emma@startmate.com.au?subject=Requesting%20intro" class="dd-card-link">Request intro →</a>
    </div>'''


def cohort_section(*cards, eyebrow="Winter &#x27;26 cohort"):
    return f'''
    <section id="cohort" class="dd-sec dd-grey"><div class="dd-wrap">
      <p class="dd-eyebrow-blue">{eyebrow}</p>
      <h2 class="dd-h2">16 companies. One night.</h2>
      <p class="dd-body">Meet the 16 founders who pitched on 20 October.</p>
      <div class="w-dyn-list"><div role="list" class="dd-card-grid w-dyn-items">
        {''.join(cards)}
      </div></div>
      <p class="dd-eyebrow-blue">For investors</p>
      <h3 class="dd-h3">Want to back the Winter &#x27;26 cohort?</h3>
    </div></section>'''


ANSIGHT = card('Ansight', 'Putting mobile app maintenance on autopilot.')
ANTARES = card('Antares Aerospace', 'Reusable launch vehicles bringing rideshare economics to dedicated small satellite missions.')


def page(markup, url=DEMODAY):
    return {**crawl.extract_page(markup.encode(), url), 'final_url': url, 'checked_at': '2026-12-01'}


class StartmateDemoDayTests(unittest.TestCase):
    def test_card_fields_and_cohort_extracted_with_page_as_candidate_url(self):
        rows, coverage = crawl.profile_lead_batch(
            'Startmate', page(cohort_section(ANSIGHT, ANTARES)), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Ansight', 'Antares Aerospace'])
        ansight = rows[0]
        self.assertEqual(ansight['candidate_url'], DEMODAY)
        self.assertEqual(ansight['source_url'], DEMODAY)
        self.assertEqual(ansight['description'], 'Putting mobile app maintenance on autopilot.')
        self.assertEqual(ansight['context'], ansight['description'])
        # The eyebrow cohort is staged in the curated relationship style.
        self.assertEqual(ansight['cohort'], 'Winter 2026 accelerator cohort')
        self.assertEqual(ansight['name_evidence'], 'demo-day-card-company-heading')
        self.assertTrue(all(r['review_required'] for r in rows))
        # The mailto intro anchor never becomes a per-company URL.
        self.assertNotIn('mailto:', str(rows))
        self.assertEqual(coverage, {'eligible_within_retained_links': 2, 'returned': 2,
                                    'omitted_by_lead_limit': 0, 'profile_links_at_limit': False,
                                    'unresolved_name_within_retained_links': 0})

    def test_non_cohort_eyebrows_and_other_pages_are_ignored(self):
        rows, _ = crawl.profile_lead_batch(
            'Startmate', page(cohort_section(ANSIGHT, eyebrow='Choose your path')), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Ansight'])
        self.assertNotIn('cohort', rows[0])
        for url in [ROOT + '/demo-day?x=1', ROOT + '/demo-day/extra', ROOT + '/portfolio',
                    'https://other.example/demo-day']:
            with self.subTest(url=url):
                self.assertEqual(
                    crawl.extract_profile_leads('Startmate', page(cohort_section(ANSIGHT), url), 'companies'),
                    [])

    def test_duplicate_cards_dedupe_and_conflicts_are_not_guessed(self):
        rows, coverage = crawl.profile_lead_batch(
            'Startmate', page(cohort_section(ANSIGHT, ANSIGHT, ANTARES)), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Ansight', 'Antares Aerospace'])
        self.assertEqual(coverage['eligible_within_retained_links'], 2)
        conflict = card('Ansight', 'A different one-liner entirely.')
        rows, coverage = crawl.profile_lead_batch(
            'Startmate', page(cohort_section(ANSIGHT, conflict)), 'companies')
        self.assertEqual(rows, [])
        self.assertEqual(coverage['unresolved_name_within_retained_links'], 1)

    def test_missing_name_and_stage_label_cards_are_skipped(self):
        nameless = card('', 'No name on this card.')
        badge = card('Seed, 2026', 'Stage text in the name slot.')
        rows, coverage = crawl.profile_lead_batch(
            'Startmate', page(cohort_section(nameless, badge, ANTARES)), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Antares Aerospace'])
        self.assertEqual(coverage['unresolved_name_within_retained_links'], 2)

    def test_structure_drift_does_not_crash_and_partial_cards_still_yield(self):
        drifted = '''
          <section id="cohort"><p class="dd-eyebrow-blue">Summer ’27 cohort</p>
          <div class="dd-card w-dyn-item"><div class="reshaped"><span>
            <h3 class="dd-card-co">Drift Co</h3>
            <p class="dd-card-what">Survives reshaped wrappers.</p>
          </span></div></div>
          <div class="dd-card w-dyn-item"><p>Unclosed card
          </li></ul garbage
        '''
        rows, _ = crawl.profile_lead_batch('Startmate', page(drifted), 'companies')
        self.assertEqual([r['name'] for r in rows], ['Drift Co'])
        self.assertEqual(rows[0]['cohort'], 'Summer 2027 accelerator cohort')
        self.assertEqual(crawl.extract_profile_leads('Startmate', page('<p>no cards</p>'), 'companies'), [])
        self.assertEqual(crawl.extract_profile_leads('Startmate', page('<<< broken'), 'companies'), [])

    def test_profiles_flow_fetches_portfolio_and_demo_day(self):
        class Transport:
            delay = 1

            def __init__(self):
                self.calls = []

            def request(self, url, host):
                self.calls.append((url, host))
                if url == ROOT + '/':
                    return 200, {'Content-Type': 'text/html'}, \
                        b'<a href="/portfolio">Portfolio</a> <a href="/demo-day">Demo Day</a>', url
                if url == ROOT + '/portfolio':
                    return 200, {'Content-Type': 'text/html'}, b'<p>Portfolio index</p>', url
                if url == DEMODAY:
                    return 200, {'Content-Type': 'text/html'}, cohort_section(ANSIGHT, ANTARES).encode(), url
                raise AssertionError('Must not fetch per-company pages')

        with tempfile.TemporaryDirectory() as directory:
            approved = Path(directory) / 'partners.csv'
            approved.write_text('partner,qid,official_website,approved\nStartmate,,https://www.startmate.com/,yes\n')
            args = types.SimpleNamespace(approved=approved, partner=None, limit=0, follow=2)
            transport = Transport()
            report = crawl.crawl_profiles({'partnerLeads': ['Startmate']}, args, transport)
        self.assertEqual(transport.calls, [(ROOT + '/', 'www.startmate.com'),
                                           (ROOT + '/portfolio', 'www.startmate.com'),
                                           (DEMODAY, 'www.startmate.com')])
        companies = [c for c in report['candidates'] if c.get('kind') == 'companies']
        self.assertEqual([c['name'] for c in companies], ['Ansight', 'Antares Aerospace'])
        self.assertTrue(all(c['candidate_url'] == DEMODAY for c in companies))
        self.assertTrue(all(c['cohort'] == 'Winter 2026 accelerator cohort' for c in companies))


if __name__ == '__main__':
    unittest.main()
