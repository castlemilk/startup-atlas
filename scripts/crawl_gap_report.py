#!/usr/bin/env python3
"""Post-crawl completeness gap report (issue #532).

The crawl counts pages and candidates, never entity completeness, so
catalogue gaps -- startups with zero funding rounds, cohort members
whose accelerator participation never became a round, missing logos and
headshots, people with no socials, rounds with no lead investor -- were
only ever found by hand (25 Nov 2026 crawler self-critique). This script
is the crawl pipeline's mandatory gap-report step: it computes the gaps
from the committed graph and emits a structured report (JSON, plus an
optional Markdown summary) that the partner-research workflow records
into the crawl artifact alongside the run registry (issue #538), so a
crawl run's bookkeeping always carries the current gap list. A crawl
does not count as done until this report runs clean or its gaps are
filed.

The scope math is not duplicated here: the five graph scopes come from
``loop_health_check.coverage_scopes`` (the #537 coverage signal, whose
denominators follow docs/COLLECTION-COVERAGE-CONTRACT.md). This script
adds the scopes the health check does not track, in the same scope-entry
shape: people with no recorded socials (graph level), and -- because the
manual coverage waves of Nov 2026 showed aggregate counts do not get
worked -- per-entity field scopes over the reviewed data files:
founder rows missing a photo or a LinkedIn profile (from
startup-research.json) and reviewed partners missing a logo or a
LinkedIn company page (from partners-reviewed.json). Those scopes name
every uncovered entity, so the daily crawl's gap list is a worklist,
not a statistic.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from loop_health_check import coverage_scopes  # noqa: E402

VERSION = 1


def socials_scope(graph):
    """People with no recorded socials, in the coverage_scopes shape.

    A person counts as covered when their graph entity carries at least
    one socials entry (the reviewed founder-enrichment field); an empty
    or missing list is a gap.
    """
    entities = [e for e in graph.get('entities') or [] if isinstance(e, dict)]
    people = {e.get('id') for e in entities if e.get('kind') == 'person'}
    people.discard(None)
    if not people:
        return None
    covered = {e.get('id') for e in entities
               if e.get('kind') == 'person' and e.get('socials')}
    covered &= people
    uncovered = people - covered
    ratio = len(covered) / len(people)
    return {
        'scope_id': 'person-socials',
        'entity_kind': 'person',
        'eligible_total': len(people),
        'counts': {'covered': len(covered), 'uncovered': len(uncovered)},
        'verification_ratio': ratio,
        'completion': 'complete' if ratio == 1 else 'partial',
        'uncovered_ids': sorted(uncovered),
    }


def gap_scopes(graph):
    """All gap scopes over the graph: the #537 scopes plus socials."""
    scopes = coverage_scopes(graph)
    socials = socials_scope(graph)
    if socials is not None:
        scopes.append(socials)
    return scopes


def _slug(name):
    """Row-reference slug, matching build-review-queue's ``slug``."""
    import re
    return re.sub(r'[^a-z0-9]+', '-', str(name).casefold()).strip('-')


def _founder_has_linkedin(founder):
    """A founder row records LinkedIn via the field or a socials entry."""
    if founder.get('linkedin'):
        return True
    for social in founder.get('socials') or []:
        if not isinstance(social, dict):
            continue
        url = social.get('url') or ''
        host = url.split('/')[2] if '://' in url else ''
        if host.endswith('linkedin.com') and '/in/' in url:
            return True
    return False


def founder_scopes(research):
    """Per-founder photo / LinkedIn scopes over startup-research rows.

    The graph-level person-headshots and person-socials scopes cannot
    say *which field* a given founder is missing (any social covers the
    socials scope; the graph portrait can lag the founder row). These
    scopes name every uncovered founder row as
    ``founder:<startup-slug>:<founder-slug>`` so the gap list is the
    worklist for the headshot and socials producers.
    """
    startups = (research or {}).get('startups') or []
    rows = []
    for startup in startups:
        if not isinstance(startup, dict):
            continue
        for founder in startup.get('founders') or []:
            if isinstance(founder, dict) and founder.get('name'):
                rows.append((startup.get('name') or '', founder))
    if not rows:
        return []
    scopes = []
    for scope_id, covered_fn in (
            ('founder-photos', lambda f: bool(f.get('photo_url'))),
            ('founder-linkedin', _founder_has_linkedin)):
        uncovered = sorted(
            f'founder:{_slug(company)}:{_slug(founder["name"])}'
            for company, founder in rows if not covered_fn(founder))
        ratio = (len(rows) - len(uncovered)) / len(rows)
        scopes.append({
            'scope_id': scope_id,
            'entity_kind': 'founder',
            'eligible_total': len(rows),
            'counts': {'covered': len(rows) - len(uncovered),
                       'uncovered': len(uncovered)},
            'verification_ratio': ratio,
            'completion': 'complete' if ratio == 1 else 'partial',
            'uncovered_ids': uncovered,
        })
    return scopes


