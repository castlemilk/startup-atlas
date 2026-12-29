#!/usr/bin/env python3
"""Build a deterministic, attributed graph from reviewed repository data.

Graph format version 2 (additive over version 1 — no existing key is removed
or renamed, so old readers ignore the new fields):

- Entities gain ``canonical_id`` (same as ``id`` today, so a merged ID can be
  traced to its canonical winner) and ``aliases`` (list, default ``[]``).
- Edges gain freshness + confidence fields (see ``scripts/edge_scoring.py``,
  design doc ``docs/KG-CONNECTIVE-TISSUE.md`` §2):
  ``first_seen``, ``last_verified``, ``confidence``, ``confidence_basis``,
  ``stale``.
- Funding edges: a round's ``lead_investor`` (single lead) and each
  entry of ``lead_investors`` (co-led rounds, #353) emit ``led_round``
  (funder → startup) and each entry of ``participants`` emits
  ``participated_in``. The funder is resolved against the partner leads
  (by slug, or by alias/host via ``data/identity.json`` when present); an
  unmatched funder skips that edge and is counted in the build warnings —
  the build never fails on partial data.
- Identity hook: when ``data/identity.json`` exists, any ``merged_from``
  ID resolves to its canonical winner before edges are emitted (and the
  old ID is kept in the winner's ``aliases``). When it is absent,
  behaviour is unchanged.
- Co-founder edges (#527): two people who are both recorded founders of
  the same startup gain a derived person-to-person ``co_founder`` edge,
  one per unordered pair per startup, in canonical ID order, carrying
  ``startup_id`` as its basis. The edge is a deterministic join over the
  two reviewed ``founded`` edges — no new fact is asserted — so it goes
  through the same emit/enrichment path and is not marked inferred (the
  §2 inferred penalty covers evidence-weakening derivations such as
  slug-derived names and fuzzy matches, and a sub-0.50 score would queue
  every derived edge for review). Its source is the founder source the
  pair shares, else the startup's own source, else the first founder's
  source; its verified date is the later of the two founders' dates, the
  point by which both founding facts were verified.
- Records carrying ``superseded_by`` (``profile_facts`` / ``funding_rounds``)
  are excluded from the live graph; they stay in the reviewed files, marked.
- Every edge carries a ``validity`` object (#71): ``valid_from`` /
  ``valid_to`` (ISO dates or ``null``), ``status`` (one of ``current``,
  ``historical``, ``disputed``, ``unknown``) and ``superseded_by`` (the
  replacing relationship's description, or ``null``). A reviewed
  relationship record (startup or partner ``relationships`` entries, or a
  partner-profile ``companies``, ``people`` or ``sponsors`` entry) may
  declare any of these; the builder validates them (parseable dates,
  ``valid_to`` not before ``valid_from``, known status) and derives an
  undeclared status — a past ``valid_to`` or a supersession reads
  ``historical``, any other declaration reads ``current``. Funding-round
  edges (``led_round`` / round ``participated_in``) derive theirs from
  the round itself: leading or joining a round is a completed event, so
  a round with a reviewed ``announced_on`` date yields ``historical``
  with ``valid_from`` on that date; a round dated only by a coarse,
  separately sourced ``event_on`` (year or year-month) whose period has
  fully passed likewise yields ``historical`` but with no bounds, since
  the precision cannot name a day; an undated round declares nothing.
  Founding edges (``founded`` and the derived ``co_founder``) derive
  theirs from the startup record: founding is likewise a completed
  event, so a reviewed ``founded_year`` in the past yields ``historical``
  with no bounds — year precision cannot name a day, and a 1 January
  ``valid_from`` would be an invented date; a current-year or absent
  year declares nothing.
  Edges whose source declares nothing get the explicit ``unknown``
  status with null bounds: no current-ness is ever implied by silence,
  so an old self-reported claim cannot read as a current entitlement.
- Startup entities gain a derived ``latest_value`` figure and a ``listing``
  status when ``data/treemap-evidence.json`` is supplied (see
  ``scripts/latest_value.py``): the figure is computed from the evidence
  stores at build time, never hand-edited, and absent when no gated
  observation exists.

Relationship vocabulary: ``founded``, ``team_member``, ``supports``,
``supports_programme``, ``offers``, ``programme_relationship``,
``led_round``, ``participated_in``, ``subsidiary_of``, ``integrates_with``,
``listed_in_portfolio``, ``member_of_network``, ``co_founder``.

Partner relationships: a reviewed partner record may carry an optional
``relationships`` list — ``{"type", "target", "note", "source"}`` entries
(plus an optional per-entry ``reviewed_at``) declaring typed links to
other entities, e.g. ``member_of_network`` for a fund that belongs to a
network alliance such as the Draper Venture Network. Each entry emits an
edge of kind ``type`` from the partner to the resolved ``target`` node,
with ``note`` as the description. An unknown or self target fails the
build, exactly like a startup relationship. See
``docs/KG-CONNECTIVE-TISSUE.md`` §3.

Edges from a portfolio are only labelled as the source describes; source text is
not evidence of an investment round or an active provider entitlement.

``last_verified`` sourcing, in order: the source record's ``reviewed_at`` /
``checked`` date; the research file's ``reviewed`` date as a last resort for
research-derived edges; otherwise ``null`` (and the edge is stale). There is
no per-edge crawl-run provenance in this builder's inputs, so the crawl-run
step of the §2 chain does not apply here — no date is invented.
``first_seen`` is the earliest date actually known for the edge; with the
single-date sources available here that is the same date as
``last_verified``, and ``null`` when no date is known.
"""
import json
import os
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import edge_scoring as _edge_scoring
except ImportError:  # subagent B's module not landed yet; use the §2 model below
    _edge_scoring = None
