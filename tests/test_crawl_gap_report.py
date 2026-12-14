import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gap_report = load('atlas_crawl_gap_report', 'scripts/crawl_gap_report.py')

GENERATED = '2026-11-25T01:05:00Z'


def gappy_graph():
    """One planted gap per scope, plus covered controls."""
    return {
        'entities': [
            {'id': 'startup:funded', 'kind': 'startup',
             'logo': 'https://example.com/funded.png'},
            {'id': 'startup:cohort', 'kind': 'startup',
             'logo': 'https://example.com/cohort.png'},
            {'id': 'startup:plain', 'kind': 'startup'},
            {'id': 'person:complete', 'kind': 'person',
             'logo': 'https://example.com/complete.png',
             'socials': [{'label': 'LinkedIn',
                          'url': 'https://linkedin.com/in/complete'}]},
            {'id': 'person:bare', 'kind': 'person'},
        ],
        'edges': [
            {'from': 'startup:cohort', 'to': 'programme:accel',
             'kind': 'participated_in'},
            {'from': 'startup:funded', 'to': 'programme:accel',
             'kind': 'participated_in', 'round_id': 'round:funded-1'},
        ],
        'funding_rounds': [
            {'id': 'round:funded-1', 'startup_id': 'startup:funded',
             'lead_investor': 'Lead Capital'},
            {'id': 'round:leaderless', 'startup_id': 'startup:funded'},
        ],
    }


def complete_graph():
    return {
        'entities': [
            {'id': 'startup:funded', 'kind': 'startup',
             'logo': 'https://example.com/funded.png'},
            {'id': 'person:complete', 'kind': 'person',
             'logo': 'https://example.com/complete.png',
             'socials': [{'label': 'LinkedIn',
                          'url': 'https://linkedin.com/in/complete'}]},
        ],
        'edges': [
            {'from': 'startup:funded', 'to': 'programme:accel',
             'kind': 'participated_in'},
        ],
        'funding_rounds': [
            {'id': 'round:funded-1', 'startup_id': 'startup:funded',
             'lead_investor': 'Lead Capital'},
        ],
    }


def scope(report, scope_id):
    return next(s for s in report['scopes'] if s['scope_id'] == scope_id)


class CompanyProfileIntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.seeds = Path(tmp.name) / 'seeds.csv'
        names = ('Ready', 'Pending', 'Unreviewed', 'Unknown', 'Complete', 'LogoOnly')
        self.graph = {
            'entities': [
                {'id': f'startup:{name.lower()}', 'kind': 'startup', 'name': name}
                for name in names
            ] + [{'id': 'person:founder', 'kind': 'person'}],
            'edges': [
                {'from': 'person:founder', 'to': 'startup:complete',
                 'kind': 'founded', 'source': 'https://complete.example/team'},
                {'from': 'person:founder', 'to': 'startup:logoonly',
                 'kind': 'founded', 'source': 'https://logo.example/team'},
                {'from': 'person:founder', 'to': 'startup:ready', 'kind': 'founded'},
                {'from': 'person:missing', 'to': 'startup:pending',
                 'kind': 'founded', 'source': 'https://pending.example/team'},
            ],
        }
        self.graph['entities'][2]['website'] = 'https://unreviewed.example'
        self.graph['entities'][4]['logo'] = 'assets/logos/complete.png'
        self.research = {'startups': [
            {'name': name, 'website': f'https://{name.lower()}.example/team'}
            for name in ('Ready', 'Pending', 'Complete', 'LogoOnly')
        ]}
        self.write_seeds('Ready,https://ready.example/about,yes\n'
                         'Pending,https://pending.example,no\n'
                         'LogoOnly,https://logoonly.example,yes\n')

    def write_seeds(self, rows):
        self.seeds.write_text('partner,official_website,approved\n' + rows)

    def report(self):
        return gap_report.build_report(self.graph, generated_at=GENERATED,
                                       research=self.research, company_profile_seeds=self.seeds)

    def test_routes_exact_approval_and_keeps_legacy_totals(self):
        report = self.report()
        intake = report['company_profile_intake']
        self.assertEqual(intake['matching_approved_seeds'], 2)
        self.assertEqual(intake['eligible_startups'], 6)
        self.assertEqual(intake['counts'], {
            'missing_logo_reference': {'in_approved_seed': 2, 'needs_seed_review': 1,
                                       'needs_reviewed_website': 2},
            'missing_sourced_founder': {'in_approved_seed': 1, 'needs_seed_review': 1,
                                        'needs_reviewed_website': 2},
        })
        self.assertEqual([row['startup_id'] for row in intake['queue']],
                         ['startup:unreviewed', 'startup:pending', 'startup:ready',
                          'startup:unknown', 'startup:logoonly'])
        legacy = gap_report.build_report(self.graph, generated_at=GENERATED,
                                         research=self.research)
        self.assertEqual(report['totals'], legacy['totals'])
        self.assertEqual(report['scopes'], legacy['scopes'])
        self.assertIn('Logo references are counted separately from rendering',
                      gap_report.render_summary(report))

    def test_wrong_host_blocks_batch_not_just_first_company(self):
        self.write_seeds('Ready,https://wrong.ready.example,yes\n'
                         'LogoOnly,https://logoonly.example,yes\n')
        intake = self.report()['company_profile_intake']
        lanes = {row['startup_id']: row['intake'] for row in intake['queue']}
        self.assertEqual(intake['seed_host_mismatches'], ['Ready'])
        self.assertEqual(intake['matching_approved_seeds'], 1)
        self.assertEqual(lanes['startup:ready'], 'seed_host_mismatch')
        self.assertEqual(lanes['startup:logoonly'], 'seed_batch_blocked')
        self.assertNotIn('in_approved_seed', lanes.values())

    def test_invalid_seed_and_missing_overlay_do_not_claim_readiness(self):
        self.write_seeds('Not in overlay,https://ready.example,yes\n')
        self.assertEqual(self.report()['company_profile_intake'], {
            'status': 'unverified', 'reason': 'company_profile_seeds_unreadable_or_invalid',
        })
        self.assertEqual(gap_report.company_profile_intake(self.graph, None, self.seeds),
                         {'status': 'unverified', 'reason': 'reviewed_startups_unavailable'})