def partner_scopes(partners):
    """Per-partner logo / LinkedIn scopes over partners-reviewed rows.

    Partner records carry optional ``logo`` and ``linkedin`` fields
    (additive; absence is the gap). Uncovered partners are named as
    ``partner:<slug>``.
    """
    rows = [(name, record) for name, record in (partners or {}).items()
            if isinstance(record, dict)]
    if not rows:
        return []
    scopes = []
    for scope_id, field in (('partner-logos', 'logo'),
                            ('partner-linkedin', 'linkedin')):
        uncovered = sorted(f'partner:{_slug(name)}'
                           for name, record in rows
                           if not record.get(field))
        ratio = (len(rows) - len(uncovered)) / len(rows)
        scopes.append({
            'scope_id': scope_id,
            'entity_kind': 'partner',
            'eligible_total': len(rows),
            'counts': {'covered': len(rows) - len(uncovered),
                       'uncovered': len(uncovered)},
            'verification_ratio': ratio,
            'completion': 'complete' if ratio == 1 else 'partial',
            'uncovered_ids': uncovered,
        })
    return scopes


def approved_funding_reconciliation(graph, queue):
    """Triage approved funding drafts; never infer matches or publish records."""
    if not isinstance(queue.get('entries'), list):
        return {'status': 'unavailable'}
    startup_ids = {entity['id'] for entity in graph.get('entities', [])
                   if entity.get('kind') == 'startup'}
    by_startup = {}
    for published in graph.get('funding_rounds', []):
        by_startup.setdefault(published.get('startup_id'), []).append(published)

    def stage(row):
        return ' '.join(str(row.get('stage') or '').casefold().split())

    rows = []
    counts = dict.fromkeys(('exact_evidence_match', 'rounds_need_reconciliation',
                            'no_indexed_rounds', 'startup_not_indexed'), 0)
    for item in queue['entries']:
        if item.get('kind') != 'fact' or item.get('status') != 'approved':
            continue
        draft = item.get('draft_round')
        if not isinstance(draft, dict):
            continue
        subject = item['subject']
        published = by_startup.get(subject, [])
        draft_stage = stage(draft)
        amount, source = draft.get('amount'), draft.get('source_url')
        def same_article_stage(row):
            return (draft_stage and stage(row) == draft_stage
                    and isinstance(source, str) and source.startswith('https://')
                    and row.get('source') == source)

        def compatible_day(row):
            return (not draft.get('date') or (
                draft.get('date_basis') in ('article-publication',
                                            'article-dateline')
                and draft['date'] == row.get('announced_on')))

        valid_amount = type(amount) in (int, float) and 0 < amount < float('inf')
        peers = [row for row in published if same_article_stage(row)]
        exact = [
            row['id'] for row in peers
            if valid_amount and row.get('amount') == amount
            and (not draft.get('currency') or draft['currency'] == row.get('currency'))
            and compatible_day(row)
        ]
        if subject not in startup_ids:
            status = 'startup_not_indexed'
        elif not published:
            status = 'no_indexed_rounds'
        elif len(exact) == 1:
            status = 'exact_evidence_match'
        else:
            status = 'rounds_need_reconciliation'
        counts[status] += 1
        row = {'review_id': item['id'], 'startup_id': subject, 'status': status}
        if status == 'exact_evidence_match':
            row['round_id'] = exact[0]
        elif status == 'rounds_need_reconciliation' and not exact and len(peers) == 1:
            peer = peers[0]
            indexed_amount = peer.get('amount')
            currency = draft.get('currency')
            if (valid_amount and type(indexed_amount) in (int, float)
                    and 0 < indexed_amount < float('inf') and indexed_amount != amount
                    and currency and currency == peer.get('currency')
                    and compatible_day(peer)):
                # A rounded headline can differ from the exact amount in the
                # same announcement. Surface the discrepancy, never match it.
                row['same_source_amount_conflict'] = {
                    'candidate_round_id': peer['id'], 'draft_amount': amount,
                    'indexed_amount': indexed_amount, 'currency': currency,
                }
        rows.append(row)
    return {'status': 'measured', 'counts': counts,
            'rows': sorted(rows, key=lambda row: row['review_id'])}