try:
    import latest_value as _latest_value
    import currency as _currency
except ImportError:  # derivation is additive; older checkouts build without it
    _latest_value = None
    _currency = None

ROOT = Path(__file__).resolve().parents[1]

# Freshness horizon from the design doc (§2): stale after 90 days unverified.
STALE_AFTER_DAYS = 90


def load(name):
    return json.loads((ROOT / 'data' / name).read_text(encoding='utf-8'))


def slug(name):
    value = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', value).strip('-')


def _host(url):
    """Normalised host for identity/source comparison (lowercase, no www.)."""
    if not url:
        return ''
    host = urlparse(url).netloc.lower()
    if host.startswith('www.'):
        host = host[4:]
    return host.rstrip('.')


def _as_date(value):
    """Parse an ISO date/datetime string to a date, or None when unparseable."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _score_edge_fallback(sources):
    """Faithful local implementation of the §2 scoring model.

    Base 0.50 for a single reviewed source; +0.15 per additional independent
    source (distinct host), capped at 0.95; +0.10 if any source is primary;
    -0.20 if any part of the edge is inferred; a single source caps at 0.80
    (> 0.80 requires >= 2 independent sources agreeing); floor 0.05.
    Scores are rounded to 2 decimals.
    """
    if not sources:
        return 0.05
    hosts = {source.get('host', '') or '' for source in sources}
    score = 0.50
    score += 0.15 * max(0, len(hosts) - 1)
    if any(source.get('type') == 'primary' for source in sources):
        score += 0.10
    if any(source.get('inferred') for source in sources):
        score -= 0.20
    if len(hosts) < 2:
        score = min(score, 0.80)
    return round(max(0.05, min(0.95, score)), 2)


def _stale_fallback(last_verified, today):
    """Stale when last_verified is more than 90 days old or absent."""
    verified = _as_date(last_verified)
    if verified is None:
        return True
    return (today - verified).days > STALE_AFTER_DAYS


def _score(sources):
    if _edge_scoring is not None and hasattr(_edge_scoring, 'score_edge'):
        return _edge_scoring.score_edge(sources)
    return _score_edge_fallback(sources)


def _is_stale(last_verified, today):
    if _edge_scoring is not None and hasattr(_edge_scoring, 'freshness'):
        return bool(_edge_scoring.freshness(last_verified, today)['stale'])
    return _stale_fallback(last_verified, today)


VALIDITY_STATUSES = ('current', 'historical', 'disputed', 'unknown')


def _edge_validity(record, today):
    """Normalise a source record's optional validity declaration (#71).

    Returns the edge's ``validity`` object. Malformed declarations fail
    the build — a relationship with an unparseable bound or an unknown
    status must be fixed in the reviewed source, never silently dropped
    or guessed at.
    """
    valid_from = record.get('valid_from')
    valid_to = record.get('valid_to')
    for label, value in (('valid_from', valid_from), ('valid_to', valid_to)):
        if value is not None and _as_date(value) is None:
            raise ValueError(f'Invalid {label} date on relationship: {value!r}')
    valid_from = _as_date(valid_from)
    valid_to = _as_date(valid_to)
    if valid_from and valid_to and valid_to < valid_from:
        raise ValueError('Relationship valid_to precedes valid_from')
    status = record.get('status')
    if status is not None and status not in VALIDITY_STATUSES:
        raise ValueError(f'Unknown relationship status: {status!r}')
    superseded_by = record.get('superseded_by')
    if superseded_by is not None and not str(superseded_by).strip():
        raise ValueError('Relationship superseded_by must not be empty')
    if status is None:
        if superseded_by or (valid_to and valid_to < today):
            status = 'historical'
        elif valid_from or valid_to:
            status = 'current'
        else:
            status = 'unknown'
    return {'valid_from': valid_from.isoformat() if valid_from else None,
            'valid_to': valid_to.isoformat() if valid_to else None,
            'status': status,
            'superseded_by': superseded_by}


def _event_on_period_passed(value, today):
    """Whether a coarse ``event_on`` period has fully passed (#71).

    Round records may date an event at year (``YYYY``) or year-month
    (``YYYY-MM``) precision in ``event_on`` (with its own
    ``event_on_source``) when no day-precision ``announced_on`` is
    reviewed. The period counts as passed only once it has fully ended
    — a current year or current month may still be in progress, and an
    absent or unparseable value declares nothing.
    """
    if value is None:
        return False
    parts = str(value).strip().split('-')
    try:
        if len(parts) == 1:
            return int(parts[0]) < today.year
        if len(parts) == 2:
            return (int(parts[0]), int(parts[1])) < (today.year, today.month)
    except ValueError:
        return False
    return False


def _round_validity(event, today):
    """Validity for a funding-round edge (#71).

    Leading or participating in a round is a completed event, not an
    ongoing relationship: when the reviewed round record carries an
    ``announced_on`` date, the edge is ``historical`` from that date.
    A round dated only by a coarse ``event_on`` (year or year-month,
    separately sourced) whose period has fully passed is likewise
    ``historical``, but with no ``valid_from`` — the precision cannot
    name a day, and a period-start bound would be an invented date,
    the same rule founding edges follow. An undated round declares
    nothing and keeps the explicit ``unknown`` status — no date is
    invented for it.
    """
    announced = _as_date(event.get('announced_on'))
    if announced is not None:
        return {'valid_from': announced.isoformat(), 'valid_to': None,
                'status': 'historical', 'superseded_by': None}
    event_on = _as_date(event.get('event_on'))
    if event_on is not None and event_on < today:
        return {'valid_from': event_on.isoformat(), 'valid_to': None,
                'status': 'historical', 'superseded_by': None}
    if _event_on_period_passed(event.get('event_on'), today):
        return {'valid_from': None, 'valid_to': None,
                'status': 'historical', 'superseded_by': None}
    return _edge_validity({}, today)


def _offers_validity(offer):
    """Validity declaration for a programme ``offers`` edge (#71).

    Returns a declaration in the shape ``_edge_validity`` normalises, or
    an empty dict. The catalogue's reviewed ``status_controlled`` is the
    evidence: a programme recorded as Closed is no longer offered, so
    the edge declares ``historical`` with ``valid_to`` on its recorded
    deadline when one exists. A closed programme without a deadline
    declares the status only — no date is invented. Any other status
    declares nothing and keeps the explicit ``unknown`` status: an open
    listing is not proof the offer relationship is current.
    """
    if offer.get('status_controlled') != 'Closed':
        return {}
    declaration = {'status': 'historical'}
    deadline = _as_date(offer.get('deadline'))
    if deadline:
        declaration['valid_to'] = deadline.isoformat()
    return declaration


def _founded_validity(startup, today):
    """Validity declaration for a founding edge (#71), or None.

    Founding a startup is a completed event, not an ongoing relationship:
    when the reviewed startup record carries a ``founded_year`` in the
    past, the edge declares ``historical``. Year precision cannot name a
    day, so no ``valid_from`` is derived — a 1 January bound would be an
    invented date. A current-year founding may still be in progress and
    an absent or unparseable year declares nothing, so both return None
    and keep the explicit ``unknown`` status. The declaration rides the
    private ``_declared_validity`` key (like the profile-company and
    offers derivations) so the enrichment pass places ``validity``
    where undeclared edges carry it. ``co_founder`` edges derive from
    the same founding facts and share this validity.
    """
    year = startup.get('founded_year')
    try:
        year = int(str(year).strip()[:4]) if year is not None else None
    except ValueError:
        year = None
    if year is None or year >= today.year:
        return None
    return {'status': 'historical'}


def _identity_maps(identity):
    """Build (merge_map, aliases) from a data/identity.json registry.

    merge_map maps every merged-from ID to its canonical winner; aliases
    maps a canonical ID to its recorded alias list.
    """
    merge_map, aliases = {}, {}
    if not identity:
        return merge_map, aliases
    for entry in identity.get('merges', []) or []:
        if entry.get('from') and entry.get('to'):
            merge_map[entry['from']] = entry['to']
    for canonical, record in (identity.get('entities', {}) or {}).items():
        for old in record.get('merged_from', []) or []:
            merge_map.setdefault(old, canonical)
        if record.get('aliases'):
            aliases[canonical] = list(record['aliases'])
    return merge_map, aliases


def build_graph(profiles, leads, reviewed, catalogue, research, identity=None,
                today=None, evidence=None, fx_table=None):
    today = _as_date(today) or date.today()
    if evidence is not None and fx_table is None and _currency is not None:
        try:
            fx_table = _currency.load_fallback_table()
        except Exception:
            fx_table = None
    merge_map, registry_aliases = _identity_maps(identity)
    research_reviewed = research.get('reviewed')

    def resolve(identity_id):
        seen = set()
        while identity_id in merge_map and identity_id not in seen:
            seen.add(identity_id)
            identity_id = merge_map[identity_id]
        return identity_id

    nodes, edges, rounds, articles = {}, [], [], []
    warnings = []
    # Parallel to edges: the verified date for each edge, from the sourcing
    # chain in the module docstring (None when no date is known).
    edge_verified = []

    def add(kind, name, identity=None, **fields):
        raw_identity = identity or kind + ':' + slug(name)
        identity = resolve(raw_identity)
        if not slug(name):
            raise ValueError(f'Empty entity identity: {name!r}')
        merged = identity != raw_identity
        existing = nodes.get(identity)
        if existing and existing['name'].casefold() != name.casefold() and not merged:
            # A registry merge can put the merged-from name on the node
            # first (its add resolves to the canonical ID), after which the
            # canonical name itself arrives unmerged. That is the same
            # entity, not an ambiguity — the registry records one of the
            # two names as an alias of the canonical record.
            known_aliases = {a.casefold() for a in registry_aliases.get(identity, [])}
            if name.casefold() not in known_aliases and existing['name'].casefold() not in known_aliases:
                raise ValueError(f'Ambiguous entity slug: {existing["name"]!r}, {name!r}')
        aliases = set(registry_aliases.get(identity, []))
        if merged:
            aliases.add(raw_identity)
            if existing and name.casefold() != existing['name'].casefold():
                aliases.add(name)
        if existing:
            existing.update({k: v for k, v in fields.items() if v})
            existing['aliases'] = sorted(set(existing.get('aliases', [])) | aliases)
        else:
            nodes[identity] = {'id': identity, 'canonical_id': identity,
                               'aliases': sorted(aliases), 'kind': kind,
                               'name': name, **fields}
        return identity

    def emit(edge, verified):
        edges.append(edge)
        edge_verified.append(verified)

    partner_slugs = {slug(name) for name in leads}
    partner_slugs.update(slug(name) for name in reviewed)
    partner_slugs.update(slug(name) for name in profiles)
    partner_by_alias = {}
    if identity:
        for canonical, record in (identity.get('entities', {}) or {}).items():
            if not canonical.startswith('partner:'):
                continue
            for alias in record.get('aliases', []) or []:
                partner_by_alias[slug(alias)] = canonical
            host = record.get('identity_key') or ''
            if host and '.' in host:
                partner_by_alias[host] = canonical

    def resolve_funder(name):
        """Resolve a funder name to a partner node id, or None when unmatched."""
        candidate = partner_by_alias.get(slug(name))
        if candidate is None:
            candidate = 'partner:' + slug(name)
            if slug(name) not in partner_slugs:
                return None
        candidate = resolve(candidate)
        if candidate not in nodes:
            return None
        return candidate

    for name in leads:
        record = reviewed.get(name, {})

        partner_id = add('partner', name, summary=record.get('description',''), website=record.get('website',''), source=record.get('source',''))
        # Optional reviewed media fields (coverage programme): a partner
        # record's logo surfaces on the node only with its source, the
        # same both-or-neither rule as catalogue companies below.
        if record.get('logo') and record.get('logo_source'):
            nodes[partner_id]['logo'] = record['logo']
            nodes[partner_id]['logo_source'] = record['logo_source']
    for provider in research.get('technology_providers', []):
        add('provider', provider['name'], summary=provider['description'], website=provider['website'],
            source=provider['source'], logo=provider.get('logo',''), logo_source=provider.get('logo_source',''))

    for offer in catalogue['opportunities']:
        provider_id = add('provider', offer['org'])
        # The catalogue identifies the programme operator; it does not imply
        # an entitlement or establish partnerships with unrelated firms.
        if offer.get('url'):
            programme_id = add('programme', offer['name'], identity='programme:' + offer['id'],
                               summary=offer.get('summary', ''), website=offer['url'],
                               source=offer['url'], opportunity_id=offer['id'])
            # A closed programme's offer is historical (#71); the
            # declaration rides under the private key so the enrichment
            # pass places ``validity`` where undeclared edges carry it.
            offers_validity = _offers_validity(offer)
            emit({'from': provider_id, 'to': programme_id, 'kind': 'offers',
                  'description': 'Programme offered by', 'source': offer['url'],
                  **({'_declared_validity': offers_validity} if offers_validity else {})},
                 offer.get('checked'))
    for partner, profile in profiles.items():
        partner_id = add('partner', partner)
        partner_verified = reviewed.get(partner, {}).get('reviewed_at')
        for person in profile.get('people', []):
            # Team entries are scoped to the firm until their identities have
            # been explicitly reconciled with other people in the graph.
            person_id = add('person', person['name'], identity='person:' + slug(person['name']) + '--' + slug(partner),
                            source=person['source'], logo=person.get('photo', ''),
                            logo_source=person.get('photo_source', ''), socials=person.get('socials', []))
            # A team entry may declare validity (#71) like a profile-company
            # entry; it rides under a private key so the enrichment pass
            # below can place ``validity`` where undeclared edges carry it.
            person_declared = {field: person[field] for field in
                               ('valid_from', 'valid_to', 'status', 'superseded_by')
                               if field in person}
            emit({'from': person_id, 'to': partner_id, 'kind': 'team_member',
                  'description': person.get('role', 'Team member'), 'source': person['source'],
                  **({'_declared_validity': person_declared} if person_declared else {})},
                 person.get('reviewed_at') or partner_verified)
        for company in profile.get('companies', []):
            startup_id = add('startup', company['name'])
            if company.get('logo') and company.get('logo_source'):
                nodes[startup_id]['logo'] = company['logo']
                nodes[startup_id]['logo_source'] = company['logo_source']
            # Portfolio listings use the dedicated listed_in_portfolio kind
            # (issue #78); explicit cohort relationships keep the generic
            # supports kind, since cohort membership is not a portfolio
            # listing and their description already distinguishes them.
            relationship = company.get('relationship', 'Listed in portfolio')
            # A company entry may declare validity (#71) like a relationship
            # record; it rides under a private key so the enrichment pass
            # below can place ``validity`` where undeclared edges carry it.
            declared = {field: company[field] for field in
                        ('valid_from', 'valid_to', 'status', 'superseded_by')
                        if field in company}
            emit({'from': partner_id, 'to': startup_id,
                  'kind': 'listed_in_portfolio' if relationship == 'Listed in portfolio' else 'supports',
                  'description': relationship,
                  'source': company['source'],
                  **({'_declared_validity': declared} if declared else {})},
                 company.get('reviewed_at') or partner_verified)
        for sponsor in profile.get('sponsors', []):
            sponsor_id = add('provider', sponsor['name'])
            if sponsor.get('logo') and sponsor.get('logo_source'):
                nodes[sponsor_id]['logo'] = sponsor['logo']
                nodes[sponsor_id]['logo_source'] = sponsor['logo_source']
            # A sponsor entry may declare validity (#71) the same way.
            sponsor_declared = {field: sponsor[field] for field in
                                ('valid_from', 'valid_to', 'status', 'superseded_by')
                                if field in sponsor}
            emit({'from': sponsor_id, 'to': partner_id, 'kind': 'supports_programme',
                  'description': sponsor.get('relationship', 'Programme supporter'),
                  'source': sponsor['source'],
                  **({'_declared_validity': sponsor_declared} if sponsor_declared else {})},
                 sponsor.get('reviewed_at') or partner_verified)
    for startup in research['startups']:

        live_facts = [fact for fact in startup.get('profile_facts', [])
                      if 'superseded_by' not in fact]
        startup_id = add('startup', startup['name'], summary=startup.get('description', ''), website=startup.get('website', ''), source=startup.get('source', ''), **({'founded_year': startup['founded_year']} if 'founded_year' in startup else {}), logo=startup.get('logo', ''), logo_source=startup.get('logo_source', ''), profile_facts=live_facts, socials=startup.get('socials', []))
        if evidence is not None and _latest_value is not None:
            # Derived headline figure (design §1): never hand-edited, null
            # stays null. listing is always recorded when evidence is in
            # play so consumers can distinguish private/public/subsidiary
            # from "ownership not recorded" (status 'unknown').
            value, listing = _latest_value.derive_latest_value(
                startup.get('funding_rounds', []), evidence, startup_id,
                fx_table)
            if value is not None:
                nodes[startup_id]['latest_value'] = value
            nodes[startup_id]['listing'] = listing
        founder_records = []
        for founder in startup.get('founders', []):
            founder_id = add('person', founder['name'], source=founder['source'], website=founder.get('profile_url', ''), logo=founder.get('photo_url', ''), logo_source=founder.get('photo_source', ''), **({'socials': founder['socials']} if founder.get('socials') else {}), **({'blurb': founder['blurb']} if founder.get('blurb') else {}))
            founded_validity = _founded_validity(startup, today)
            emit({'from': founder_id, 'to': startup_id, 'kind': 'founded',
                  'description': 'Founder', 'source': founder['source'],
                  **({'_declared_validity': founded_validity}
                     if founded_validity else {})},
                 founder.get('reviewed_at') or research_reviewed)
            founder_records.append((founder_id, founder))
        # Co-founder edges (#527): one derived person-to-person edge per
        # unordered founder pair of this startup, in canonical ID order.
        seen_pairs = set()
        for left in range(len(founder_records)):
            for right in range(left + 1, len(founder_records)):
                left_id, left_founder = founder_records[left]
                right_id, right_founder = founder_records[right]
                if left_id == right_id:
                    continue
                if left_id < right_id:
                    from_id, from_founder = left_id, left_founder
                    to_id, to_founder = right_id, right_founder
                else:
                    from_id, from_founder = right_id, right_founder
                    to_id, to_founder = left_id, left_founder
                if (from_id, to_id) in seen_pairs:
                    continue
                seen_pairs.add((from_id, to_id))
                if left_founder.get('source') and \
                        left_founder.get('source') == right_founder.get('source'):
                    pair_source = left_founder['source']
                else:
                    pair_source = startup.get('source') or \
                        from_founder.get('source') or \
                        to_founder.get('source') or ''
                verified_dates = [_as_date(founder.get('reviewed_at') or research_reviewed)
                                  for founder in (left_founder, right_founder)]
                known_dates = [d for d in verified_dates if d is not None]
                pair_verified = max(known_dates).isoformat() if known_dates else None
                founded_validity = _founded_validity(startup, today)
                emit({'from': from_id, 'to': to_id, 'kind': 'co_founder',
                      'description': f"Co-founder of {startup['name']}",
                      'source': pair_source, 'startup_id': startup_id,
                      **({'_declared_validity': founded_validity}
                         if founded_validity else {})},
                     pair_verified)
        for event in startup.get('funding_rounds', []):
            if 'superseded_by' in event:
                continue
            rounds.append({'startup_id': startup_id, **event})
            articles.append({'startup_id': startup_id, 'title': startup['name'] + ' — ' + event['stage'], 'url': event['source'], 'published_on': event.get('announced_on', ''), 'kind': 'funding source'})
            round_verified = event.get('reviewed_at') or event.get('checked') or research_reviewed
            stage = event.get('stage') or 'funding'
            round_leads = []
            if event.get('lead_investor'):
                round_leads.append(event['lead_investor'])
            for co_lead in event.get('lead_investors', []) or []:
                if co_lead not in round_leads:
                    round_leads.append(co_lead)
            for lead in round_leads:
                funder_id = resolve_funder(lead)
                if funder_id is None:
                    warnings.append(
                        f"lead_investor {lead!r} for round {event.get('id')} "
                        f"({startup['name']}) has no matching partner lead; "
                        f"led_round edge skipped")
                else:
                    emit({'from': funder_id, 'to': startup_id, 'kind': 'led_round',
                          'description': f'Led {stage} round', 'source': event['source'],
                          'round_id': event.get('id'),
                          'validity': _round_validity(event, today)}, round_verified)
            for participant in event.get('participants', []) or []:
                funder_id = resolve_funder(participant)
                if funder_id is None:
                    warnings.append(
                        f"participant {participant!r} for round {event.get('id')} "
                        f"({startup['name']}) has no matching partner lead; "
                        f"participated_in edge skipped")
                else:
                    emit({'from': funder_id, 'to': startup_id, 'kind': 'participated_in',
                          'description': f'Participated in {stage} round',
                          'source': event['source'], 'round_id': event.get('id'),
                          'validity': _round_validity(event, today)},
                         round_verified)
        for article in startup.get('articles', []):
            articles.append({'startup_id': startup_id, 'title': article['title'], 'url': article['url'], 'published_on': article.get('published_on', ''), 'kind': article.get('kind', 'news')})

    for startup in research['startups']:
        startup_id = 'startup:' + slug(startup['name'])
        for relation in startup.get('relationships', []):
            target = resolve(relation['target_id'])
            if target not in nodes or target == startup_id:
                raise ValueError(f'Unknown or self relationship target: {relation["target_id"]}')
            emit({'from': startup_id, 'to': target, 'kind': relation['kind'],
                  'description': relation['description'], 'source': relation['source'],
                  'validity': _edge_validity(relation, today)},
                 relation.get('reviewed_at') or research_reviewed)
    # Partner relationships (reviewed records, §3): typed links such as
    # member_of_network from a partner to a network entity. Emitted in
    # the same second pass as startup relationships so every possible
    # target node already exists.
    for name in leads:
        record = reviewed.get(name, {})
        relations = record.get('relationships') or []
        if not relations:
            continue
        partner_id = resolve('partner:' + slug(name))
        if partner_id not in nodes:
            continue
        for relation in relations:
            target = resolve(relation['target'])
            if target not in nodes or target == partner_id:
                raise ValueError(
                    f'Unknown or self relationship target: {relation["target"]}')
            emit({'from': partner_id, 'to': target, 'kind': relation['type'],
                  'description': relation.get('note', ''),
                  'source': relation['source'],
                  'validity': _edge_validity(relation, today)},
                 relation.get('reviewed_at') or record.get('reviewed_at'))
    round_ids = [round['id'] for round in rounds]
    if len(round_ids) != len(set(round_ids)):
        raise ValueError('Funding round identifiers must be unique')
    # The same announcement can document multiple rounds for the same investor.
    # Scope duplicate funding roles to the round while preserving other edge keys.
    # Co-founder edges scope to their basis startup the same way (#527); no
    # other edge kind carries startup_id, so their keys are unchanged.
    key = lambda x: (x['from'], x['to'], x['kind'], x['source'], x.get('round_id') or x.get('startup_id') or '')
    seen = set()
    unique, unique_verified = [], []
    for edge, verified in sorted(zip(edges, edge_verified), key=lambda pair: key(pair[0])):
        if key(edge) not in seen:
            unique.append(edge)
            unique_verified.append(verified)
            seen.add(key(edge))
    # Enrich every edge with the §2 freshness + confidence fields. A source is
    # primary when it is the subject's own site (source host matches either
    # endpoint's website host); otherwise secondary. Nothing here is inferred.
    enriched = []
    for edge, verified in zip(unique, unique_verified):
        last_verified = _as_date(verified)
        source_host = _host(edge.get('source', ''))
        endpoint_hosts = {_host(nodes[endpoint].get('website', ''))
                          for endpoint in (edge['from'], edge['to'])
                          if endpoint in nodes}
        is_primary = bool(source_host) and source_host in endpoint_hosts
        sources = [{'type': 'primary' if is_primary else 'secondary',
                    'url': edge.get('source', ''), 'reviewed_at': verified}]
        if (_edge_scoring is not None
                and hasattr(_edge_scoring, 'build_confidence_basis')):
            basis = _edge_scoring.build_confidence_basis(sources)
        else:
            basis = {'sources': 1,
                     'source_types': ['primary' if is_primary else 'secondary'],
                     'agreement': False, 'inferred': False}
        edge['first_seen'] = last_verified.isoformat() if last_verified else None
        edge['last_verified'] = last_verified.isoformat() if last_verified else None
        edge['confidence'] = _score(sources)
        edge['confidence_basis'] = basis
        edge['stale'] = _is_stale(last_verified, today)
        declared_validity = edge.pop('_declared_validity', None)
        if 'validity' not in edge:
            edge['validity'] = _edge_validity(declared_validity or {}, today)
        enriched.append(edge)
    # An article explicitly supplied by a reviewer can enrich the auto-created funding link.
    unique_articles = {(article['startup_id'], article['url']): article for article in articles}
    return {'version': 2,
            'entities': sorted(nodes.values(), key=lambda n: n['id']),
            'edges': enriched,
            'funding_rounds': sorted(rounds, key=lambda r: r['id']),
            'articles': sorted(unique_articles.values(), key=lambda a: (a['startup_id'], a['url'])),
            'warnings': sorted(warnings)}


def main():
    identity = None
    identity_path = ROOT / 'data' / 'identity.json'
    if identity_path.is_file():
        identity = json.loads(identity_path.read_text(encoding='utf-8'))
    evidence = None
    evidence_path = ROOT / 'data' / 'treemap-evidence.json'
    if evidence_path.is_file():
        evidence = json.loads(evidence_path.read_text(encoding='utf-8'))
    graph = build_graph(load('partner-profiles.json'), load('partner-leads.json'), load('partners-reviewed.json'), load('catalogue.json'), load('startup-research.json'), identity=identity, evidence=evidence)
    if os.environ.get('ATLAS_SOURCE_REVISION'):
        graph['source_revision'] = os.environ['ATLAS_SOURCE_REVISION']
    content = json.dumps(graph, ensure_ascii=False, indent=2) + '\n'
    for name in ['data/graph.json', 'backend/internal/graph/snapshot.json']:
        target = ROOT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    print(f"Graph: {len(graph['entities'])} entities, {len(graph['edges'])} sourced edges, {len(graph['funding_rounds'])} funding rounds")
    if graph['warnings']:
        print(f"Build warnings ({len(graph['warnings'])}):")
        for warning in graph['warnings']:
            print(f"  - {warning}")


if __name__ == '__main__':
    main()
