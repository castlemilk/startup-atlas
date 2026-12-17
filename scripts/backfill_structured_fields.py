#!/usr/bin/env python3
"""Backfill structured fields from data already in the repo. Never guesses.

- Startup ``hq_country`` / ``hq_city``: parsed from existing HQ profile
  facts (``headquarters``, ``business-base``, ``co-headquarters``,
  ``sydney-headquarters`` keys). A value parses only when it contains
  exactly one unambiguous ``City, Country`` pair, or is an exact
  ``City, Region, Country`` value with a reviewed region for that country.
  Other ambiguous values leave the fields absent.
- Round ``stage_normalised``: the controlled vocabulary (Pre-Seed, Seed,
  Pre-Series A, Series A-H, Bridge, Grant, Debt, Crowdfunding, IPO,
  Acquisition, Accelerator, Growth, Secondary, SAFE, Unknown) mapped from the
  free-text ``stage`` spellings. The original ``stage`` is always
  preserved. A stage outside the vocabulary (e.g. Series I, or a stage
  the source never stated) maps to Unknown. Pre-Series A, Accelerator
  and Growth joined the vocabulary on 2026-11-26: sources state those
  stages verbatim (an issuer's own "Pre-Series A" announcement, a
  published accelerator deal, a "strategic growth financing"), so
  normalising them to Unknown was discarding recorded facts, not
  refusing a guess. Secondary joined on the same basis the same day:
  Wise's 2019 and 2020 rounds are stated as secondary rounds in the
  cited coverage, and a secondary is a distinct recorded fact (existing
  shares changing hands, not new primary capital), not a guess.
  SAFE joined on the same basis on 2026-11-27: the NRFC stated Emesent's
  A$15 million July 2026 component verbatim as a SAFE note round, and a
  SAFE is a distinct recorded instrument (a convertible note, not a
  priced equity stage), not a guess. Angel, Public offering, SPAC and
  Token sale joined on 2026-12-16 on the same basis: the C10
  thin-record slices had landed 338 rounds whose descriptive stage
  labels ("Seed (undisclosed)", "Debt facility", "Follow-on public
  offering", "Equity round (reported as Series D)") all sat at Unknown,
  failing the stage guard in tests/test_stage_normalisation.py. The
  normaliser now reads a descriptive label's stated stage — a leading
  Seed/Pre-Seed/Angel, an unambiguous single Series mention, an
  explicit debt facility/loan, a stated secondary, merger, public
  offering, SPAC combination or token sale — while combined rounds
  ("Seed and Series A"), generic descriptors ("Venture round",
  "Strategic investment (undisclosed)") and guarded Series mentions
  (post-/pre-/mislabelled/database-labelled) stay Unknown.
- Opportunity ``deadline`` + controlled status: ``deadline`` is an ISO
  date or null, extracted only when exactly one date parses unambiguously
  from the status text — or, when the status carries no date, from an
  explicit whole-opportunity closing-date statement in the limits text
  (``parse_limits_deadline``; stream/round-qualified dates and non-closing
  dates in limits never count). Controlled status vocabulary: Open, Closing soon,
  Closed, Check intake, Eligibility review, Partner required,
  Apply / verify, Unknown. The controlled value goes in the NEW field
  ``status_controlled``; ``status`` itself keeps the original free text
  verbatim, because existing consumers render it (web/app.js, web/entity.js)
  and the catalogue tests assert on it. (An earlier version of this script
  put the controlled value in ``status`` and the original in
  ``status_text``; that shape is migrated back on sight.)

Writes the fields into ``data/startup-research.json`` and
``data/catalogue.json`` and prints a report (filled / ambiguous / missing
per field). ``--dry-run`` prints the report without writing. The script
is idempotent: ``status`` always holds the original text, so re-running
recomputes the same ``status_controlled`` and ``deadline``. It also
keeps ``data/opportunities-added.json`` in sync — that file mirrors
catalogue entries and the SQLite builder requires the mirror to match
exactly.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HQ_KEYS = ('headquarters', 'business-base', 'co-headquarters', 'sydney-headquarters')

CONTROLLED_STAGES = (
    'Pre-Seed', 'Seed', 'Pre-Series A', 'Series A', 'Pre-Series B', 'Series B', 'Series C',
    'Series D', 'Series E', 'Series F', 'Series G', 'Series H', 'Bridge',
    'Grant', 'Debt', 'Crowdfunding', 'IPO', 'Acquisition', 'Accelerator',
    'Growth', 'Secondary', 'SAFE', 'Spin-out', 'Angel', 'Public offering',
    'SPAC', 'Token sale', 'Unknown',
)

CONTROLLED_STATUSES = (
    'Open', 'Closing soon', 'Closed', 'Check intake', 'Eligibility review',
    'Partner required', 'Apply / verify', 'Unknown',
)

_COUNTRY_ALIASES = {
    'USA': 'United States', 'U.S.': 'United States', 'US': 'United States',
    'UK': 'United Kingdom', 'U.K.': 'United Kingdom',
}

_COUNTRIES = (
    'Australia', 'New Zealand', 'United States', 'USA', 'U.S.', 'US',
    'United Kingdom', 'UK', 'U.K.', 'Canada', 'Singapore', 'Ireland',
    'Germany', 'France', 'Netherlands', 'India', 'Japan', 'China',
    'Israel', 'Brazil', 'South Africa', 'Switzerland', 'Sweden', 'Norway',
    'Denmark', 'Finland', 'Spain', 'Italy', 'Austria', 'Belgium',
)

# Reviewed region labels seen in current HQ facts. Unknown triple formats
# remain pending evidence instead of putting the middle field in hq_city.
_HQ_REGIONS = {
    'California': 'United States',
    'New South Wales': 'Australia',
    'Ontario': 'Canada',
    'Auvergne-Rhône-Alpes': 'France',
}
_COUNTRY_PATTERN = '|'.join(re.escape(country) for country in _COUNTRIES)
_HQ_NAME = r"[^\W\d_]+(?:[ '’\-][^\W\d_]+)*"
_HQ_TRIPLE_RE = re.compile(
    r'(' + _HQ_NAME + r'),[ \t]*(' + _HQ_NAME + r'),[ \t]*(' + _COUNTRY_PATTERN + r')'
)
_HQ_REGION_MENTION_RE = re.compile(
    r'(?<![\w\-])(?:' + '|'.join(re.escape(region) for region in _HQ_REGIONS)
    + r'),[ \t]*(?:' + _COUNTRY_PATTERN + r')(?!\w)'
)

_CITY_COUNTRY_RE = re.compile(
    r"([A-Z][A-Za-z'\u2019\-]+(?:\s+[A-Z][A-Za-z'\u2019\-]+)*),\s*("
    + _COUNTRY_PATTERN + r")\b")

# "X and Y, Country" names two cities for one country: ambiguous, not a pick.
_TWO_CITIES_RE = re.compile(
    r"[A-Z][A-Za-z'\u2019\-]+(?:\s+[A-Z][A-Za-z'\u2019\-]+)*\s+and\s+"
    r"[A-Z][A-Za-z'\u2019\-]+")

_MONTHS = {
    'january': 1, 'jan': 1, 'february': 2, 'feb': 2, 'march': 3, 'mar': 3,
    'april': 4, 'apr': 4, 'may': 5, 'june': 6, 'jun': 6, 'july': 7, 'jul': 7,
    'august': 8, 'aug': 8, 'september': 9, 'sep': 9, 'sept': 9,
    'october': 10, 'oct': 10, 'november': 11, 'nov': 11,
    'december': 12, 'dec': 12,
}
_MONTH_NAMES = '|'.join(sorted(_MONTHS, key=len, reverse=True))
_DATE_RE = re.compile(
    r"(\d{1,2})\s+(" + _MONTH_NAMES + r")\.?\s+(\d{4})", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

# Two streams/rounds in one status line means a date belongs to one of them,
# not to the opportunity as a whole: refuse the deadline.
_MULTI_STREAM_RE = re.compile(r"\bStream\s+[A-Z]\b.*\bStream\s+[A-Z]\b", re.IGNORECASE)

# A limits sentence qualifies its date when it names the stream or round the
# date belongs to: that date is not the opportunity's deadline either.
_STREAM_OR_ROUND_RE = re.compile(r"\bStream\s+[A-Z]\b|\bRound\s+\d+\b", re.IGNORECASE)

# Explicit whole-opportunity closing-date statements in limits text. Only
# these two phrasings count: a date that merely appears in limits (a terms
# change taking effect, a cohort opening, a notification date) is not a
# deadline, however date-like it looks.
_LIMITS_CLOSING_RES = (
    re.compile(r"closing\s+date\s+is\s+(?:" + _DATE_RE.pattern + r")", re.IGNORECASE),
    re.compile(r"\bcloses\s+(?:on\s+)?(?:" + _DATE_RE.pattern + r")", re.IGNORECASE),
)


def parse_hq(value):
    """Parse one HQ from a sourced fact; do not promote a region to a city.

    Keep legacy city/country mentions, including supported prose. Interpret a
    standalone three-part location only for reviewed region-country pairs.
    """
    if not value or not isinstance(value, str):
        return None
    if _TWO_CITIES_RE.search(value):
        return None
    triple = _HQ_TRIPLE_RE.fullmatch(value.strip())
    if triple:
        city, region, country = triple.groups()
        country = _COUNTRY_ALIASES.get(country, country)
        if not city[0].isupper() or city in _HQ_REGIONS or _HQ_REGIONS.get(region) != country:
            return None
        return city, country
    if _HQ_REGION_MENTION_RE.search(value):
        return None
    matches = {(city, _COUNTRY_ALIASES.get(country, country))
               for city, country in _CITY_COUNTRY_RE.findall(value)}
    if len(matches) != 1:
        return None
    return next(iter(matches))


_SERIES_RE = re.compile(r"(?i)^series\s+([A-H])(?:\+|[-\s].*)?$")
_COMBINED_STAGE_RE = re.compile(
    r"(?i)\b(?:seed|angel|pre-seed)\s*(?:and|\+|/)\s*"
    r"(?:seed|series|angel|private token)\b")
_SERIES_MENTION_RE = re.compile(r"(?i)\bseries\s+([A-H])(?:\d|\+|-\d)?\b")
_SERIES_GUARD_RE = re.compile(
    r"(?i)\b(?:post|pre|before|mislabelled|mislabel|called|often|later|"
    r"database|combined)\b|labelled series|and series|\+ series|/ series")
_LEADING_EARLY_STAGE_RE = re.compile(r"(?i)^(seed|pre-seed|angel)\b")
_PRE_SEED_RE = re.compile(r"(?i)^pre[- ]?seed\b")
_SEED_RE = re.compile(
    r"(?i)^(seed|strategic seed|early seed|initial seed|extended seed)\b")
_ANGEL_RE = re.compile(r"(?i)^angel\b")
_SAFE_RE = re.compile(r"(?i)^safe\b")
_SECONDARY_RE = re.compile(r"(?i)\b(?:secondary|tender offer)\b")
_PUBLIC_OFFERING_RE = re.compile(r"(?i)public offering|follow-on offering")
_TOKEN_SALE_RE = re.compile(r"(?i)token (?:sale|purchase|public sale)|presale")
_MERGER_RE = re.compile(
    r"(?i)\bmerger\b|majority[- ]stake sale|asset sale|partial divestiture")
_DEBT_RE = re.compile(
    r"(?i)\bdebt\b|credit facility|credit line|term loan|"
    r"line of credit|ppp loan")
_STAGE_EXACT = {
    'pre-seed': 'Pre-Seed', 'pre seed': 'Pre-Seed', 'preseed': 'Pre-Seed',
    'pre-seed extension': 'Pre-Seed', 'pre seed extension': 'Pre-Seed',
    'seed': 'Seed', 'seed round': 'Seed', 'seed extension': 'Seed',
    'bridge': 'Bridge', 'bridge round': 'Bridge',
    'grant': 'Grant', 'grant award': 'Grant',
    'grant award (non-equity)': 'Grant', 'non-equity grant': 'Grant',
    'debt': 'Debt', 'debt financing': 'Debt', 'venture debt': 'Debt',
    'crowdfunding': 'Crowdfunding', 'crowdfund': 'Crowdfunding',
    'ipo': 'IPO', 'initial public offering': 'IPO',
    'acquisition': 'Acquisition', 'acquired': 'Acquisition',
    # Investment into the acquiring company, not consideration for the sale.
    'acquisition-related investment (stage undisclosed)': 'Unknown',
    # "Early seed backing" describes timing; the spelling itself states
    # the round stage was undisclosed, so it must not read as Seed.
    'early seed backing (round stage undisclosed)': 'Unknown',
    'angel': 'Angel', 'angel round': 'Angel',
    'pre-series a': 'Pre-Series A', 'pre series a': 'Pre-Series A',
    # 180 Seguros' issuer-announced Sep 2025 pre-Series B (C10 slice BY).
    'pre-series b': 'Pre-Series B', 'pre series b': 'Pre-Series B',
    'pre-series b extension': 'Pre-Series B',
    'accelerator': 'Accelerator', 'accelerator round': 'Accelerator',
    'growth': 'Growth', 'growth round': 'Growth',
    'growth financing': 'Growth', 'strategic growth': 'Growth',
    'strategic growth financing': 'Growth',
    'secondary': 'Secondary', 'secondary round': 'Secondary',
    'safe': 'SAFE', 'safe note': 'SAFE', 'safe note round': 'SAFE',
      'spin-out': 'Spin-out', 'spin-out financing': 'Spin-out',
      'spinout': 'Spin-out', 'spinout financing': 'Spin-out',
}


def normalise_stage(stage):
    """Map a free-text round stage to the controlled vocabulary."""
    if not stage or not isinstance(stage, str):
        return 'Unknown'
    text = ' '.join(stage.strip().split())
    if text in CONTROLLED_STAGES:
        return text
    lowered = text.lower()
    if lowered in _STAGE_EXACT:
        return _STAGE_EXACT[lowered]
    match = _SERIES_RE.match(text)
    if match:
        return f"Series {match.group(1).upper()}"
    if 'grant' in lowered:
        return 'Grant'
    if 'crowdfund' in lowered:
        return 'Crowdfunding'
    if 'bridge' in lowered:
        return 'Bridge'
    if 'growth' in lowered:
        return 'Growth'
    if 'accelerator' in lowered:
        return 'Accelerator'
    if 'ipo' in lowered:
        return 'IPO'
    if 'acqui' in lowered:
        return 'Acquisition'
    # Descriptive labels from the C10 thin-record slices state their
    # stage inside a longer label ("Seed (undisclosed)", "Debt
    # facility", "Equity round (reported as Series D)"). Read the
    # stated stage; never infer one the label does not state.
    # A disputed stage is not a stated stage.
    if 'disputed' in lowered:
        return 'Unknown'
    # A combined round states two stages, so no single stage applies
    # (the "Series A+Series B" precedent).
    if _COMBINED_STAGE_RE.search(text) or 'combined' in lowered \
            or 'a/b' in lowered:
        return 'Unknown'
    # An unambiguous single Series mention, unless the label guards it
    # (post-/pre-Series, mislabelled, database-labelled, "later
    # Series A") or a leading Seed/Pre-Seed/Angel is the stated stage
    # and the Series mention only explains the label's history.
    mentions = {m.upper() for m in _SERIES_MENTION_RE.findall(text)}
    if len(mentions) == 1 and not _SERIES_GUARD_RE.search(text) \
            and not _LEADING_EARLY_STAGE_RE.match(text):
        return f"Series {mentions.pop()}"
    if _PRE_SEED_RE.match(text):
        return 'Pre-Seed'
    if _SEED_RE.match(text) or lowered == 'series seed' \
            or 'seed extension' in lowered \
            or lowered.startswith('investment (seed'):
        return 'Seed'
    if _ANGEL_RE.match(text):
        return 'Angel'
    if 'y combinator' in lowered:
        return 'Accelerator'
    if _SAFE_RE.match(text):
        return 'SAFE'
    if _SECONDARY_RE.search(text) \
            and not re.search(r'(?i)partially|incl\.', text):
        return 'Secondary'
    if _PUBLIC_OFFERING_RE.search(text):
        return 'Public offering'
    if 'spac' in lowered:
        return 'SPAC'
    if _TOKEN_SALE_RE.search(text):
        return 'Token sale'
    if _MERGER_RE.search(text):
        return 'Acquisition'
    # Explicit debt instruments; a mixed equity-and-debt label states
    # no single stage and stays Unknown.
    if _DEBT_RE.search(text) and 'equity' not in lowered:
        return 'Debt'
    return 'Unknown'


def parse_deadline(text):
    """Extract an ISO deadline date from opportunity status text.

    Returns the date only when exactly one date parses unambiguously;
    otherwise None. A bare year, several dates, an invalid date, or a
    multi-stream line all refuse.
    """
    if not text or not isinstance(text, str):
        return None
    if _MULTI_STREAM_RE.search(text):
        return None
    found = set()
    for day, month, year in _DATE_RE.findall(text):
        try:
            found.add(date(int(year), _MONTHS[month.lower().rstrip('.')], int(day)))
        except ValueError:
            return None
    for year, month, day in _ISO_DATE_RE.findall(text):
        try:
            found.add(date(int(year), int(month), int(day)))
        except ValueError:
            return None
    if len(found) != 1:
        return None
    return next(iter(found)).isoformat()


def parse_limits_deadline(text):
    """Extract an ISO deadline from an explicit closing-date statement in
    an opportunity's limits text.

    Some programmes record their closing date only in limits ("The listed
    closing date is 30 June 2027") while the status line carries no date.
    Returns the date only when exactly one unqualified closing-date
    statement parses: a sentence naming a stream or round states that
    stream's date, not the opportunity's, and any other date in limits
    (an opening, an effective date, a notification date) is not a
    deadline at all. Several distinct closing dates refuse, as does an
    invalid date.
    """
    if not text or not isinstance(text, str):
        return None
    if _MULTI_STREAM_RE.search(text):
        return None
    found = set()
    for sentence in re.split(r"[.;]\s+", text):
        if _STREAM_OR_ROUND_RE.search(sentence):
            continue
        for pattern in _LIMITS_CLOSING_RES:
            for day, month, year in pattern.findall(sentence):
                try:
                    found.add(date(int(year), _MONTHS[month.lower().rstrip('.')],
                                   int(day)))
                except ValueError:
                    return None
    if len(found) != 1:
        return None
    return next(iter(found)).isoformat()


def map_status(text):
    """Map free-text opportunity status to the controlled vocabulary."""
    if not text or not isinstance(text, str):
        return 'Unknown'
    stripped = text.strip()
    if stripped in CONTROLLED_STATUSES:
        return stripped
    low = stripped.lower()
    if 'closed' in low or 'deadline passed' in low:
        return 'Closed'
    if 'paused' in low:
        return 'Closed'
    if low.startswith('closes') or low.startswith('closing'):
        return 'Closing soon'
    if 'expressions of interest open' in low:
        return 'Open'
    if 'open until' in low or 'open for proposals' in low:
        return 'Open'
    if 'rolling' in low or 'year-round' in low or 'year round' in low:
        return 'Open'
    if 'apply' in low or 'pitch' in low:
        return 'Apply / verify'
    if 'partner required' in low:
        return 'Partner required'
    if 'eligibility' in low:
        return 'Eligibility review'
    if ('intake' in low or 'cohort' in low or 'future cycle' in low
            or 'terms' in low or 'to verify' in low):
        return 'Check intake'
    if 'free trial' in low:
        return 'Open'
    if 'open' in low:
        return 'Open'
    return 'Unknown'


def backfill(research_path, catalogue_path, dry_run=False, additions_path=None):
    research = json.loads(Path(research_path).read_text(encoding='utf-8'))
    catalogue = json.loads(Path(catalogue_path).read_text(encoding='utf-8'))
    report = {
        'hq': {'filled': [], 'ambiguous': [], 'missing': [], 'already_present': []},
        'stages': {'normalised': 0, 'unknown': 0, 'unmapped_spellings': []},
        'opportunities': {'deadline_extracted': [], 'deadline_none': [],
                          'status_counts': {}, 'additions_synced': 0},
    }
    for startup in research['startups']:
        name = startup['name']
        if 'hq_country' in startup or 'hq_city' in startup:
            report['hq']['already_present'].append(name)
        else:
            facts = [fact for fact in startup.get('profile_facts', [])
                     if fact.get('key') in HQ_KEYS]
            if not facts:
                report['hq']['missing'].append(name)
            else:
                parsed = None
                for fact in facts:
                    parsed = parse_hq(fact.get('value', ''))
                    if parsed is not None:
                        break
                if parsed is None:
                    report['hq']['ambiguous'].append(name)
                else:
                    city, country = parsed
                    if not dry_run:
                        startup['hq_city'] = city
                        startup['hq_country'] = country
                    report['hq']['filled'].append(name)
        for round_ in startup.get('funding_rounds', []) or []:
            stage = normalise_stage(round_.get('stage'))
            if not dry_run:
                round_['stage_normalised'] = stage
            if stage == 'Unknown':
                report['stages']['unknown'] += 1
                spelling = round_.get('stage') or ''
                if spelling and spelling not in report['stages']['unmapped_spellings']:
                    report['stages']['unmapped_spellings'].append(spelling)
            else:
                report['stages']['normalised'] += 1
    for opportunity in catalogue['opportunities']:
        # Additive shape (corrected during integration): ``status`` keeps
        # the original free text verbatim — existing consumers render it
        # (web/app.js "Status & source", web/entity.js) and the catalogue
        # tests assert on it — and the controlled vocabulary lives in the
        # NEW field ``status_controlled``. An earlier version of this
        # backfill instead moved the original into ``status_text`` and put
        # the controlled value in ``status``; if that shape is found, it is
        # migrated back here, so re-runs are idempotent either way.
        original = opportunity.get('status_text') or opportunity.get('status', '')
        status = map_status(original)
        deadline = parse_deadline(original)
        if deadline is None:
            # The status line carries no date; a few programmes state their
            # closing date only in limits. Only an explicit, unqualified
            # closing-date statement there counts (see parse_limits_deadline).
            deadline = parse_limits_deadline(opportunity.get('limits'))
            if deadline is not None:
                report['opportunities'].setdefault(
                    'deadline_from_limits', []).append(opportunity['id'])
        if not dry_run:
            opportunity.pop('status_text', None)
            opportunity['status'] = original
            opportunity['status_controlled'] = status
            opportunity['deadline'] = deadline
        counts = report['opportunities']['status_counts']
        counts[status] = counts.get(status, 0) + 1
        if deadline is not None:
            report['opportunities']['deadline_extracted'].append(opportunity['id'])
        else:
            report['opportunities']['deadline_none'].append(opportunity['id'])
    if additions_path is None:
        candidate = Path(catalogue_path).parent / 'opportunities-added.json'
        additions_path = candidate if candidate.is_file() else None
    if additions_path is not None:
        # opportunities-added.json mirrors catalogue entries, and the
        # SQLite builder requires the mirror to match exactly: sync any
        # entry whose catalogue record this backfill changed.
        additions = json.loads(Path(additions_path).read_text(encoding='utf-8'))
        by_id = {opp['id']: opp for opp in catalogue['opportunities']}
        synced = 0
        for addition in additions.get('entries', []):
            entry = addition.get('entry', {})
            updated = by_id.get(entry.get('id'))
            if updated is not None and entry != updated:
                addition['entry'] = json.loads(json.dumps(updated))
                synced += 1
        report['opportunities']['additions_synced'] = synced
        if synced and not dry_run:
            Path(additions_path).write_text(
                json.dumps(additions, ensure_ascii=False, indent=2) + '\n',
                encoding='utf-8')
    if not dry_run:
        Path(research_path).write_text(
            json.dumps(research, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        Path(catalogue_path).write_text(
            json.dumps(catalogue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def print_report(report):
    hq = report['hq']
    print(f"HQ: {len(hq['filled'])} filled, {len(hq['ambiguous'])} ambiguous, "
          f"{len(hq['missing'])} missing, {len(hq['already_present'])} already present")
    if hq['ambiguous']:
        print(f"  ambiguous: {', '.join(sorted(hq['ambiguous']))}")
    stages = report['stages']
    print(f"Stages: {stages['normalised']} normalised, {stages['unknown']} Unknown")
    if stages['unmapped_spellings']:
        print(f"  mapped to Unknown: {', '.join(sorted(stages['unmapped_spellings']))}")
    opps = report['opportunities']
    print(f"Deadlines: {len(opps['deadline_extracted'])} extracted, "
          f"{len(opps['deadline_none'])} none")
    if opps.get('additions_synced'):
        print(f"Additions synced: {opps['additions_synced']} entries in "
              f"opportunities-added.json")
    print("Statuses: " + ', '.join(
        f"{status}={count}" for status, count in
        sorted(opps['status_counts'].items(), key=lambda item: -item[1])))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--research', type=Path, default=ROOT / 'data' / 'startup-research.json')
    parser.add_argument('--catalogue', type=Path, default=ROOT / 'data' / 'catalogue.json')
    parser.add_argument('--dry-run', action='store_true',
                        help='Print the report without writing any files')
    args = parser.parse_args(argv)
    report = backfill(args.research, args.catalogue, dry_run=args.dry_run)
    print_report(report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