class GapReportTests(unittest.TestCase):

    def test_archive_links_are_a_separate_review_only_handoff(self):
        base = gap_report.build_report(gappy_graph(), generated_at=GENERATED)
        baraja = {
            'source_id': 'baraja-news',
            'acquisition': 'issuer-embedded-archive-link',
            'discovered_from': 'https://www.baraja.com/en/blog',
            'url': 'https://www.baraja.com/en/blog/baraja-raises-40m-to-enable-autonomous-vehicles-sooner',
            'review_required': True,
            'already_recorded': False,
            'title': 'A quoted title is untrusted Markdown',
        }
        abridge = {
            'source_id': 'abridge-news',
            'acquisition': 'issuer-sitemap-funding-slug',
            'discovered_from': 'https://www.abridge.com/sitemap.xml',
            'url': 'https://www.abridge.com/blog/series-d',
            'review_required': True,
            'already_recorded': False,
        }
        snapshot = {'version': 1, 'mode': 'news', 'archive_review_leads': [
            baraja, abridge, {**abridge, 'url': abridge['url'] + '/'},
            {**abridge, 'url': 'https://www.abridge.com/blog/series-e', 'already_recorded': True},
            {**baraja, 'url': 'https://flowgoai.com/blog/series-d'},
            {**baraja, 'review_required': False},
            {**baraja, 'url': 'https://www.baraja.com/en/blog/series-d?token=private'},
        ]}
        report = gap_report.build_report(gappy_graph(), generated_at=GENERATED,
                                         archive_news=snapshot)
        self.assertEqual(report['scopes'], base['scopes'])
        self.assertEqual(report['totals'], base['totals'])
        self.assertNotIn('archive_link_review', base)
        archive = report['archive_link_review']
        self.assertEqual(archive['status'], 'measured')
        self.assertEqual(archive['counts'], {'observed': 7, 'awaiting_review': 2,
                                           'already_recorded': 1, 'reviewed_alternate': 0,
                                           'duplicate': 1, 'rejected': 3})
        self.assertEqual({row['url'] for row in archive['leads']}, {baraja['url'], abridge['url']})
        self.assertTrue(all(row['review_required'] for row in archive['leads']))
        summary = gap_report.render_summary(report)
        self.assertIn('Archive funding links for review', summary)
        self.assertIn(abridge['url'], summary)
        self.assertNotIn('flowgoai', summary)
        self.assertNotIn('token=private', summary)
        self.assertNotIn(baraja['title'], summary)

    def test_reviewed_archive_alias_requires_the_exact_current_round(self):
        url = 'https://www.abridge.com/blog/series-d'
        row = {
            'source_id': 'abridge-news',
            'acquisition': 'issuer-sitemap-funding-slug',
            'discovered_from': 'https://www.abridge.com/sitemap.xml',
            'url': url,
            'review_required': True,
            'already_recorded': False,
        }
        snapshot = {'version': 1, 'mode': 'news', 'archive_review_leads': [
            row, {**row, 'url': 'https://www.abridge.com/blog/series-d-extension'},
        ]}
        exact = {'id': 'abridge-2025-series-d', 'startup_id': 'startup:abridge',
                 'source': 'https://www.abridge.com/press-release/series-d',
                 'amount': 250000000, 'currency': 'USD', 'announced_on': '2025-02-17'}
        def review(*rounds):
            return gap_report.build_report({'funding_rounds': list(rounds)},
                                           generated_at=GENERATED, archive_news=snapshot)
        result = review(exact)
        section = result['archive_link_review']
        self.assertEqual(section['counts']['reviewed_alternate'], 1)
        self.assertEqual(section['counts']['already_recorded'], 0)
        self.assertEqual(section['reviewed_alternates'][0]['round_id'], exact['id'])
        self.assertEqual([lead['url'] for lead in section['leads']],
                         ['https://www.abridge.com/blog/series-d-extension'])
        self.assertIn('abridge-2025-series-d', gap_report.render_summary(result))
        for rounds in ((), (exact, exact), ({**exact, 'amount': 3},),
                       ({**exact, 'source': url},), ({**exact, 'startup_id': 'startup:other'},),
                       ({**exact, 'announced_on': '2025-02-18'},)):
            with self.subTest(rounds=rounds):
                section = review(*rounds)['archive_link_review']
                self.assertEqual(section['counts']['reviewed_alternate'], 0)
                self.assertEqual(section['counts']['awaiting_review'], 2)

    def test_missing_archive_snapshot_is_not_measured_zero(self):
        report = gap_report.build_report({}, generated_at=GENERATED, archive_news={})
        self.assertEqual(report['archive_link_review'], {'status': 'unavailable'})
        report = gap_report.build_report({}, generated_at=GENERATED, archive_news={
            'version': 1, 'mode': 'news', 'archive_review_leads': []})
        self.assertEqual(report['archive_link_review']['counts']['observed'], 0)
        self.assertIn('None awaiting review', gap_report.render_summary(report))

    def test_planted_gaps_are_flagged_per_scope(self):
        report = gap_report.build_report(gappy_graph(), generated_at=GENERATED)
        self.assertEqual(scope(report, 'cohort-rounds')['uncovered_ids'],
                         ['startup:cohort'])
        self.assertEqual(scope(report, 'startup-funding')['uncovered_ids'],
                         ['startup:cohort', 'startup:plain'])
        self.assertEqual(scope(report, 'startup-logos')['uncovered_ids'],
                         ['startup:plain'])
        self.assertEqual(scope(report, 'person-headshots')['uncovered_ids'],
                         ['person:bare'])
        self.assertEqual(scope(report, 'person-socials')['uncovered_ids'],
                         ['person:bare'])
        self.assertEqual(scope(report, 'round-lead-investors')['uncovered_ids'],
                         ['round:leaderless'])
        for entry in report['scopes']:
            self.assertEqual(entry['completion'], 'partial')
        self.assertEqual(report['totals']['uncovered'], 7)

    def test_complete_graph_reports_no_gaps(self):
        report = gap_report.build_report(complete_graph(),
                                         generated_at=GENERATED)
        self.assertTrue(report['scopes'])
        for entry in report['scopes']:
            self.assertEqual(entry['uncovered_ids'], [])
            self.assertEqual(entry['completion'], 'complete')
        self.assertEqual(report['totals']['uncovered'], 0)

    def test_empty_graph_produces_an_empty_report(self):
        report = gap_report.build_report({}, generated_at=GENERATED)
        self.assertEqual(report['scopes'], [])
        self.assertEqual(report['totals'],
                         {'eligible': 0, 'covered': 0, 'uncovered': 0})

    def test_summary_names_counts_and_gap_ids(self):
        report = gap_report.build_report(gappy_graph(), generated_at=GENERATED)
        summary = gap_report.render_summary(report)
        self.assertIn('**7 gaps**', summary)
        self.assertIn('startup:cohort', summary)
        self.assertIn('person:bare', summary)
        clean = gap_report.render_summary(
            gap_report.build_report(complete_graph(), generated_at=GENERATED))
        self.assertIn('**0 gaps**', clean)
        self.assertIn('No gaps.', clean)

    def test_main_writes_json_and_summary_files(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            graph_path = directory / 'graph.json'
            graph_path.write_text(json.dumps(gappy_graph()), encoding='utf-8')
            out_path = directory / 'crawl-gap-report.json'
            summary_path = directory / 'crawl-gap-report.md'
            result = gap_report.main([
                '--graph', str(graph_path), '--out', str(out_path),
                '--summary-md', str(summary_path),
                '--catalogue-revision', 'a' * 40,
                '--generated-at', GENERATED,
                # No reviewed-data files in the fixture tree: the
                # founder/partner field scopes are skipped.
                '--research', str(directory / 'no-research.json'),
                '--partners', str(directory / 'no-partners.json')])
            self.assertEqual(result, 0)
            written = json.loads(out_path.read_text(encoding='utf-8'))
            self.assertEqual(written['generated_at'], GENERATED)
            self.assertEqual(written['catalogue_revision'], 'a' * 40)
            self.assertEqual(written['totals']['uncovered'], 15)
            round_scope = scope(written, 'round-plottable-funding')
            self.assertEqual(round_scope['uncovered_ids'],
                             ['round:funded-1', 'round:leaderless'])
            self.assertEqual(round_scope['uncovered_rounds']['round:funded-1'],
                             {'startup_id': 'startup:funded',
                              'fields': ['announced_on', 'amount', 'currency', 'source']})
            finance = {s['scope_id']: s['uncovered_ids'] for s in written['scopes']}
            self.assertEqual(len(finance['startup-hq-filter']), 3)
            self.assertEqual(len(finance['startup-plottable-funding']), 3)
            self.assertIn('**15 gaps**',
                          summary_path.read_text(encoding='utf-8'))

    def test_round_gap_survives_company_coverage_and_enters_existing_queue(self):
        import crawl_work_queue
        graph = json.loads((ROOT / 'data/graph.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'round-gaps.json'
            self.assertEqual(gap_report.main(['--out', str(output), '--generated-at', GENERATED]), 0)
            report = json.loads(output.read_text(encoding='utf-8'))
        self.assertNotIn('startup:amber-electric',
                         scope(report, 'startup-plottable-funding')['uncovered_ids'])
        rounds = scope(report, 'round-plottable-funding')
        self.assertIn('amber-electric-2019-seed', rounds['uncovered_ids'])
        self.assertEqual(rounds['uncovered_rounds']['amber-electric-2019-seed'],
                         {'startup_id': 'startup:amber-electric', 'fields': ['announced_on']})
        self.assertNotIn('amber-electric-2021-series-b', rounds['uncovered_ids'])
        self.assertEqual(rounds['eligible_total'], len(graph['funding_rounds']))
        units = crawl_work_queue.build_units('round-audit-review', gap_report=report,
                                             shard_size=20)
        round_ids = [entity for unit in units if unit['scope_id'] == 'round-plottable-funding'
                     for entity in unit['entity_ids']]
        self.assertEqual(sorted(round_ids), rounds['uncovered_ids'])

    def test_main_rejects_an_unreadable_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / 'nope.json'
            self.assertEqual(gap_report.main(['--graph', str(missing)]), 2)


def research_fixture():
    return {'startups': [
        {'name': 'Covered Co', 'founders': [
            {'name': 'Full Founder',
             'photo_url': 'https://example.com/full.png',
             'linkedin': 'https://www.linkedin.com/in/fullfounder'}]},
        {'name': 'Gap Co', 'founders': [
            {'name': 'Photo Only',
             'photo_url': 'https://example.com/photo.png'},
            {'name': 'Linkedin Via Socials',
             'socials': [{'label': 'LinkedIn',
                          'url': 'https://au.linkedin.com/in/linkedvia'}]},
            {'name': 'Bare Founder'}]},
    ]}


def partners_fixture():
    return {
        'Covered Capital': {
            'website': 'https://covered.example.com/',
            'logo': 'https://covered.example.com/logo.png',
            'linkedin': 'https://www.linkedin.com/company/covered'},
        'Gap Capital': {'website': 'https://gap.example.com/'},
    }


class FieldScopeTests(unittest.TestCase):
    """Per-entity founder/partner field scopes (coverage programme).

    Aggregate graph scopes cannot say which founder is missing which
    field; these scopes name every uncovered row so the gap report is
    the worklist for the headshot/socials producers.
    """

    def test_founder_scopes_name_each_missing_field(self):
        report = gap_report.build_report(
            complete_graph(), generated_at=GENERATED,
            research=research_fixture())
        photos = scope(report, 'founder-photos')
        self.assertEqual(photos['eligible_total'], 4)
        self.assertEqual(photos['uncovered_ids'], [
            'founder:gap-co:bare-founder',
            'founder:gap-co:linkedin-via-socials'])
        linkedin = scope(report, 'founder-linkedin')
        self.assertEqual(linkedin['uncovered_ids'], [
            'founder:gap-co:bare-founder',
            'founder:gap-co:photo-only'])

    def test_partner_scopes_name_missing_logo_and_linkedin(self):
        report = gap_report.build_report(
            complete_graph(), generated_at=GENERATED,
            partners=partners_fixture())
        self.assertEqual(scope(report, 'partner-logos')['uncovered_ids'],
                         ['partner:gap-capital'])
        self.assertEqual(scope(report, 'partner-linkedin')['uncovered_ids'],
                         ['partner:gap-capital'])
        self.assertEqual(scope(report, 'partner-logos')['counts'],
                         {'covered': 1, 'uncovered': 1})

    def test_field_scopes_absent_without_reviewed_data(self):
        report = gap_report.build_report(complete_graph(),
                                         generated_at=GENERATED)
        ids = [s['scope_id'] for s in report['scopes']]
        self.assertNotIn('founder-photos', ids)
        self.assertNotIn('partner-logos', ids)

    def test_summary_lists_named_founder_and_partner_gaps(self):
        report = gap_report.build_report(
            complete_graph(), generated_at=GENERATED,
            research=research_fixture(), partners=partners_fixture())
        summary = gap_report.render_summary(report)
        self.assertIn('founder:gap-co:bare-founder', summary)
        self.assertIn('partner:gap-capital', summary)


class ApprovedFundingReconciliationTests(unittest.TestCase):
    def test_cyble_replay_distinguishes_approved_from_indexed_and_exact_source(self):
        source = 'https://cyble.com/press/cyble-raises-30mn-in-series-b-funding/'
        draft = {'stage': 'Series B', 'amount': 30200000, 'currency': 'USD', 'source_url': source}
        item = {'kind': 'fact', 'id': 'fact:cyble:series-b:30200000', 'status': 'approved',
                'subject': 'startup:cyble', 'draft_round': draft}
        queue = {'entries': [item, {**item, 'id': 'unapproved', 'status': 'deferred'},
                             {**item, 'id': 'no-target', 'subject': 'startup:elsewhere'}]}
        graph = {'entities': [{'kind': 'startup', 'id': 'startup:cyble'}]}
        audit = lambda: gap_report.build_report(
            graph, generated_at=GENERATED, review_queue=queue)['approved_funding_reconciliation']
        self.assertEqual([x['status'] for x in audit()['rows']],
                         ['no_indexed_rounds', 'startup_not_indexed'])
        row = {'startup_id': 'startup:cyble', 'id': 'cyble-2023-series-b',
               'stage': 'Series B', 'amount': 30200000, 'currency': 'USD',
               'announced_on': '2023-11-14', 'source': source}
        graph['funding_rounds'] = [row]
        self.assertEqual(audit()['rows'][0]['round_id'], 'cyble-2023-series-b')
        for update in ({'amount': 24000000}, {'currency': 'AUD'},
                       {'stage': 'Series B extension'}, {'source': source + 'other'}):
            graph['funding_rounds'] = [{**row, **update}]
            self.assertEqual(audit()['rows'][0]['status'], 'rounds_need_reconciliation')
        graph['funding_rounds'] = [row, {**row, 'id': 'ambiguous-duplicate'}]
        self.assertEqual(audit()['rows'][0]['status'], 'rounds_need_reconciliation')
        graph['funding_rounds'] = [row]
        draft['date'] = '2023-11-14'
        self.assertEqual(audit()['rows'][0]['status'], 'rounds_need_reconciliation')
        draft['date_basis'] = 'article-publication'
        self.assertEqual(audit()['rows'][0]['status'], 'exact_evidence_match')

    def test_aravax_rounded_headline_is_an_amount_conflict_not_a_match(self):
        source = ('https://www.aravax.com.au/aravax-closes-series-b-round-with-us42m-to-'
                  'accelerate-phase-2-development-for-peanut-allergy-therapy/')
        draft = {'stage': 'Series B', 'amount': 42000000, 'currency': 'USD',
                 'source_url': source}
        item = {'kind': 'fact', 'id': 'fact:aravax:series-b:42000000', 'status': 'approved',
                'subject': 'startup:aravax', 'draft_round': draft}
        peer = {'startup_id': 'startup:aravax', 'id': 'aravax-2024-series-b',
                'stage': 'Series B', 'amount': 42200000, 'currency': 'USD',
                'announced_on': '2024-01-23', 'source': source}
        graph = {'entities': [{'kind': 'startup', 'id': 'startup:aravax'}],
                 'funding_rounds': [peer]}
        report = lambda: gap_report.build_report(
            graph, generated_at=GENERATED, review_queue={'entries': [item]})
        get = lambda: report()['approved_funding_reconciliation']['rows'][0]
        row = get()
        self.assertEqual(row['status'], 'rounds_need_reconciliation')
        self.assertNotIn('round_id', row)
        self.assertEqual(row['same_source_amount_conflict'], {
            'candidate_round_id': peer['id'], 'draft_amount': 42000000,
            'indexed_amount': 42200000, 'currency': 'USD',
        })
        self.assertIn('USD 42,000,000 in draft vs 42,200,000',
                      gap_report.render_summary(report()))
        for update in ({'currency': 'AUD'}, {'source': source + 'other'},
                       {'stage': 'Series B extension'}, {'amount': None}):
            graph['funding_rounds'] = [{**peer, **update}]
            self.assertNotIn('same_source_amount_conflict', get(), update)
        graph['funding_rounds'] = [peer, {**peer, 'id': 'second-same-source-round'}]
        self.assertNotIn('same_source_amount_conflict', get())
        graph['funding_rounds'] = [peer]
        draft.update(date='2022-12-20', date_basis='article-publication')
        self.assertNotIn('same_source_amount_conflict', get())
        draft.update(date='2024-01-23', amount=42200000)
        self.assertEqual(get()['round_id'], peer['id'])
        self.assertNotIn('same_source_amount_conflict', get())

    def test_reconciliation_is_not_a_collecting_scope(self):
        graph = gappy_graph()
        original = gap_report.build_report(graph, generated_at=GENERATED)
        audited = gap_report.build_report(graph, generated_at=GENERATED, review_queue={})
        self.assertEqual(audited['scopes'], original['scopes'])
        self.assertEqual(audited['totals'], original['totals'])
        self.assertIn('Review queue unavailable.', gap_report.render_summary(audited))


if __name__ == '__main__':
    unittest.main()