# Same public archive origins as the two gated news fallbacks. The gap report
# is read-only: it neither follows links nor converts them to queue entries.
ARCHIVE_NEWS_PROVENANCE = {
    'baraja-news': (
        'issuer-embedded-archive-link', 'https://www.baraja.com/en/blog',
        re.compile(r'https://www[.]baraja[.]com/en/blog/[A-Za-z0-9-]{1,240}/?'),
    ),
    'abridge-news': (
        'issuer-sitemap-funding-slug', 'https://www.abridge.com/sitemap.xml',
        re.compile(r'https://www[.]abridge[.]com/(?:blog|press-release)/[A-Za-z0-9-]{1,240}/?'),
    ),
}


# Human-reviewed alternate issuer publications. Exact URL + current round
# evidence only; never infer an alias from a slug, title, date or amount.
# See docs/NEWS-ARCHIVE-REVIEW.md for the primary-source comparison.
ARCHIVE_ROUND_FIELDS = ('id', 'startup_id', 'source', 'amount', 'currency', 'announced_on')
REVIEWED_ARCHIVE_ROUND_LINKS = {
    ('abridge-news',
     'https://www.abridge.com/blog/abridge-secures-12-5m-of-funding-to-improve-physician-burnout-and-help-patients-stay-on-top-of-their-health'): (
        'abridge-2022-series-a-1', 'startup:abridge',
        'https://www.abridge.com/press-release/abridge-secures-12-5m-in-funding-and-launches-enterprise-solution-to-combat-physician-burnout-in-healthcare-and-help-patients-stay-on-top-of-their-health',
        12500000, 'USD', '2022-08-11',
    ),
    ('abridge-news',
     'https://www.abridge.com/blog/series-d'): (
        'abridge-2025-series-d', 'startup:abridge',
        'https://www.abridge.com/press-release/series-d',
        250000000, 'USD', '2025-02-17',
    ),
    ('baraja-news',
     'https://www.baraja.com/en/blog/baraja-raises-40m-to-enable-autonomous-vehicles-sooner'): (
        'baraja-2021-series-b', 'startup:baraja',
        'https://www.baraja.com/en/blog/lidar-innovator-baraja-raises-audusd40m-to-enable-autonomous-vehicles-sooner',
        40000000, 'AUD', '2021-03-24',
    ),
}


def archive_link_review(snapshot, rounds):
    """Give the reviewer the links, without inferring a funding event."""
    if (not isinstance(snapshot, dict) or snapshot.get('version') != 1
            or snapshot.get('mode') != 'news'):
        return {'status': 'unavailable'}
    observations = snapshot.get('archive_review_leads')
    if not isinstance(observations, list) or len(observations) > 100:
        return {'status': 'unavailable'}
    counts = {'observed': len(observations), 'awaiting_review': 0,
              'already_recorded': 0, 'reviewed_alternate': 0,
              'duplicate': 0, 'rejected': 0}
    unique = {}
    for row in observations:
        if not isinstance(row, dict) or not isinstance(row.get('source_id'), str):
            counts['rejected'] += 1
            continue
        source = row['source_id']
        provenance = ARCHIVE_NEWS_PROVENANCE.get(source)
        url = row.get('url')
        recorded = row.get('already_recorded')
        if (not provenance or row.get('acquisition') != provenance[0]
                or row.get('discovered_from') != provenance[1]
                or row.get('review_required') is not True or not isinstance(recorded, bool)
                or not isinstance(url, str) or not provenance[2].fullmatch(url)):
            counts['rejected'] += 1
            continue
        key = (source, url.rstrip('/'))
        if key in unique:
            counts['duplicate'] += 1
            # A recorded observation wins over a conflicting spelling variant.
            unique[key]['already_recorded'] |= recorded
            continue
        unique[key] = {'source_id': source, 'url': url, 'discovered_from': provenance[1],
                       'acquisition': provenance[0], 'review_required': True,
                       'already_recorded': recorded}
    rounds_by_id = {}
    for entry in rounds:
        if isinstance(entry, dict) and isinstance(entry.get('id'), str):
            rounds_by_id.setdefault(entry['id'], []).append(entry)
    leads, alternates = [], []
    for key, row in sorted(unique.items()):
        if row['already_recorded']:
            counts['already_recorded'] += 1
            continue
        expected = REVIEWED_ARCHIVE_ROUND_LINKS.get(key)
        if expected:
            matches = rounds_by_id.get(expected[0], [])
            if (len(matches) == 1
                    and tuple(matches[0].get(field) for field in ARCHIVE_ROUND_FIELDS) == expected):
                alternates.append({**row, 'review_required': False,
                                   'round_id': expected[0], 'recorded_source': expected[2]})
                continue
        leads.append(row)
    counts['awaiting_review'] = len(leads)
    counts['reviewed_alternate'] = len(alternates)
    return {'status': 'measured', 'counts': counts, 'leads': leads,
            'reviewed_alternates': alternates}


