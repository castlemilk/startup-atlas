"""Tests for the DuckDB query dataset generator (scripts/build-query-parquet.py).

Skips cleanly when pyarrow is not installed: the generator itself fails
loudly in that case, and CI installs pyarrow only for the main-branch build,
so the PR checks must not depend on it.
"""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYARROW = importlib.util.find_spec('pyarrow') is not None


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(PYARROW, 'pyarrow is not installed')
class QueryParquetTests(unittest.TestCase):
    def test_generated_tables_match_the_published_json(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        catalogue = json.loads((ROOT / 'data/catalogue.json').read_text(encoding='utf-8'))
        partners = json.loads((ROOT / 'data/partners-reviewed.json').read_text(encoding='utf-8'))
        startups = json.loads((ROOT / 'data/startup-research.json').read_text(encoding='utf-8'))['startups']
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'query'
            manifest = generator.build(out)
            self.assertEqual(manifest['version'], 1)
            self.assertRegex(manifest.get('source_revision', ''), r'^[0-9a-f]{40}$')
            graph = json.loads((ROOT / 'data/graph.json').read_text(encoding='utf-8'))
            expected_tables = {
                'opportunities': len(catalogue['opportunities']),
                'partners': len(partners),
                'partner_leads': len(catalogue['partnerLeads']),
                'startups': len(startups),
                'funding_rounds': sum(len(s.get('funding_rounds') or []) for s in startups),
                'articles': sum(len(s.get('articles') or []) for s in startups),
                'profile_facts': sum(len(s.get('profile_facts') or []) for s in startups),
                'founders': sum(len(s.get('founders') or []) for s in startups),
                'socials': sum(len(s.get('socials') or []) for s in startups),
                'edges': len(graph['edges']),
                'relationships': len(graph['edges']),
                'founder_socials': manifest['tables']['founder_socials']['rows'],
            }
            self.assertEqual(set(manifest['tables']), set(expected_tables))
            self.assertGreater(expected_tables['founder_socials'], 0)
            import pyarrow.parquet as pq
            for name, rows in expected_tables.items():
                table = pq.read_table(out / f'{name}.parquet')
                self.assertEqual(table.num_rows, rows, name)
                self.assertEqual(
                    manifest['tables'][name]['columns'], table.column_names, name
                )
                self.assertEqual(manifest['tables'][name]['file'], f'{name}.parquet')
            written = json.loads((out / 'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(written, manifest)
            # The static build also writes the latest.json pointer the query
            # page follows first (same shape the live indexer writes).
            latest = json.loads((out / 'latest.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['manifest'], 'manifest.json')
            self.assertRegex(latest['version'], r'^static-[0-9a-f]{12}$')
            self.assertEqual(latest['generated_at'], manifest['generated_at'])
            self.assertEqual(latest['source_revision'], manifest['source_revision'])
            self.assertEqual(
                latest['tables'],
                {name: info['rows'] for name, info in manifest['tables'].items()})

    def test_amber_event_precision_does_not_populate_announcement_column(self):
        import shutil
        import pyarrow.parquet as pq
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / 'data'
            data.mkdir()
            for name in ('catalogue.json', 'startup-research.json', 'partners-reviewed.json',
                         'partner-profiles.json', 'graph.json', 'treemap-evidence.json'):
                shutil.copyfile(ROOT / 'data' / name, data / name)
            source = data / 'startup-research.json'
            research = json.loads(source.read_text())
            amber = next(s for s in research['startups'] if s['name'] == 'Amber Electric')
            rounds = {r['id']: r for r in amber['funding_rounds']}
            rounds['amber-electric-2019-seed']['event_on'] = '2019-09'
            rounds['amber-electric-2020-series-a']['event_on'] = '2020'
            for round_id in ('amber-electric-2019-seed', 'amber-electric-2020-series-a'):
                rounds[round_id]['event_on_source'] = 'https://www.amber.com.au/about-us'
            source.write_text(json.dumps(research))
            out = Path(temp) / 'query'
            manifest = generator.build(out, data_dir=data)
            rows = {r['id']: r for r in pq.read_table(out / 'funding_rounds.parquet').to_pylist()
                    if r['startup'] == 'Amber Electric'}
            self.assertIn('event_on', manifest['tables']['funding_rounds']['columns'])
            for round_id, value in [('amber-electric-2019-seed', '2019-09'),
                                    ('amber-electric-2020-series-a', '2020')]:
                self.assertEqual(rows[round_id]['event_on'], value)
                self.assertEqual(rows[round_id]['event_on_source'], 'https://www.amber.com.au/about-us')
                self.assertIsNone(rows[round_id]['announced_on'])
            self.assertIsNone(rows['amber-electric-2021-series-b']['event_on'])
            self.assertIsNone(rows['amber-electric-2021-series-b']['event_on_source'])
            self.assertEqual(rows['amber-electric-2021-series-b']['announced_on'], '2021-05-25')

    def test_live_corpus_founder_social_is_separate_from_company_and_profile_links(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        tables = generator.build_tables(ROOT / 'data')
        rows = [row for row in tables['founder_socials'].to_pylist()
                if row['startup_id'] == 'startup:go1']
        self.assertEqual({row['founder_id'] for row in rows}, {
            'person:andrew-barnes', 'person:chris-eigeland', 'person:chris-hood',
            'person:vu-tran'})
        self.assertEqual(len(rows), 4)
        named = next(row for row in rows if row['founder_id'] == 'person:chris-eigeland')
        self.assertEqual(named['url'], 'https://au.linkedin.com/in/chriseigeland')
        self.assertEqual(named['source'], 'https://www.ycombinator.com/founders/chris-eigeland')
        self.assertEqual(named['reviewed_at'], '2026-11-30')
        self.assertTrue(all(row['platform'] == 'linkedin' for row in rows))
        company = 'https://www.linkedin.com/company/go1/'
        self.assertTrue(any(row['url'] == company for row in tables['socials'].to_pylist()))
        self.assertFalse(any(row['url'] == company for row in rows))

    def test_founder_social_never_joins_by_name_or_uses_company_or_unreviewed_links(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        record = {'url': 'https://uk.linkedin.com/in/sample', 'source': 'https://issuer.example/bio',
                  'reviewed_at': '2026-11-29'}
        alpha = {'id': 'startup:alpha', 'kind': 'startup', 'name': 'Alpha',
                 'socials': [dict(record, url='https://www.linkedin.com/company/alpha')]}
        founder = {'id': 'person:sample', 'kind': 'person', 'name': 'Same Name', 'socials': [
            record, dict(record, url='https://www.linkedin.com/company/alpha'),
            dict(record, url='https://www.linkedin.com.example/in/impersonator'),
            dict(record, url='https://www.linkedin.com/in/unreviewed', reviewed_at=''),
            dict(record, url='https://www.linkedin.com/in/unsourced', source='')]}
        employee = {'id': 'person:staff', 'kind': 'person', 'name': 'Same Name',
                    'socials': [dict(record, url='https://www.linkedin.com/in/staff')]}
        edge = {'from': founder['id'], 'kind': 'founded', 'to': alpha['id']}
        graph = {'entities': [alpha, founder, employee],
                 'edges': [edge, edge, dict(edge, **{'from': employee['id'], 'kind': 'works_at'})]}
        self.assertEqual(generator.founder_social_table(graph).to_pylist(), [{
            'startup_id': alpha['id'], 'startup': alpha['name'],
            'founder_id': founder['id'], 'founder': founder['name'],
            'platform': 'linkedin', **record}])

    def test_cohere_founder_channels_are_exported_with_review_source(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        rows = generator.build_tables(ROOT / 'data')['founder_socials'].to_pylist()
        self.assertEqual({
            (row['founder_id'], row['platform'], row['url'], row['source'], row['reviewed_at'])
            for row in rows if row['startup_id'] == 'startup:cohere'
            and row['platform'] != 'linkedin'
        }, {
            ('person:aidan-gomez', 'github', 'https://github.com/aidangomez',
             'https://gom.ai/', '2026-12-10'),
            ('person:aidan-gomez', 'x', 'https://twitter.com/aidangomez',
             'https://gom.ai/', '2026-12-10'),
            ('person:ivan-zhang', 'github', 'https://github.com/1vn',
             'https://ivanzhang.ca/', '2026-12-10'),
            ('person:ivan-zhang', 'google_scholar', 'https://scholar.google.com/citations?user=qtPcPs4AAAAJ',
             'https://ivanzhang.ca/', '2026-12-10'),
        })

    def test_scholar_presentation_parameters_preserve_exact_reviewed_links(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        source = 'https://colah.github.io/about.html'
        founder = {'website': source}
        social = {'label': 'Google Scholar'}
        prefix = 'https://scholar.google.com/citations?user=6dskOSUAAAAJ'
        for suffix in ('', '&hl=en', '&hl=en&oi=sra'):
            self.assertEqual(generator._founder_profile_platform(
                founder, social, prefix + suffix, source, '2026-12-10'),
                'google_scholar')
        for suffix in ('&user=abcdefgh1234', '&hl=en&hl=fr', '&hl=en&oi=sra&next=https://example.com',
                       '&oi=sra&user=abcdefgh1234', '&hl=en#x', '&view_op=search_authors'):
            self.assertIsNone(generator._founder_profile_platform(
                founder, social, prefix + suffix, source, '2026-12-10'))

    def test_new_channels_require_exact_self_source_label_and_profile_shape(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        source = 'https://founder.example/about'
        def record(label, url, **overrides):
            return {'label': label, 'url': url, 'source': source,
                    'reviewed_at': '2026-12-10', **overrides}
        alpha = {'id': 'startup:alpha', 'kind': 'startup', 'name': 'Alpha'}
        founder = {'id': 'person:sample', 'kind': 'person', 'name': 'Sample',
                   'website': source, 'socials': [
            record('GitHub', 'https://github.com/sample'),
            record('GitHub', 'https://github.com/sample', reviewed_at='2026-12-01'),
            record('X', 'https://x.com/sample'),
            record('Google Scholar', 'https://scholar.google.com/citations?user=abc_DEF-1234'),
            record('GitHub', 'https://github.com/topics'),
            record('GitHub', 'https://github.com/sample/repo'),
            record('X', 'https://x.com/sample/status/42'),
            record('X', 'https://x.com/intent'),
            record('X', 'https://x.com.evil.example/sample'),
            record('X', 'https://x.com/sample_2', source='https://founder.example/elsewhere'),
            record('X', 'https://x.com/sample_3', reviewed_at='2026-02-31'),
            record('X', 'https://x.com/sample_4', reviewed_at=None),
            record('Website', 'https://x.com/sample_5'),
            record('Google Scholar', 'https://scholar.google.com/scholar?user=abc_DEF-1234'),
            record('Google Scholar', 'https://scholar.google.com/citations?user=abc_DEF-1234&user=Xyz_DEF-5678'),
        ]}
        same_name = {'id': 'person:staff', 'kind': 'person', 'name': 'Sample',
                     'website': source,
                     'socials': [record('GitHub', 'https://github.com/staff')]}
        edge = {'from': founder['id'], 'kind': 'founded', 'to': alpha['id']}
        rows = generator.founder_social_table({
            'entities': [alpha, founder, same_name],
            'edges': [edge, edge, dict(edge, **{'from': same_name['id'], 'kind': 'works_at'})],
        }).to_pylist()
        self.assertEqual({(row['founder_id'], row['platform'], row['url'], row['reviewed_at'])
                          for row in rows}, {
            ('person:sample', 'github', 'https://github.com/sample', '2026-12-10'),
            ('person:sample', 'x', 'https://x.com/sample', '2026-12-10'),
            ('person:sample', 'google_scholar',
             'https://scholar.google.com/citations?user=abc_DEF-1234', '2026-12-10'),
        })
        self.assertEqual(len(rows), 3)

    def test_generator_rejects_unexpected_value_types(self):
        generator = load('atlas_query_parquet', 'scripts/build-query-parquet.py')
        with self.assertRaises(ValueError):
            generator._int(1.5)
        with self.assertRaises(ValueError):
            generator._str_list(['ok', 7])

    def test_generator_exits_without_pyarrow(self):
        # Simulate pyarrow being absent by shadowing it with a stub module
        # that raises ImportError. PYTHONPATH precedes site-packages on
        # sys.path, so the stub wins no matter where pyarrow is really
        # installed (user site, system site-packages, or a venv) — the old
        # PYTHONNOUSERSITE-only isolation hid user-site installs only, and
        # broke as soon as a workflow installed pyarrow system-wide.
        # The failure must be explicit, not a silent missing dataset.
        with tempfile.TemporaryDirectory() as stub_dir:
            (Path(stub_dir) / 'pyarrow.py').write_text(
                "raise ImportError('pyarrow is simulated as not installed')\n",
                encoding='utf-8',
            )
            env = {'PATH': '/usr/bin:/bin', 'PYTHONNOUSERSITE': '1',
                   'PYTHONPATH': stub_dir}
            result = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/build-query-parquet.py'),
                 '--out', str(Path(tempfile.gettempdir()) / 'query-no-pyarrow')],
                capture_output=True, text=True, env=env, cwd=ROOT,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn('pyarrow', result.stderr)


if __name__ == '__main__':
    unittest.main()