def _website_host(value):
    """Identify a reviewed web URL without treating the graph as approval."""
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in ('http', 'https') and not parsed.username
                and not parsed.password):
            return parsed.hostname
    except ValueError:
        pass
    return None


def company_profile_intake(graph, research, seed_path):
    """Route gaps to review queues; never assign crawl or asset permission."""
    from crawl import CrawlError, load_approved_csv

    if not isinstance((research or {}).get('startups'), list):
        return {'status': 'unverified', 'reason': 'reviewed_startups_unavailable'}
    reviewed = {row['name']: row for row in research['startups']
                if isinstance(row, dict) and row.get('name')}
    reviewed_hosts = {name: _website_host(row.get('website'))
                      for name, row in reviewed.items()}
    try:
        approved = load_approved_csv(seed_path, set(reviewed), require_qid=False)
    except (OSError, ValueError, CrawlError):
        return {'status': 'unverified', 'reason': 'company_profile_seeds_unreadable_or_invalid'}

    seeded = {row['name']: urlsplit(row['url']).hostname for row in approved}
    conflicts = sorted(name for name, host in seeded.items()
                       if reviewed_hosts[name] != host)
    people = {row['id'] for row in graph.get('entities', [])
              if row.get('kind') == 'person' and row.get('id')}
    founded = {edge.get('to') for edge in graph.get('edges', [])
               if edge.get('kind') == 'founded' and edge.get('from') in people
               and edge.get('source')}
    startups = {row['id']: row for row in graph.get('entities', [])
                if row.get('kind') == 'startup' and row.get('id')}
    counts = {'missing_logo_reference': {}, 'missing_sourced_founder': {}}
    queue = []
    for startup_id, row in startups.items():
        gaps = [key for key, missing in (
            ('missing_logo_reference', not row.get('logo')),
            ('missing_sourced_founder', startup_id not in founded),
        ) if missing]
        if not gaps:
            continue
        name = row.get('name')
        if name in seeded and name in conflicts:
            lane = 'seed_host_mismatch'
        elif not reviewed_hosts.get(name):
            lane = 'needs_reviewed_website'
        elif name not in seeded:
            lane = 'needs_seed_review'
        elif conflicts:
            # The actual collector rejects the entire input on any mismatch.
            lane = 'seed_batch_blocked'
        else:
            lane = 'in_approved_seed'
        for key in gaps:
            counts[key][lane] = counts[key].get(lane, 0) + 1
        queue.append({'startup_id': startup_id, 'gaps': gaps, 'intake': lane,
                      'has_catalogue_website': bool(_website_host(row.get('website')))})
    return {
        'status': 'measured',
        'eligible_startups': len(startups),
        'matching_approved_seeds': len(seeded) - len(conflicts),
        'seed_host_mismatches': conflicts,
        'counts': counts,
        # Work both fields together; use stable IDs as deterministic tie-break.
        'queue': sorted(queue, key=lambda row: (-len(row['gaps']),
                         not row['has_catalogue_website'], row['startup_id'])),
    }


def build_report(graph, *, generated_at, catalogue_revision=None,
                 research=None, partners=None, finance_scopes=(), review_queue=None,
                 archive_news=None, company_profile_seeds=None):
    """Structured gap report for one graph snapshot.

    ``research`` (startup-research.json) and ``partners``
    (partners-reviewed.json) are optional: when supplied, the report
    gains the per-entity founder and partner field scopes. The CLI
    passes the committed files by default, so the workflow's existing
    invocation emits them with no workflow change.
    """
    scopes = gap_scopes(graph) + list(finance_scopes)
    if research is not None:
        scopes.extend(founder_scopes(research))
    if partners is not None:
        scopes.extend(partner_scopes(partners))
    return {
        'version': VERSION,
        'generated_at': generated_at,
        'catalogue_revision': catalogue_revision,
        'scopes': scopes,
        **({'company_profile_intake': company_profile_intake(graph, research, company_profile_seeds)}
           if company_profile_seeds is not None else {}),
        **({'approved_funding_reconciliation': approved_funding_reconciliation(graph, review_queue)}
           if review_queue is not None else {}),
        **({'archive_link_review': archive_link_review(archive_news, graph.get('funding_rounds') or [])}
           if archive_news is not None else {}),
        'totals': {
            'eligible': sum(s['eligible_total'] for s in scopes),
            'covered': sum(s['counts']['covered'] for s in scopes),
            'uncovered': sum(s['counts']['uncovered'] for s in scopes),
        },
    }


def render_summary(report):
    """Readable Markdown summary, in the crawl artifact next to the JSON."""
    totals = report['totals']
    lines = [
        '# Crawl gap report',
        '',
        f"Generated: {report['generated_at']}",
    ]
    if report.get('catalogue_revision'):
        lines.append(f"Catalogue revision: {report['catalogue_revision']}")
    lines += [
        '',
        f"**{totals['uncovered']} gaps** across {len(report['scopes'])} "
        f"scopes ({totals['covered']} of {totals['eligible']} eligible "
        'entities covered). A crawl does not count as done until this '
        'report runs clean or the gaps below are filed.',
        '',
    ]
    for scope in report['scopes']:
        counts = scope['counts']
        lines.append(
            f"## {scope['scope_id']} — {counts['covered']} of "
            f"{scope['eligible_total']} covered, {counts['uncovered']} gaps")
        lines.append('')
        if scope['uncovered_ids']:
            for entity_id in scope['uncovered_ids']:
                round_detail = scope.get('uncovered_rounds', {}).get(entity_id)
                if round_detail:
                    fields = ', '.join(round_detail['fields'])
                    lines.append(f"- {entity_id} ({round_detail['startup_id']}): {fields}")
                else:
                    lines.append(f'- {entity_id}')
        else:
            lines.append('No gaps.')
        lines.append('')
    if audit := report.get('approved_funding_reconciliation'):
        lines += ['## Approved funding drafts vs this graph', '',
                  'Review triage only. This does not establish a missing event, '
                  'validate investor roles, or publish a draft.', '']
        if audit['status'] == 'measured':
            lines.extend(f'- {key}: {count}' for key, count in audit['counts'].items())
            lines.extend(['', 'Approved drafts for indexed startups with no rounds:'])
            lines.extend(f"- {row['review_id']}" for row in audit['rows']
                         if row['status'] == 'no_indexed_rounds')
            conflicts = [row for row in audit['rows'] if row.get('same_source_amount_conflict')]
            if conflicts:
                lines.extend(['', 'Same-source amount conflicts (not matches):'])
                for row in conflicts:
                    diff = row['same_source_amount_conflict']
                    lines.append(f"- {row['review_id']}: {diff['currency']} "
                                 f"{diff['draft_amount']:,} in draft vs "
                                 f"{diff['indexed_amount']:,} in {diff['candidate_round_id']}")
        else:
            lines.append('Review queue unavailable.')
        lines.append('')
    if intake := report.get('company_profile_intake'):
        lines += ['## Startup logo/founder intake', '',
                  'Seed membership does not clear an asset for capture or publication. '
                  'Logo references are counted separately from rendering. '
                  'This section does not change the coverage totals above.', '']
        if intake['status'] == 'measured':
            lines += [f"{intake['eligible_startups']} startups; "
                      f"{intake['matching_approved_seeds']} matching approved seeds.", '']
            if intake['seed_host_mismatches']:
                lines += ['Company-profile seed batch blocked: reviewed host mismatch.', '']
            for field, counts in intake['counts'].items():
                detail = ', '.join(f"{count} {lane.replace('_', ' ')}"
                                   for lane, count in sorted(counts.items()))
                lines += [f"- {field.replace('_', ' ')}: {sum(counts.values())}"
                          + (f" ({detail})" if detail else '')]
        else:
            lines += [f"Unverified: {intake['reason'].replace('_', ' ')}."]
        lines.append('')
    if archive := report.get('archive_link_review'):
        lines += ['## Archive funding links for review', '',
                  'Archive links retained without article fetches by the crawler. URLs marked already recorded '
                  'are counted separately using the crawl snapshot. An alternate link '
                  'may refer to a round already in the catalogue.', '']
        if archive['status'] == 'measured':
            counts = archive['counts']
            lines.append(f"{counts['awaiting_review']} awaiting review; "
                         f"{counts['already_recorded']} already recorded; "
                         f"{counts['reviewed_alternate']} reviewed alternate publications; "
                         f"{counts['duplicate']} repeated; {counts['rejected']} rejected.")
            if archive['leads']:
                lines.extend(f"- {row['source_id']}: <{row['url']}>"
                             for row in archive['leads'])
            else:
                lines.append('None awaiting review in this snapshot.')
            for row in archive['reviewed_alternates']:
                lines.append(f"- Reviewed: <{row['url']}> → {row['round_id']} "
                             f"(<{row['recorded_source']}>).")
        else:
            lines.append('No usable archive review section in this news snapshot.')
        lines.append('')
    return '\n'.join(lines)


def _write(path, text):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    os.replace(temporary, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--graph', type=Path, default=ROOT / 'data/graph.json',
                        help='Committed graph the gaps are computed from')
    parser.add_argument('--research', type=Path,
                        default=ROOT / 'data/startup-research.json',
                        help='Reviewed startup research for the founder '
                             'field scopes (skipped when unreadable)')
    parser.add_argument('--company-profile-seeds', type=Path,
                        help='Reviewed company-profile seed CSV (defaults to the '
                             'committed seed CSV with the default research overlay)')
    parser.add_argument('--partners', type=Path,
                        default=ROOT / 'data/partners-reviewed.json',
                        help='Reviewed partners for the partner field '
                             'scopes (skipped when unreadable)')
    parser.add_argument('--review-queue', type=Path, default=ROOT / 'data/review-queue.json',
                        help='Committed review queue for read-only funding reconciliation')
    parser.add_argument('--news-snapshot', type=Path,
                        help='Saved news crawl for the read-only archive link handoff')
    parser.add_argument('--out', type=Path, default=None,
                        help='Write the JSON report here (default: stdout)')
    parser.add_argument('--summary-md', type=Path, default=None,
                        help='Also write a Markdown summary here')
    parser.add_argument('--catalogue-revision', default=None,
                        help='Main commit the crawl was based on (github.sha)')
    parser.add_argument('--generated-at', default=None,
                        help='ISO timestamp for the report (defaults to now, UTC)')
    args = parser.parse_args(argv)
    generated_at = args.generated_at or datetime.now(timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')
    try:
        graph = json.loads(args.graph.read_text(encoding='utf-8'))
        if not isinstance(graph, dict):
            raise ValueError(f'{args.graph} is not a graph object')
    except (OSError, ValueError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 2
    def _optional_json(path):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    try:
        finance_scopes = json.loads(subprocess.check_output([
            'node', str(ROOT / 'scripts/company-finance-coverage.mjs'),
            'gaps', str(args.graph)], text=True))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'Error: could not measure headquarters and plottable funding: {exc}', file=sys.stderr)
        return 2
    seeds = args.company_profile_seeds
    if seeds is None and args.research == ROOT / 'data/startup-research.json':
        seeds = ROOT / 'data/company-profile-seeds.csv'
    report = build_report(graph, generated_at=generated_at,
                          catalogue_revision=args.catalogue_revision,
                          research=_optional_json(args.research),
                          company_profile_seeds=seeds,
                          partners=_optional_json(args.partners),
                          finance_scopes=finance_scopes,
                          review_queue=_optional_json(args.review_queue) or {},
                          archive_news=(_optional_json(args.news_snapshot) or {})
                          if args.news_snapshot else None)
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    if args.out is not None:
        _write(args.out, text)
    else:
        print(text, end='')
    if args.summary_md is not None:
        _write(args.summary_md, render_summary(report))
    for scope in report['scopes']:
        print(f"{scope['scope_id']}: {scope['counts']['covered']} of "
              f"{scope['eligible_total']} covered, "
              f"{scope['counts']['uncovered']} gaps")
    print(f"total: {report['totals']['uncovered']} gaps across "
          f"{len(report['scopes'])} scopes")
    return 0


if __name__ == '__main__':
    sys.exit(main())
