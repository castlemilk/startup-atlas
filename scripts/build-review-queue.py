#!/usr/bin/env python3
"""Human-in-the-loop validation queue for the Startup Atlas knowledge graph.

Builds/updates the persistent queue ``data/review-queue.json`` (design doc
``docs/KG-CONNECTIVE-TISSUE.md`` section 5) from a crawl-review artifact
directory (``latest-*.json`` files) plus the reviewed data on disk.

Entry kinds
-----------
- ``merge`` — fuzzy identity match in the section 1 review band
  (score 0.65-0.90), plus exact LinkedIn identity-key matches for
  people (score 1.0, #366 slice 3): two person records sharing a
  LinkedIn key are NOT seed-merged when both are canonical, and no
  governed auto path applies merges from unreviewed crawl rows, so
  the pair queues as a proposal instead of being dropped as
  "auto-merge, not queued". Produced by ``scripts/entity_resolution.py``'s
  ``match_candidates`` (present, delivered by subagent A); the local
  fallback in this file implements the same documented algorithm
  (token Jaccard + host bonus; exact identity-key match = 1.0) and is
  used only when that module cannot be imported.
- ``edge`` — graph edge with confidence < 0.50. Confidence comes from
  the edge's own ``confidence`` field when present, otherwise from
  ``scripts/edge_scoring.py``'s ``score_edge`` over the edge's sources
  (one secondary source scores 0.50, so a single-sourced reviewed edge
  is never queued — only inferred or sourceless edges fall below 0.50).
- ``fact`` — draft funding fact from a news item: a draft-round shape
  (startup, amount, currency, stage, date, source URL). Only news whose
  title signals a funding round and whose amount mention appears in the
  title normally qualifies. A dated issuer lead for the same Series round
  can supply a missing headline amount, for human review only. The
  startup is the crawl's per-article attribution (F6):
  items the crawl could not attribute to a tracked startup never
  become drafts. When the article itself names investors for the
  round, the draft also carries them (lead/participants) marked
  ``investors_source: crawl-extracted (unverified)``; only investors
  Atlas already records can be named, and boilerplate backer lists are
  never extracted.
- ``fact`` (value) — draft valuation/listing fact from a news item
  (#414d): a draft-value shape (startup, amount, currency, date, event
  kind in ``latest_value``'s basis vocabulary, stage when the headline
  names one, exchange/ticker when the headline literally carries them
  as ``(NYSE: PATH)``, source URL). Produced by
  ``produce_value_facts`` from the same news candidates the round
  producer reads — the amounts ``_draft_round`` deliberately skips
  because they are valuations, secondary sales or market caps rather
  than raises. Facts already recorded in the evidence stores
  (``startup-research`` round valuations, ``treemap-evidence``
  private valuations / market caps, judged through
  ``scripts/latest_value.py``'s own gates) are never re-proposed.
  Confidence is 0.5 — below the 0.55 fact gate — and the payload lives
  under ``draft_value``, not ``draft_round``, so the fact gating rule
  (which inspects ``draft_round`` only) can never auto-approve one:
  every value fact is a human decision, and approval means recording
  the figure in the evidence stores, where the existing derivation in
  ``latest_value.py`` picks it up. Nothing here publishes data.
- ``startup-lead`` — new portfolio-company name from the profiles crawl
  with nowhere to go yet. Ranked by (distinct partners mentioning it,
  has a website) and capped at 100 entries per run; the rest stay in the
  crawl artifact, not the queue.
- ``headshot`` — staged portrait candidate bound to a professional-bio
  row in profiles mode (#354/#406). The admin panel card shows the
  image; approval there is the promotion decision. Never auto-approved
  by confidence gating in v1.
- ``social`` — crawled social profile URL for a known person (founder
  or partner person): a professional-bio row's schema.org
  ``social_candidates`` or a profiles-mode ``social`` row, matched to
  the person and deduped against the socials they already record, so
  an already-recorded URL never re-queues however it is respelled.
  A crawled profile that disagrees with a recorded one queues as a
  distinctly flagged conflict — LinkedIn keys the identity registry
  (#366), so a wrong recorded URL is the highest-value catch this
  producer makes. Never auto-approved by confidence gating in v1:
  socials are identity evidence, and a wrong one poisons the registry.

After the producers run, confidence gating
(``scripts/review_gating.py``, thresholds in
``data/review-gating.json``) auto-approves the pending entries whose
per-kind rule passes; the rest stay pending for the admin panel.

Dedup
-----
Entries dedup by ``(kind, subject_key)``. A re-run never re-queues an
identical pending entry, and a rejected entry is never re-proposed for
identical evidence: the evidence URLs are fingerprinted (sha256 of the
sorted URL list) and a rejected entry with the same fingerprint blocks
any new entry with the same ``(kind, subject_key)``. New evidence for
the same subject may be proposed again.

Transitions
-----------
``decide(queue, entry_id, decision, by, note)`` moves a pending entry
to ``approved`` or ``rejected`` with ``decided_by`` / ``decided_at`` /
``decision_note``, or to ``deferred`` — a non-final state recording
that further evidence is needed (the note says what); a deferred entry
blocks re-proposal on identical evidence and can be decided for real
later. An approved merge writes into ``data/identity.json``
(``merged_from`` + ``merges[]``) via ``entity_resolution.apply_merge``
when available, otherwise via the local writer in this file following
the same schema. Approved edges and facts record ``decided_by`` on the
entry only — they are applied by the existing MCP write path, never by
editing reviewed files from this builder.

Usage
-----
    python3 scripts/build-review-queue.py --artifact-dir <dir> --run 44 \
        --summary-md /tmp/review-queue-44.md [--queue data/review-queue.json]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date as calendar_date, datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"

# --- optional sibling modules (guarded import; fall back when absent) ---
sys.path.insert(0, str(SCRIPTS))
try:  # subagent A: entity_resolution.py (not yet present at time of writing)
    import entity_resolution as _entity_resolution
except ImportError:  # pragma: no cover - fallback path, covered by tests
    _entity_resolution = None
try:  # subagent B: edge_scoring.py (present)
    import edge_scoring as _edge_scoring
except ImportError:  # pragma: no cover
    _edge_scoring = None
try:  # confidence gating (data/review-gating.json thresholds)
    import review_gating as _review_gating
except ImportError:  # pragma: no cover
    _review_gating = None
try:  # latest-value derivation (#414): its gated views of the evidence
    # stores define what "already recorded" means for value-fact dedup
    import latest_value as _latest_value
except ImportError:  # pragma: no cover
    _latest_value = None

QUEUE_VERSION = 1
REVIEW_LOW = 0.65
REVIEW_HIGH = 0.90
EDGE_LOW_CONFIDENCE = 0.50
STARTUP_LEAD_CAP = 100

# Generic name tokens shared by hundreds of firms. A merge proposal that
# rests on nothing but these (e.g. "1616 Ventures" -> "645 Ventures",
# every "* Foundation" -> the junk "Foundation" seed) is not a real
# identity claim. The matcher in entity_resolution.py scores token
# containment, so without this guard the queue floods with such pairs
# (345 proposals from run #44, 260 of them generic-only). A proposal
# survives only when the two names share a distinctive token, when the
# generic-stripped slugs are near-identical, or when one stripped slug
# contains the other ("box" in "boxgroup").
GENERIC_NAME_TOKENS = frozenset({
    "ventures", "venture", "capital", "partners", "partner",
    "foundation", "fund", "funds", "group", "labs", "lab", "inc", "llc",
    "co", "company", "holdings", "global", "international",
    "accelerator", "studio", "collective", "network", "ai", "the", "and",
    "of", "for", "founder", "founders",
})

FUNDING_TITLE_RE = re.compile(
    r"\b(secures?|raises?|raised|closes?|closed|announces?|lands?|bags?)\b"
    r".*\b(funding|round|series|seed|pre-seed|investment)\b"
    r"|\b(series\s+[a-z]|seed\s+round|funding\s+round|pre-seed\s+round)\b",
    re.IGNORECASE,
)
STAGE_RE = re.compile(
    r"\b(series\s+[A-Z](?:-\d+)?|pre-seed|seed|bridge)\b", re.IGNORECASE
)

# Value-fact headline signals (#414d). A money mention in a news title is
# a valuation/listing fact only when the title says so in so many words:
# "market cap" ahead of the figure, "secondary" in the title together
# with a valuation signal, or a valuation signal itself ("valued at",
# "at a $33B valuation", "$33B valuation"). Anything else stays with the
# round producer (or nowhere). Exchange/ticker are taken only from the
# literal "(NYSE: PATH)" headline form — never inferred.
VALUE_CONFIDENCE = 0.5
TICKER_RE = re.compile(
    r"\((NYSE|NASDAQ|LSE|ASX|TSX)\s*:\s*([A-Z][A-Z0-9.]{0,9})\)")
PRICE_BASIS_RE = re.compile(
    r"\b(pre|post)[- ]money(?:\s+valuation)?"
    r"(?:\s+(?:of|at|is|was|about|around|approximately)){0,3}\s*$")
AFTER_VALUE_RE = re.compile(r"^\s*(?:(pre|post)[- ]money\s+)?valuation\b")
APPROX_RE = re.compile(
    r"\b(about|around|approximately|approx\.?|over|nearly|almost)\b",
    re.IGNORECASE)


def utcnow_iso():
    """Current UTC time as an ISO-8601 Z string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(name):
    """Canonical slug, mirroring ``make-graph.py`` (NFKD, ASCII, lower)."""
    value = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore")
    return re.sub(r"[^a-z0-9]+", "-", value.decode().lower()).strip("-")


def normalise_host(url):
    """Lowercase host, strip leading ``www.`` and trailing dot."""
    if not url or not isinstance(url, str):
        return ""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        host = ""
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]
    return host.rstrip(".")


# Link text longer than this is a card/theme label, not a name. Mirrors
# crawl.py's PROFILE_LONG_LABEL rule, applied again here because a crawl
# artifact can carry polluted names produced before the crawl-side guard
# (or by another producer): run 44 queued eight leads whose names baked
# in a theme heading and/or the company's full marketing description
# (#462), e.g. "Decarbonise the planet Avarni AI-powered carbon ...".
LEAD_LABEL_MAX = 40

# A startup-lead whose name is built ONLY from taxonomy words is a
# partner-site theme/category page, not a company (#460): Madrona's
# Companies filter nav lists "AI & Intelligent Apps", "AI-Enabled
# Biotech", "Consumer & Marketplace" and "Data & Infrastructure" as
# themes profiling other companies, and the crawl emitted each one as
# a lead (two were rejected by agent review after opening the pages
# live). The vocabulary is deliberately narrow — sector/category nouns
# and modifiers, no words that carry identity in real company names
# (no "labs", "platform", "solutions", "technologies") — and the guard
# needs at least two tokens, so a distinctive name always survives.
THEME_LABEL_TOKENS = frozenset({
    "ai", "ml", "intelligent", "apps", "applications", "enabled",
    "biotech", "consumer", "marketplace", "data", "infrastructure",
    "health", "healthcare", "medtech", "fintech", "edtech", "agtech",
    "proptech", "insurtech", "regtech", "legaltech", "hrtech",
    "climate", "cleantech", "greentech", "energy", "sustainability",
    "cybersecurity", "security", "enterprise", "saas", "ecommerce",
    "commerce", "retail", "robotics", "autonomous", "mobility",
    "logistics", "manufacturing", "agriculture", "food", "travel",
    "media", "entertainment", "gaming", "education", "wellness",
    "finance", "financial", "payments", "banking", "insurance",
    "crypto", "web3", "blockchain", "defi", "quantum", "aerospace",
    "defense", "defence", "space", "hardware", "software", "cloud",
    "analytics", "automation", "iot", "semiconductors", "materials",
    "therapeutics", "diagnostics", "devices", "computing", "networks",
    "developer", "devtools", "tools", "and", "the", "of", "for",
    # Navigation/category words harvested as leads (#1729): portfolio
    # filter/FAQ pages ("faq", "ecosystem", "frontier-tech") profile
    # other companies. "frontier" only counts inside a multi-token
    # label (see is_theme_or_category_label), so a lone Frontier
    # still survives as a possible company name.
    "faq", "ecosystem", "frontier", "tech",
})


def is_theme_label(name):
    """True when every token of ``name`` is a taxonomy/category word.

    Such a name labels a theme page that profiles other companies; it
    cannot be a single company's name (#460).
    """
    tokens = re.findall(r"[a-z0-9]+", str(name).casefold())
    return len(tokens) >= 2 and all(t in THEME_LABEL_TOKENS
                                    for t in tokens)


def is_theme_or_category_label(name):
    """``is_theme_label``, plus a lone taxonomy word (#1254).

    ``is_theme_label`` needs at least two tokens, so a single-token
    category page — Madrona's "Security" — escaped it and queued as a
    merge. A lone token counts only when it is itself a word in
    ``THEME_LABEL_TOKENS``; real single-word companies ("Clerk",
    "Cohesity") are not in that set and still survive.
    """
    if is_theme_label(name):
        return True
    tokens = re.findall(r"[a-z0-9]+", str(name).casefold())
    return (len(tokens) == 1 and tokens[0] in THEME_LABEL_TOKENS
            and tokens[0] != "frontier")


def is_numeric_only_name(name):
    """True for a startup name made only of digits, e.g. "100" (#1254)."""
    return bool(name) and str(name).strip().isdigit()


def numeric_name_without_newsroom(item):
    """True for a numeric-named fact item not from its own newsroom (#1254).

    A tracked startup literally named "100" matches any "$100M" /
    "100 companies" text, so a fact may only be queued for it when
    the crawl attributed the article via the source-newsroom basis
    (its own site). A missing attribution is treated conservatively:
    it is not a newsroom basis, so the item is skipped.
    """
    return is_numeric_only_name(item.get("startup")) \
        and item.get("attribution") != "source-newsroom"


# Closed-class English words that are also tracked startup names
# ("Around", "Again", "Away", "Beside", "Anything" today, #1441) —
# the same set crawl.py uses at attribution time. In prose these
# words are grammar, not a company: Procore's press release
# ("...valued at around $3 billion") queued a $75M draft round for
# the startup Around. A fact may only be queued for such a name
# from its own newsroom, or when the article names it in its exact
# capitalised brand form.
COMMON_WORD_NAMES = frozenset({
    "about", "above", "across", "after", "again", "against", "all",
    "along", "also", "although", "among", "an", "and", "another",
    "any", "anyone", "anything", "around", "as", "at", "away", "back",
    "because", "before", "below", "beneath", "beside", "between",
    "beyond", "both", "but", "by", "down", "during", "each", "either",
    "enough", "even", "every", "except", "few", "for", "from",
    "further", "here", "however", "if", "in", "inside", "into", "just",
    "like", "more", "most", "much", "near", "neither", "never",
    "nevertheless", "no", "none", "nor", "not", "now", "of", "off",
    "often", "on", "once", "only", "onto", "or", "other", "others",
    "our", "out", "over", "own", "per", "rather", "same", "since",
    "so", "some", "still", "such", "than", "that", "the", "their",
    "them", "then", "there", "therefore", "these", "they", "this",
    "those", "though", "through", "thus", "to", "together", "too",
    "toward", "towards", "under", "until", "up", "upon", "us", "very",
    "via", "we", "what", "when", "where", "whether", "which", "while",
    "who", "whom", "whose", "why", "will", "with", "within", "without",
    "would", "yet", "you", "your", "yours",
})


def is_common_word_name(name):
    """True for a startup name that is a closed-class English word."""
    return bool(name) and str(name).strip().casefold() in COMMON_WORD_NAMES

# Link text that is a call-to-action, not a company name (#501).
# crawl.py's PROFILE_GENERIC_TEXT slug-derives these at extraction
# time, but — like the #462 polluted names above — an artifact can
# carry the raw label from before that guard or from another
# producer. Run 44 queued ``startup-lead:full-profile``: every Partech
# company card's "( FULL PROFILE )" link text became one lead whose
# website was the last card's company page. The #460 listing guard
# only drops such a group when it aggregates many candidate URLs, so
# a single-card (or small-portfolio) artefact still slipped through.
UI_LABEL_NAMES = frozenset({
    "full profile", "view profile", "see profile", "profile",
    "learn more", "read more", "view more", "view all", "see all",
    "details", "more", "link", "apply", "apply now", "find out more",
})


def is_ui_label(name):
    """True when ``name`` is a UI/call-to-action label, not a name.

    Normalised the way crawl.py's PROFILE_GENERIC_TEXT sees link
    text: case-folded, with surrounding brackets/punctuation removed.
    """
    normalised = " ".join(re.findall(r"[a-z0-9]+", str(name).casefold()))
    return normalised in UI_LABEL_NAMES


# Portfolio pages tag exited holdings in the company title itself:
# HTGF titles read "c-LEcta (Exit)", "Fidlock (Exit)" (#1434). The
# parenthesised status tag is the investor's holding status, not part
# of the company name; slugifying it verbatim queued malformed leads
# (``c-lecta-exit``, ``fidlock-exit``). Strip a trailing parenthesised
# exit tag before keying a lead. Only the parenthesised form fires, so
# a company genuinely named e.g. "Exit Games" is untouched, and a name
# that is only the tag is left for the other guards to drop.
STATUS_TAG_RE = re.compile(r"\s*\(\s*exit(?:ed)?\s*\)\s*$", re.IGNORECASE)


def strip_status_tag(name):
    """Company name with a trailing "(Exit)" holding-status tag removed."""
    stripped = STATUS_TAG_RE.sub("", str(name)).strip()
    return stripped or name


def lead_name_for_row(name, url):
    """Company name for one profiles row, or None when it has none.

    A UI label (#501) is not a name and the row is dropped: crawl.py
    already slug-derives these labels at extraction time, so a fresh
    artifact carries the real company name; a polluted artifact's
    label must not be queued under any key — slug-deriving here
    would also resurrect one lead per card from a listing scrape
    the #460 guard exists to drop.
    """
    if is_ui_label(name):
        return None
    return name


# Harvest artifacts rejected in agent review on 4 Dec 2026 (#1083)
# that the #460/#462/#501 guards do not catch:
#
# 1. A subdomain token became the company name: the StartX companies
#    listing lives on app.finvoice.co (Finvoice's app subdomain) and
#    the lead was queued as "app". A single-token name that is a
#    generic subdomain word, or that equals a non-registrable label
#    of the row's own host, is a URL fragment, not a company.
SUBDOMAIN_NAME_TOKENS = frozenset({
    "app", "www", "mail", "blog", "blogs", "news", "press",
    "articles", "journal", "magazine", "shop", "store", "portal",
    "login", "go", "get", "try", "join", "my", "m", "api", "dev",
    "beta",
})


def is_subdomain_token_name(name, urls):
    """True when ``name`` is a lone subdomain/host token (#1083).

    Fires only for single-token names: either a generic subdomain
    word (``app``, ``portal``, ...) or a token equal to a host label
    of one of ``urls`` other than the registrable (second-level)
    label — the label that actually names the company.
    """
    tokens = slug(name).split("-") if name else []
    if len(tokens) != 1 or not tokens[0]:
        return False
    token = tokens[0]
    if token in SUBDOMAIN_NAME_TOKENS:
        return True
    for url in urls:
        host = normalise_host(url)
        labels = [label for label in host.split(".") if label]
        if len(labels) >= 2 and token in labels[:-2] + labels[-1:]:
            return True
    return False


# 2. OCR-confusable names: SV Angel's portfolio logo alt-text
#    "ApoIIo.io" slug-mangled Apollo into a second lead
#    (``apoiio-io``) alongside the real ``apollo`` lead. Canonicalise
#    a slug by folding the classic OCR confusables (0/o, 1/l, i/l)
#    and dropping a trailing TLD token, so two keys that differ only
#    by those confusions are the same lead. The fold is applied to
#    both sides of every comparison, so it can only merge names that
#    differ solely by an OCR-confusable character.
_OCR_CONFUSABLES = str.maketrans({"0": "o", "1": "l", "i": "l"})
_TLD_TOKENS = frozenset({"io", "com", "net", "org"})


def confusable_key(key):
    """OCR-canonical form of a slug, for dedupe comparisons (#1083)."""
    tokens = str(key).split("-")
    if len(tokens) > 1 and tokens[-1] in _TLD_TOKENS:
        tokens = tokens[:-1]
    return "-".join(tokens).translate(_OCR_CONFUSABLES)


# 3. Known public/legacy mega-cap names scraped from investor
#    portfolio walls (Kleiner Perkins' legacy wall yielded AOL,
#    Netscape and Compaq; Matrix's historic holdings yielded Apple).
#    These are established companies, never startup leads. The list
#    is deliberately limited to unambiguous public/legacy names.
LEGACY_MEGACAP_SLUGS = frozenset({
    "apple", "aol", "netscape", "compaq", "yahoo", "microsoft",
    "google", "alphabet", "amazon", "meta", "facebook", "ibm",
    "oracle", "cisco", "intel", "dell", "hp", "hewlett-packard",
    "adobe", "salesforce", "netflix", "sap", "samsung", "sony",
    "nokia", "motorola", "xerox", "kodak", "myspace", "lycos",
})


def is_legacy_megacap(name):
    """True when ``name`` is a known public/legacy mega-cap (#1083)."""
    return slug(name) in LEGACY_MEGACAP_SLUGS


# One partner contributes at most a couple of candidate URLs for one
# company (URL variants of its profile page). A "lead" aggregating
# many distinct candidate URLs per mentioning partner is a listing
# page scraped as a subject (#460): the Partech "Full Profile" lead
# carried ~30 different companies' profile URLs as its evidence.
LEAD_MAX_URLS_PER_PARTNER = 2
LEAD_URL_FLOOR = 5


def _slug_derived_name(url):
    """Display name from the last URL path segment, title-cased.

    Mirrors crawl.py's ``slug_derived_name``: inferred, never verified.
    Returns None when no usable segment exists.
    """
    if not url or not isinstance(url, str):
        return None
    try:
        parts = urlparse(url)
    except ValueError:
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if not segments:
        return None
    last = unquote(segments[-1]).strip(" .")
    words = [word for word in re.split(r"[-_]+", last) if word]
    if not words:
        return None
    name = " ".join(words).title()
    if len(name) < 2 or name.replace(" ", "").isdigit():
        return None
    return name


def clean_lead_name(name, url):
    """Reduce a long card/theme label to the company name from its URL.

    Only fires when the candidate URL's slug words appear as a
    contiguous run in the name text (the same test crawl.py applies),
    so a genuinely long company name is never replaced. Anything else
    is returned unchanged.
    """
    if len(name) <= LEAD_LABEL_MAX or not url:
        return name
    try:
        segments = [s for s in urlparse(url).path.split("/") if s]
    except ValueError:
        return name
    if not segments:
        return name
    slug_words = re.findall(r"[a-z0-9]+", unquote(segments[-1]).casefold())
    while slug_words and slug_words[-1].isdigit():
        slug_words.pop()
    if not slug_words:
        return name
    text_words = re.findall(r"[a-z0-9]+", name.casefold())
    if not any(text_words[i:i + len(slug_words)] == slug_words
               for i in range(len(text_words) - len(slug_words) + 1)):
        return name
    return _slug_derived_name(url) or name


def evidence_fingerprint(evidence):
    """Stable fingerprint of an entry's evidence URLs."""
    urls = sorted({str(u) for u in evidence if u})
    return hashlib.sha256("\n".join(urls).encode("utf-8")).hexdigest()


def _name_tokens(name):
    return set(re.findall(r"[a-z0-9]+", str(name).lower()))


# Corporate-form tokens that do not distinguish one entity from
# another. Mirrors entity_resolution.LEGAL_NAME_TOKENS: the fallback
# matcher must reach the same auto-merge decisions as the primary.
_LEGAL_NAME_TOKENS = frozenset({
    "pty", "ltd", "limited", "inc", "llc", "plc", "gmbh", "co",
    "company", "corp", "corporation", "the",
})


def _names_equivalent(a, b):
    """Token sets equal once corporate-form tokens are dropped,
    allowing a single-letter token to stand for the full token it
    initialises ("J Example" vs "Jane Example"). Mirrors
    entity_resolution.names_equivalent."""
    tokens_a = _name_tokens(a) - _LEGAL_NAME_TOKENS
    tokens_b = _name_tokens(b) - _LEGAL_NAME_TOKENS
    if not tokens_a or not tokens_b:
        return False
    if tokens_a == tokens_b:
        return True
    if len(tokens_a) != len(tokens_b):
        return False
    unmatched = list(tokens_b)
    for token in sorted(tokens_a):
        hit = next((other for other in unmatched
                    if other == token
                    or (len(token) == 1 and other.startswith(token))
                    or (len(other) == 1 and token.startswith(other))),
                   None)
        if hit is None:
            return False
        unmatched.remove(hit)
    return True


def _jaccard(a, b):
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _stripped_slug(name):
    """Slug with generic tokens removed ('' when nothing distinctive)."""
    return "-".join(t for t in slug(name).split("-")
                    if t not in GENERIC_NAME_TOKENS)


def merge_is_plausible(subject_id, candidate_id):
    """Guard against the matcher's generic-token false positives.

    A merge proposal is plausible when the two names share at least
    one distinctive (non-generic) token, when their generic-stripped
    slugs are near-identical (difflib ratio > 0.80), or when one
    stripped slug contains the other ("box" in "boxgroup"). A name
    proposed against itself is never plausible. This is a queue-side
    guard only — it does not change entity_resolution's scores.
    """
    if subject_id == candidate_id:
        return False
    subject = subject_id.split(":", 1)[1]
    candidate = candidate_id.split(":", 1)[1]
    if (_name_tokens(subject) & _name_tokens(candidate)
            - GENERIC_NAME_TOKENS):
        return True
    stripped_subject = _stripped_slug(subject)
    stripped_candidate = _stripped_slug(candidate)
    if not stripped_subject or not stripped_candidate:
        return False
    if (stripped_subject in stripped_candidate
            or stripped_candidate in stripped_subject):
        return min(len(stripped_subject),
                   len(stripped_candidate)) >= 3
    return difflib.SequenceMatcher(
        None, stripped_subject, stripped_candidate).ratio() > 0.80


def local_match_candidates(name, identity_key, kind, registry):
    """Fallback for ``entity_resolution.match_candidates`` (section 1).

    ``registry`` is an identity-shaped dict (``{"entities": {id:
    {"name", "kind", "identity_key", ...}}}``). Exact identity-key
    match with an equivalent name = 1.0 (auto-merge); a shared key
    with a non-equivalent name (subsidiary/programme on a shared host)
    is a review proposal at 0.87 with basis
    "shared-key-name-mismatch", mirroring entity_resolution.
    Otherwise token Jaccard plus a 0.15 host
    bonus when the identity keys share a host, capped at 0.89 so name
    similarity alone never auto-merges. Returns scored candidates
    sorted best-first: [{"id", "name", "score", "basis",
    "identity_key", "auto_merge"}]. Only scores >= 0.65 are returned.
    """
    name_tokens = _name_tokens(name)
    key_host = normalise_host("https://" + identity_key) if identity_key else ""
    out = []
    for cand_id, cand in (registry.get("entities") or {}).items():
        if cand.get("kind") != kind:
            continue
        cand_key = cand.get("identity_key") or ""
        if identity_key and cand_key and identity_key == cand_key:
            if _names_equivalent(name, cand.get("name", "")):
                out.append({"id": cand_id, "name": cand.get("name", ""),
                            "score": 1.0, "basis": "identity-key",
                            "identity_key": cand_key, "auto_merge": True})
            else:
                out.append({"id": cand_id, "name": cand.get("name", ""),
                            "score": 0.87,
                            "basis": "shared-key-name-mismatch",
                            "identity_key": cand_key, "auto_merge": False})
            continue
        score = _jaccard(name_tokens, _name_tokens(cand.get("name", "")))
        cand_host = normalise_host("https://" + cand_key) if cand_key else ""
        if key_host and cand_host and key_host == cand_host:
            score += 0.15
            basis = "name similarity + shared host"
        else:
            basis = "name similarity"
        score = round(min(score, 0.89), 2)
        if score >= REVIEW_LOW:
            out.append({"id": cand_id, "name": cand.get("name", ""),
                        "score": score, "basis": basis,
                        "identity_key": cand_key or None,
                        "auto_merge": False})
    out.sort(key=lambda c: (-c["score"], c["id"]))
    return out


def linkedin_key(url):
    """LinkedIn identity key for a URL, via entity_resolution (#366).

    Delegates to ``entity_resolution.normalise_linkedin()`` so crawl
    rows and reviewed rows can never derive different keys for the
    same URL (docs/PERSON-IDENTITY.md Decision 2). The regex fallback
    mirrors the old local behaviour only when that module cannot be
    imported.
    """
    if _entity_resolution is not None:
        return _entity_resolution.normalise_linkedin(url)
    match = re.search(r"linkedin\.com/in/([a-z0-9-]+)", url or "",
                      re.IGNORECASE)
    return "linkedin.com/in/" + match.group(1).lower() if match else ""


def match_candidates(name, identity_key, kind, registry):
    """Score identity-match candidates, via entity_resolution if present."""
    if _entity_resolution is not None:
        return _entity_resolution.match_candidates(
            name, identity_key, kind, registry)
    return local_match_candidates(name, identity_key, kind, registry)


def _apply_merge_local(registry, from_id, to_id, basis, decided_by):
    """Fallback for ``entity_resolution.apply_merge`` (section 1 schema)."""
    entities = registry.setdefault("entities", {})
    for entity_id in (from_id, to_id):
        if entity_id not in entities:
            kind, name_slug = entity_id.split(":", 1)
            entities[entity_id] = {
                "name": name_slug.replace("-", " ").title(),
                "kind": kind, "aliases": [], "identity_key": None,
                "identity_basis": "name-only", "merged_from": [],
                "updated_at": utcnow_iso(),
            }
    winner = entities[to_id]
    if from_id not in winner["merged_from"]:
        winner["merged_from"].append(from_id)
    winner["updated_at"] = utcnow_iso()
    merges = registry.setdefault("merges", [])
    if not any(m.get("from") == from_id and m.get("to") == to_id
               for m in merges):
        merges.append({"from": from_id, "to": to_id, "basis": basis,
                       "decided_by": decided_by, "decided_at": utcnow_iso()})
    return registry


def apply_merge(registry, from_id, to_id, basis, decided_by):
    """Record a merge in the identity registry (section 1 schema)."""
    if _entity_resolution is not None:
        return _entity_resolution.apply_merge(
            registry, from_id, to_id, basis, decided_by)
    return _apply_merge_local(registry, from_id, to_id, basis, decided_by)


# ---------------------------------------------------------------- queue I/O

def new_queue():
    return {"version": QUEUE_VERSION, "entries": []}


def load_queue(path):
    path = Path(path)
    if not path.exists():
        return new_queue()
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if data.get("version") != QUEUE_VERSION:
        raise ValueError(f"unsupported queue version: {data.get('version')!r}")
    data.setdefault("entries", [])
    return data


def save_queue(queue, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(queue["entries"], key=lambda e: e["id"])
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"version": QUEUE_VERSION, "entries": entries},
                  handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ------------------------------------------------------------- entry helpers

def _new_entry(entry_id, kind, subject, subject_key, candidates, evidence,
               confidence, run):
    return {
        "id": entry_id,
        "kind": kind,
        "subject": subject,
        "subject_key": subject_key,
        "candidates": candidates,
        "evidence": sorted({str(u) for u in evidence if u}),
        "confidence": round(float(confidence), 2),
        "created_at": utcnow_iso(),
        "run": str(run),
        "status": "pending",
        "decided_by": None,
        "decided_at": None,
        "decision_note": None,
        "evidence_fingerprint": evidence_fingerprint(evidence),
    }


def _value_key_without_month(subject_key):
    """Value-fact subject key minus its month segment, or None.

    Keys read ``<startup>:value:<event>:<amount>:<YYYY-MM|undated>``;
    anything else is not a value fact and returns None.
    """
    match = re.fullmatch(
        r"(.+:value:[a-z-]+:\d+):(?:\d{4}-\d{2}|undated)",
        str(subject_key or ""))
    return match.group(1) if match else None


def add_entry(queue, entry):
    """Add ``entry`` unless dedup blocks it.

    Blocked when an entry with the same ``(kind, subject_key)`` is
    pending or approved, or when a rejected or deferred entry with the
    same key carries the identical evidence fingerprint (a deferred
    entry is waiting on further evidence, so only genuinely new
    evidence re-proposes it). Returns True when the entry was added.
    """
    key = (entry["kind"], entry["subject_key"])
    for existing in queue["entries"]:
        if (existing["kind"], existing["subject_key"]) != key:
            # The old producer inferred post-money from the Series label.
            # Do not re-queue the identical evidence under a corrected
            # generic key or rewrite a historical review decision.
            draft = entry.get("draft_value") or {}
            old_draft = existing.get("draft_value") or {}
            if (key[0] == existing["kind"] == "fact"
                    and draft.get("event") == "announced_valuation"
                    and old_draft.get("event") == "last_round_post_money"
                    and existing["subject_key"].replace(
                        ":value:last-round-post-money:",
                        ":value:announced-valuation:", 1) == key[1]
                    and existing.get("evidence_fingerprint")
                    == entry["evidence_fingerprint"]):
                return False
            # Duplicate valuation, dated vs undated (#1729): the same
            # company+event+amount queued twice when one source page
            # carries a date and another does not (Doppel's $1.25B from
            # its press release and its /series-d page). Subject keys
            # differ only in the trailing month segment; a pending or
            # approved twin blocks the second. Two differently-dated
            # observations stay separate — they may be distinct events.
            if (key[0] == existing["kind"] == "fact"
                    and existing["status"] in ("pending", "approved")
                    and _value_key_without_month(key[1]) is not None
                    and _value_key_without_month(key[1])
                    == _value_key_without_month(existing["subject_key"])
                    and ("undated" in (key[1].rsplit(":", 1)[-1],
                                       existing["subject_key"]
                                       .rsplit(":", 1)[-1]))):
                return False
            # Cross-run duplicate (#1385): the same company harvested
            # under a name variant in a later run (capi after
            # capi-money, both capimoney.com) is already queued —
            # same normalised website domain and variant names, with
            # the existing lead pending or approved, blocks a second
            # lead. Different names on one domain do not block.
            if (entry["kind"] == "startup-lead"
                    and existing["kind"] == "startup-lead"
                    and existing["status"] in ("pending", "approved")
                    and same_domain_name_variant(
                        entry["subject_key"],
                        (entry.get("mentions") or {}).get("website"),
                        existing["subject_key"],
                        (existing.get("mentions") or {}).get("website"))):
                return False
            continue
        if existing["status"] in ("pending", "approved"):
            return False
        if existing["status"] in ("rejected", "deferred") and existing.get(
                "evidence_fingerprint") == entry["evidence_fingerprint"]:
            return False
    entry["id"] = _unique_id(queue, entry["id"])
    queue["entries"].append(entry)
    return True


def _unique_id(queue, entry_id):
    """Disambiguate an id already used in the queue (re-proposal after a
    rejection with new evidence keeps the plain id for the first entry
    and takes ``#2``, ``#3`` ... after it)."""
    candidate, n = entry_id, 2
    existing_ids = {e["id"] for e in queue["entries"]}
    while candidate in existing_ids:
        candidate = f"{entry_id}#{n}"
        n += 1
    return candidate


def decide(queue, entry_id, decision, by, note=None, identity_path=None):
    """Decide a pending or deferred entry.

    ``decision`` is ``"approved"``, ``"rejected"`` or ``"deferred"``.
    Sets ``status``, ``decided_by``, ``decided_at`` and
    ``decision_note``. Deferring is not a final decision: it records
    who deferred the entry and why (the note names the further
    evidence requested), applies nothing, and the entry can be decided
    for real once that evidence arrives. An approved merge writes into
    the identity registry at ``identity_path`` (``merged_from`` +
    ``merges[]``); approved edges and facts only record ``decided_by``
    on the entry — they are applied by the existing MCP write path,
    never by editing reviewed files here. Returns the decided entry.
    Raises ValueError for an unknown id, a bad decision, or an entry
    already finally decided (approved/rejected).
    """
    if decision not in ("approved", "rejected", "deferred"):
        raise ValueError(f"decision must be 'approved', 'rejected' or "
                         f"'deferred', got {decision!r}")
    entry = next((e for e in queue["entries"] if e["id"] == entry_id), None)
    if entry is None:
        raise ValueError(f"unknown queue entry: {entry_id!r}")
    if entry["status"] not in ("pending", "deferred"):
        raise ValueError(f"entry {entry_id!r} is already "
                         f"{entry['status']}, cannot decide it again")
    entry["status"] = decision
    entry["decided_by"] = by
    entry["decided_at"] = utcnow_iso()
    entry["decision_note"] = note
    if decision == "approved" and entry["kind"] == "merge":
        if identity_path is None:
            identity_path = ROOT / "data" / "identity.json"
        registry = load_json(identity_path, None) or {
            "version": 1, "generated_at": utcnow_iso(),
            "source_revision": None, "entities": {}, "merges": [],
        }
        candidates = entry.get("candidates") or []
        if candidates:
            basis = candidates[0].get("basis", "review-queue")
            _ensure_merge_entities(registry, entry["subject"],
                                   candidates[0]["id"],
                                   entry.get("subject_key"))
            apply_merge(registry, entry["subject"],
                        candidates[0]["id"], basis, by or "review-queue")
            identity_path = Path(identity_path)
            identity_path.parent.mkdir(parents=True, exist_ok=True)
            with open(identity_path, "w", encoding="utf-8") as handle:
                json.dump(registry, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
    return entry


# -------------------------------------------------------------- data sources

def _local_build_registry(data_dir):
    """Identity-shaped registry from the reviewed data on disk.

    Used only when ``entity_resolution`` cannot be imported. Seeds
    partners (reviewed + leads) and startups (startup-research) with
    website-host identity keys, falling back to ``name-only``.
    """
    data_dir = Path(data_dir)
    entities = {}

    def add(kind, name, identity_key, basis):
        entity_id = f"{kind}:{slug(name)}"
        entities.setdefault(entity_id, {
            "name": name, "kind": kind, "aliases": [],
            "identity_key": identity_key or None,
            "identity_basis": basis, "merged_from": [],
            "updated_at": utcnow_iso(),
        })

    reviewed = load_json(data_dir / "partners-reviewed.json", {}) or {}
    for name, record in reviewed.items():
        host = normalise_host((record or {}).get("website", ""))
        add("partner", name, host, "website-host" if host else "name-only")
    for name in load_json(data_dir / "partner-leads.json", []) or []:
        add("partner", name, None, "name-only")
    research = load_json(data_dir / "startup-research.json", {}) or {}
    for startup in research.get("startups", []):
        host = normalise_host(startup.get("website", ""))
        add("startup", startup["name"], host,
            "website-host" if host else "name-only")
    return {"version": 1, "generated_at": utcnow_iso(),
            "source_revision": None,
            "entities": dict(sorted(entities.items())), "merges": []}


def build_registry(data_dir):
    """Identity registry for matching, in the section 1 shape.

    Prefers the seeded ``data/identity.json`` when it exists, then
    ``entity_resolution.build_registry``; falls back to a local seed
    from the reviewed files when neither is available.
    """
    data_dir = Path(data_dir)
    identity = load_json(data_dir / "identity.json", None)
    if identity:
        return identity
    if _entity_resolution is not None:
        try:
            return _entity_resolution.build_registry(data_dir)
        except Exception:
            pass  # missing reviewed files in a test fixture: local seed
    return _local_build_registry(data_dir)


def _ensure_merge_entities(registry, from_id, to_id, subject_key):
    """Make sure both sides of a merge exist in the registry.

    ``entity_resolution.apply_merge`` raises on unknown IDs, but a
    queue subject is a crawl name that may not be registered yet. A
    missing side is added as a minimal record (name-only unless the
    subject key is a host or LinkedIn URL); nothing is invented beyond
    the name and the key the queue entry already carries.
    """
    entities = registry.setdefault("entities", {})
    for entity_id in (from_id, to_id):
        if entity_id in entities:
            continue
        kind, name_slug = entity_id.split(":", 1)
        key = None
        basis = "name-only"
        if entity_id == from_id and subject_key:
            if subject_key.startswith("linkedin.com/in/"):
                key, basis = subject_key, "linkedin-url"
            elif "." in subject_key and " " not in subject_key:
                key, basis = normalise_host(subject_key), "website-host"
        entities[entity_id] = {
            "name": name_slug.replace("-", " ").title(),
            "kind": kind, "aliases": [], "identity_key": key,
            "identity_basis": basis, "merged_from": [],
            "updated_at": utcnow_iso(),
        }
    return registry


def load_artifact(artifact_dir, stem):
    """Load ``latest-<stem>.json`` (or ``<stem>.json``) from the artifact."""
    artifact_dir = Path(artifact_dir)
    for name in (f"latest-{stem}.json", f"{stem}.json"):
        path = artifact_dir / name
        if path.exists():
            return load_json(path, {}) or {}
    return {}


# ---------------------------------------------------------------- producers

def produce_merges(artifact_dir, data_dir, run):
    """Merge entries from the section 1 review band (0.65-0.90)."""
    registry = build_registry(data_dir)
    entries = []

    def propose(name, kind, identity_key, evidence):
        if not name:
            return
        candidates = match_candidates(name, identity_key, kind, registry)
        subject = f"{kind}:{slug(name)}"
        for cand in candidates:
            if cand["score"] >= 1.0 or cand.get("auto_merge"):
                # Exact identity-key match. For partners/startups the
                # seed already reconciles these, so they are not
                # queued. For people there is no such path (#366
                # Decision 4): two canonical people sharing a key are
                # not seed-merged, and crawl rows never merge — so the
                # pair must queue as a governed proposal, carrying a
                # basis the merge gate recognises as an identity key.
                if kind != "person" or cand["id"] == subject:
                    continue
                basis = cand["basis"]
                if str(identity_key or "").startswith("linkedin.com/in/"):
                    basis = "identity-key: linkedin-url"
                entries.append(_new_entry(
                    f"merge:{subject}", "merge", subject,
                    identity_key or slug(name),
                    [{"id": cand["id"], "score": cand["score"],
                      "basis": basis}],
                    evidence, cand["score"], run))
                break
            if not (REVIEW_LOW <= cand["score"] <= REVIEW_HIGH):
                continue
            if not merge_is_plausible(subject, cand["id"]):
                continue  # generic-token-only or self match: not a claim
            key = identity_key or slug(name)
            entries.append(_new_entry(
                f"merge:{subject}", "merge", subject, key,
                [{"id": cand["id"], "score": cand["score"],
                  "basis": cand["basis"]}],
                evidence, cand["score"], run))
            break  # one proposal per subject: the best plausible hit

    partners = load_artifact(artifact_dir, "partners").get("candidates", [])
    reviewed_names = set(
        (load_json(Path(data_dir) / "partners-reviewed.json", {}) or {}).keys())
    lead_names = set(load_json(Path(data_dir) / "partner-leads.json", []) or [])
    for row in partners:
        name = (row.get("name") or "").strip()
        if not name or name in reviewed_names or name in lead_names:
            continue
        # A theme/category label is not a partner either (#1254).
        if is_theme_or_category_label(name):
            continue
        propose(name, "partner", normalise_host(row.get("website_candidate")),
                [row.get("source_url")])

    profiles = load_artifact(artifact_dir, "profiles").get("candidates", [])
    research = load_json(Path(data_dir) / "startup-research.json", {}) or {}
    known_startups = {s["name"] for s in research.get("startups", [])}
    for row in profiles:
        if row.get("kind") != "companies":
            continue
        name = strip_status_tag((row.get("name") or "").strip())
        if not name or name in known_startups:
            continue
        # Theme/category pages are not companies (#1254): Madrona's
        # category rows ("Security", "AI & Intelligent Apps") profile
        # other firms, so they must never propose a merge — unlike
        # produce_startup_leads, this loop had no theme guard at all,
        # and the two-token is_theme_label misses a lone "Security".
        if is_theme_or_category_label(name):
            continue
        # The candidate URL is a portfolio page on the partner's site,
        # not the company's own website, so it is not an identity key.
        propose(name, "startup", "",
                [row.get("candidate_url"), row.get("source_url")])

    # Person reconciliation (KG-10): the same LinkedIn URL at two firms
    # is the same person. Group people rows by LinkedIn identity key.
    by_linkedin = defaultdict(list)
    for row in profiles:
        if row.get("kind") != "people":
            continue
        key = linkedin_key(row.get("candidate_url") or "")
        if key:
            by_linkedin[key].append(row)
    for key, rows in sorted(by_linkedin.items()):
        firms = {r.get("partner") for r in rows if r.get("partner")}
        if len(firms) < 2:
            continue
        name = (rows[0].get("name") or "").strip()
        if not name:
            continue
        propose(name, "person", key,
                [r.get("candidate_url") for r in rows])

    # Registry pairs (#366 slice 3): two person entities already in
    # the registry that share a LinkedIn identity key but were never
    # merged — e.g. the same person under two name spellings, one a
    # founder row and one a profile row — surface as a merge proposal.
    # Pairs the seed or a recorded decision already merged are skipped
    # (on current data every shared-key pair is seed-merged, so this
    # produces nothing until a genuinely distinct pair appears).
    merged_pairs = set()
    for merge in registry.get("merges") or []:
        merged_pairs.add((merge.get("from"), merge.get("to")))
        merged_pairs.add((merge.get("to"), merge.get("from")))
    by_key = defaultdict(list)
    for entity_id, entity in (registry.get("entities") or {}).items():
        if entity.get("kind") != "person":
            continue
        key = entity.get("identity_key") or ""
        if key.startswith("linkedin.com/in/"):
            by_key[key].append(entity_id)
    for key, entity_ids in sorted(by_key.items()):
        entity_ids = sorted(entity_ids)
        proposed = False
        for i, from_id in enumerate(entity_ids):
            if proposed:
                break
            for to_id in entity_ids[i + 1:]:
                if (from_id, to_id) in merged_pairs:
                    continue
                from_entity = registry["entities"][from_id]
                to_entity = registry["entities"][to_id]
                if (from_id in (to_entity.get("merged_from") or [])
                        or to_id in (from_entity.get("merged_from") or [])):
                    continue
                # The canonical (unscoped) id wins; the scoped or
                # alphabetically later id is the merge subject.
                winner, loser = (from_id, to_id) \
                    if "--" in to_id or "--" not in from_id \
                    else (to_id, from_id)
                entries.append(_new_entry(
                    f"merge:{loser}", "merge", loser, key,
                    [{"id": winner, "score": 1.0,
                      "basis": "identity-key: linkedin-url"}],
                    ["https://" + key], 1.0, run))
                proposed = True
                break
    return entries


def produce_edges(data_dir, run):
    """Edge entries for graph edges with confidence < 0.50."""
    graph = load_json(Path(data_dir) / "graph.json", None)
    if not graph:
        return []
    entries = []
    for edge in graph.get("edges", []):
        confidence = edge.get("confidence")
        if confidence is None and _edge_scoring is not None:
            confidence = _edge_scoring.score_edge([{
                "type": "secondary", "url": edge.get("source"),
                "reviewed_at": edge.get("last_verified")}])
        if confidence is None:
            continue  # no basis to judge confidence: never guess
        if confidence >= EDGE_LOW_CONFIDENCE:
            continue
        subject = f"{edge.get('from')} -> {edge.get('to')} [{edge.get('kind')}]"
        key = f"{edge.get('from')}|{edge.get('to')}|{edge.get('kind')}"
        entries.append(_new_entry(
            f"edge:{key}", "edge", subject, key, [],
            [edge.get("source")], confidence, run))
    return entries


def _known_investors(data_dir):
    """Investor names Atlas already records, for draft-round matching.

    Built from the graph's partner entities, the reviewed-partner
    registry and the lead/participant names on recorded funding
    rounds. Draft extraction may only ever name an investor from this
    set: a name the corpus does not know cannot be checked against
    anything, so it is left for human research instead of guessed.
    Maps casefolded name -> canonical recorded name.
    """
    names = {}

    def add(raw):
        name = " ".join(str(raw or "").split())
        if name:
            names.setdefault(name.casefold(), name)

    graph = load_json(Path(data_dir) / "graph.json", None) or {}
    for entity in graph.get("entities", []):
        if str(entity.get("id", "")).startswith("partner:"):
            add(entity.get("name"))
    reviewed = load_json(Path(data_dir) / "partners-reviewed.json", None) or {}
    if isinstance(reviewed, dict):
        for name in reviewed:
            add(name)
    elif isinstance(reviewed, list):
        for entry in reviewed:
            if isinstance(entry, dict):
                add(entry.get("name"))
    research = load_json(Path(data_dir) / "startup-research.json", None) or {}
    for startup in research.get("startups", []):
        for round_ in startup.get("funding_rounds", []):
            add(round_.get("lead_investor"))
            for name in round_.get("lead_investors") or []:
                add(name)
            for name in round_.get("participants") or []:
                add(name)
    return names


_LEAD_ANCHOR_RE = re.compile(r"\bled by\b", re.I)
_PARTICIPANT_ANCHOR_RE = re.compile(
    r"\b(?:with participation from|participation from|joined by|backed by"
    r"|investors? (?:including|include)|alongside"
    # #1732: DOSS's syndicate was phrased "co-led by Madrona and Premji
    # Invest, with Greyhound, … as new investors, and continued
    # investment from …" — with no recognised participant anchor the
    # lead window swallowed every participant as a co-lead.
    r"|continued investment from|additional investments? from"
    r"|new investors? (?:including|include))\b"
    r"|,\s+with\s+(?=[^.;]{0,160}?\bas new investors?\b)", re.I)
_ROUND_CONTEXT_RE = re.compile(
    r"\b(?:rais\w+|round|funding|capital|seed|series|pre-seed|investment)\b",
    re.I)
_BOILERPLATE_RE = re.compile(
    r"\b(?:existing investors?|previous (?:round|investors?|backing)"
    r"|prior rounds?|earlier rounds?|long[-\s](?:standing|time) "
    r"(?:investors?|backers?))\b", re.I)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _extract_draft_investors(item, investors):
    """Investors an article names for THIS round, from its own words.

    Conservative by construction. A name is extracted only when it is
    an investor Atlas already records (``investors`` maps casefolded
    name -> canonical name) AND it appears in the window after a
    funding anchor ("led by", "participation from", "joined by",
    "backed by", "investors including") in a sentence about the round;
    each anchor's window ends at the next anchor, so a participant
    named after "participation from" is never misread as a co-lead.
    Sentences flagged as boilerplate ("existing investors include …")
    are skipped entirely, so an about-the-company backer list is never
    mistaken for this round's syndicate. Parenthesised text is blanked
    before matching (#1732): it carries participant bios ("Brian
    Stevens (former CTO, Google Cloud …)") and name expansions
    ("GV (Google Ventures)"), neither of which names a syndicate
    member. A match contained inside a longer match is dropped, so
    recorded aliases of one firm ("Redpoint" inside "Redpoint
    Ventures", "Contrary" inside "Contrary Capital") never queue as
    separate investors. Returns (leads, participants) in article
    order; both empty when nothing qualifies.
    """
    if not investors:
        return [], []
    # Single-word names match only in their exact capitalised form
    # (#1885): case-insensitive matching read the common noun "arm"
    # in "Teachers' Venture Growth, the late-stage venture and growth
    # investment arm of Ontario Teachers' Pension Plan" as the
    # investor Arm, stamping it as a Series D lead the source never
    # named. Proper nouns are capitalised in source prose, so a
    # lowercase single word is grammar, not a firm — the same rule
    # #1441 applies to common-word startup names. Multi-word names
    # stay case-insensitive: a lowercase multi-word phrase is not
    # ordinary prose.
    patterns = [(canonical, re.compile(
        r"(?<!\w)" + re.escape(canonical) + r"(?!\w)",
        0 if len(canonical.split()) == 1 else re.I))
        for canonical in investors.values()]
    texts = [item.get("title") or ""]
    for excerpts in (item.get("evidence") or {}).values():
        for excerpt in excerpts:
            if excerpt.get("text"):
                texts.append(excerpt["text"])
    leads, participants = [], []
    for text in texts:
        for sentence in _SENTENCE_SPLIT_RE.split(text):
            if _BOILERPLATE_RE.search(sentence):
                continue
            if not _ROUND_CONTEXT_RE.search(sentence):
                continue
            anchors = [(m.start(), m.end(), True)
                       for m in _LEAD_ANCHOR_RE.finditer(sentence)]
            anchors += [(m.start(), m.end(), False)
                        for m in _PARTICIPANT_ANCHOR_RE.finditer(sentence)]
            anchors.sort()
            for position, (_, end, is_lead) in enumerate(anchors):
                stop = anchors[position + 1][0] \
                    if position + 1 < len(anchors) else len(sentence)
                window = sentence[end:stop]
                # Blank parentheticals, preserving offsets (#1732).
                while True:
                    blanked = re.sub(
                        r"\([^()]*\)",
                        lambda m: " " * len(m.group(0)), window)
                    if blanked == window:
                        break
                    window = blanked
                matches = []
                for canonical, pattern in patterns:
                    match = pattern.search(window)
                    if match:
                        matches.append((match.start(), match.end(),
                                        canonical))
                # Drop aliases contained in a longer match (#1732).
                named = sorted(
                    ((start, canonical)
                     for start, stop_, canonical in matches
                     if not any(other_start <= start
                                and stop_ <= other_stop
                                and (other_stop - other_start)
                                > (stop_ - start)
                                for other_start, other_stop, _ in matches)),
                    key=lambda pair: pair[0])
                for _, canonical in named:
                    target = leads if is_lead else participants
                    if canonical not in leads \
                            and canonical not in participants:
                        target.append(canonical)
    participants = [name for name in participants if name not in leads]
    return leads, participants


def _article_texts(item):
    """The article's own words: title plus every evidence excerpt."""
    texts = [item.get("title") or ""]
    for excerpts in (item.get("evidence") or {}).values():
        for excerpt in excerpts:
            if excerpt.get("text"):
                texts.append(excerpt["text"])
    return texts


def _article_names_subject(item):
    """True when the article itself names the attributed startup (#1000).

    The crawl's attribution is a claim, not evidence: the MGA Thermal
    draft was built from a Startup Daily article about Refilled that
    never mentions MGA Thermal. A draft round is only queued when the
    company name appears in the article's title or evidence excerpts,
    so a round can never be stamped onto a company the source does
    not name.
    """
    name = (item.get("startup") or "").strip()
    if not name:
        return False
    # Common-word names (#1441) count only in exact capitalised
    # brand form: lowercase "around" in prose is grammar, not the
    # startup Around.
    flags = 0 if is_common_word_name(name) else re.I
    pattern = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", flags)
    return any(pattern.search(text) for text in _article_texts(item))


def common_word_without_exact_naming(item):
    """True for a common-word fact item the article does not name (#1441).

    Queue-side defence for artifacts crawled before the crawl-side
    guard: a fact for "Around" / "Away" / ... may only be queued
    from its own newsroom, or when the article names it in exact
    capitalised brand form (``_article_names_subject``).
    """
    return is_common_word_name(item.get("startup")) \
        and item.get("attribution") != "source-newsroom" \
        and not _article_names_subject(item)


def source_mismatch_without_title_naming(item):
    """True when a company newsroom's article is stamped on another firm.

    News sources are company newsrooms/blogs (#1729): Cypress's own
    blog announcing its Series A was attributed to a tracked startup
    named "Agent" because that word was the only tracked name in the
    evidence excerpts. When the source names a different company than
    the attributed startup, the title itself must name the startup —
    a body-text mention is not attribution evidence. Items without a
    source name (older artifacts, trade press) are unaffected.
    """
    source = (item.get("source_name") or "").strip()
    startup = (item.get("startup") or "").strip()
    if not source or not startup:
        return False
    if item.get("attribution") == "source-newsroom":
        return False
    if slug(source) == slug(startup):
        return False
    title = item.get("title") or ""
    return not re.search(r"(?<!\w)" + re.escape(startup) + r"(?!\w)",
                         title, re.I)


def _title_lead_window(title):
    """Text the headline itself puts after "led by", or None.

    The window ends at the next funding anchor or sentence end, the
    same convention ``_extract_draft_investors`` uses for windows.
    """
    match = _LEAD_ANCHOR_RE.search(title or "")
    if not match:
        return None
    rest = title[match.end():]
    stops = [m.start() for m in _PARTICIPANT_ANCHOR_RE.finditer(rest)]
    stops += [m.start() for m in _LEAD_ANCHOR_RE.finditer(rest)]
    if stops:
        rest = rest[:min(stops)]
    return rest


def _reported_publication_day(item):
    """Accept a real date, never the fetch time or conflicted markup."""
    if item.get("publication_date_state") not in (None, "reported"):
        return None
    hint = item.get("published_hint")
    if not isinstance(hint, str):
        return None
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:T.+)?", hint.strip())
    if match:
        try:
            if len(hint.strip()) > 10:
                datetime.fromisoformat(hint.strip().replace("Z", "+00:00"))
            return calendar_date.fromisoformat(match.group(1)).isoformat()
        except ValueError:
            pass
    return None


_MONTH_NUMBERS = {name: number for number, name in enumerate(
    "january february march april may june july august september "
    "october november december".split(), start=1)}
_MONTH_NUMBERS.update({name[:3]: number
                       for name, number in list(_MONTH_NUMBERS.items())})
_MONTH_NAME = (r"(?:January|February|March|April|May|June|July|August|"
               r"September|October|November|December|Jan|Feb|Mar|Apr|Jun|"
               r"Jul|Aug|Sep|Oct|Nov|Dec)\.?")
_DATELINE_RE = re.compile(
    r"(?:(?P<month_first>" + _MONTH_NAME + r")\s+(?P<day_first>\d{1,2}),?\s+"
    r"(?P<year_first>\d{4})"
    r"|(?P<day_second>\d{1,2})\s+(?P<month_second>" + _MONTH_NAME + r"),?\s+"
    r"(?P<year_second>\d{4}))"
    # A wire dateline is set off from the release body: "/PRNewswire/ --",
    # "– Helsinki –", "—" or a full stop after the date.
    r"(?=\s*(?:/[^/]{0,40}/)?\s*(?:--|—|–|-|\.))", re.I)
_DATELINE_VERB_RE = re.compile(
    r"\b(?:today announced|announced|announces|has closed|closed|"
    r"raised|raises|secured|secures)\b", re.I)


def _article_dateline(item, stage=None, mention_text=None):
    """Announcement date stated in the article's own lead, or None.

    Page markup dates are republication timestamps as often as
    announcement dates (#1732: CX2's newsroom page carries a Nov 2025
    publish date for a round announced in May 2025), and many issuers
    state the date only in the wire dateline ("SAN MATEO, Calif.,
    June 27, 2023 /PRNewswire/ -- Cyera today announced …", "24
    September, 2024 – Helsinki – Distance Technologies today
    announced …"), which markup-only extraction missed entirely. A
    dateline is accepted only near the start of an evidence excerpt
    that names the startup, carries an announcement verb just after
    the date, and names this round's stage (or the amount mention) —
    so a retrospective mention of an earlier round cannot restamp
    this draft. Conflicting datelines yield None.
    """
    name = (item.get("startup") or "").strip()
    if not name:
        return None
    name_re = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I)
    days = set()
    for excerpts in (item.get("evidence") or {}).values():
        for excerpt in excerpts:
            text = excerpt.get("text") or ""
            if not name_re.search(text):
                continue
            if stage:
                if not re.search(r"(?<!\w)" + re.escape(stage) + r"(?!\w)",
                                 text, re.I):
                    continue
            elif mention_text and mention_text not in text:
                continue
            for match in _DATELINE_RE.finditer(text[:200]):
                if not _DATELINE_VERB_RE.search(
                        text[match.end():match.end() + 220]):
                    continue
                month = (match.group("month_first")
                         or match.group("month_second"))
                day = (match.group("day_first")
                       or match.group("day_second"))
                year = (match.group("year_first")
                        or match.group("year_second"))
                try:
                    days.add(calendar_date(
                        int(year),
                        _MONTH_NUMBERS[month.strip().rstrip(".").lower()],
                        int(day)).isoformat())
                except (ValueError, KeyError):
                    continue
    return next(iter(days)) if len(days) == 1 else None


def _draft_date(item, stage=None, mention_text=None):
    """(date, date_basis): the article dateline wins over page markup.

    The dateline is the announcement date the issuer states; markup
    ``article:published_time`` is a page timestamp that a newsroom
    migration silently rewrites (#1732). Markup remains the fallback
    when the article states no dateline.
    """
    dateline = _article_dateline(item, stage, mention_text)
    if dateline:
        return dateline, "article-dateline"
    date = _reported_publication_day(item)
    return date, "article-publication" if date else None


# Bare "$" resolved from the firm's HQ country (docs/CURRENCY.md):
# only countries whose dollar is unambiguous in context. Mirrors
# scripts/currency.py BARE_DOLLAR_COUNTRIES, keyed by the country
# names startup-research.json records in ``hq_country``.
_BARE_DOLLAR_HQ = {
    "australia": "AUD", "au": "AUD",
    "new zealand": "NZD", "nz": "NZD",
    "singapore": "SGD", "sg": "SGD",
    "canada": "CAD", "ca": "CAD",
    "united states": "USD", "united states of america": "USD",
    "usa": "USD", "us": "USD",
}
_BARE_DOLLAR_MENTION_RE = re.compile(
    r"^\s*(?:~|about|around|over|up to)?\s*\$\s*\d", re.I)


def _hq_countries(data_dir):
    """Recorded HQ country by startup name (casefolded)."""
    research = load_json(Path(data_dir) / "startup-research.json", None) or {}
    return {(startup.get("name") or "").casefold(): startup.get("hq_country")
            for startup in research.get("startups", [])
            if startup.get("name") and startup.get("hq_country")}


_EXPLICIT_MARKER_CURRENCIES = {
    "A$": "AUD", "AU$": "AUD", "US$": "USD", "USD$": "USD",
    "S$": "SGD", "SG$": "SGD", "NZ$": "NZD", "C$": "CAD",
    "CA$": "CAD", "HK$": "HKD", "€": "EUR", "£": "GBP",
}
_EXPLICIT_CODE = r"(?:USD|AUD|EUR|GBP|JPY|SGD|CAD|NZD|HKD|CNY|INR)"
_AMOUNT_MAGNITUDES = {
    "k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6,
    "b": 1e9, "bn": 1e9, "billion": 1e9,
}
_AMOUNT_CORE = (r"(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
                r"(?P<mag>thousand|million|billion|mn|bn|[kmb])?")


def _candidate_amount_value(match):
    value = float(match.group("num").replace(",", ""))
    mag = match.group("mag")
    if mag:
        value *= _AMOUNT_MAGNITUDES[mag.lower()]
    return value


def _explicit_currency_for_value(item, value):
    """Explicit currency the article itself states for this amount (#1885).

    The draft amount is chosen because its mention appears in the
    title, but titles often carry a bare "$" while the article body
    states the currency explicitly for the same figure — Fluency's
    headline "$1.5 million" against its own "raised A$1.5 million",
    Fleet Space's "$26.4M (USD)" against an Australia-HQ assumption
    of AUD. Every text the crawl kept for the item (title, evidence
    excerpts, mention strings and their contexts) is searched for an
    explicit marker, trailing code (bare or parenthesised) or leading
    code bound to the same amount value. One distinct currency wins;
    conflicting explicit statements yield None, so nothing is guessed.
    """
    if type(value) not in (int, float) or not value:
        return None
    texts = [item.get("title") or ""]
    for mention in item.get("amount_mentions", []):
        texts.append(mention.get("mention") or "")
        texts.append(mention.get("context") or "")
    for excerpts in (item.get("evidence") or {}).values():
        for excerpt in excerpts:
            if excerpt.get("text"):
                texts.append(excerpt["text"])
    marker_re = re.compile(
        r"(?P<marker>A\$|AU\$|US\$|USD\$|S\$|SG\$|NZ\$|C\$|CA\$|HK\$"
        r"|[€£])\s*" + _AMOUNT_CORE, re.I)
    trailing_re = re.compile(
        r"\$\s*" + _AMOUNT_CORE +
        r"\s*(?:\(\s*(?P<paren>" + _EXPLICIT_CODE + r")\s*\)"
        r"|\b(?P<plain>" + _EXPLICIT_CODE + r")\b)", re.I)
    leading_re = re.compile(
        r"\b(?P<code>" + _EXPLICIT_CODE + r")\s*\$?\s*" + _AMOUNT_CORE,
        re.I)
    found = set()
    for text in texts:
        if not text:
            continue
        for match in marker_re.finditer(text):
            if _candidate_amount_value(match) == value:
                found.add(_EXPLICIT_MARKER_CURRENCIES[
                    match.group("marker").upper()])
        for match in trailing_re.finditer(text):
            if _candidate_amount_value(match) == value:
                found.add((match.group("paren")
                           or match.group("plain")).upper())
        for match in leading_re.finditer(text):
            if _candidate_amount_value(match) == value:
                found.add(match.group("code").upper())
    return next(iter(found)) if len(found) == 1 else None


def _draft_currency(mention_text, normalised, hq_country=None,
                    explicit_currency=None):
    """(currency, currency_basis) for a draft amount (#1732).

    An explicit marker's currency stands as parsed. A bare "$" — which
    the crawl leaves ambiguous because it does not know the firm's HQ
    country — is resolved here from the recorded HQ country per
    docs/CURRENCY.md, with the assumption written on the draft; when
    the HQ country cannot resolve it the draft says so explicitly
    instead of carrying a silent null. An explicit currency the
    article states for the same amount anywhere in its text (#1885,
    ``explicit_currency``) overrides any HQ-country assumption: the
    source's own words outrank the firm's headquarters.
    """
    normalised = normalised or {}
    currency = normalised.get("currency")
    if explicit_currency and (not currency
                              or normalised.get("assumption")):
        return explicit_currency, None
    if currency:
        assumption = normalised.get("assumption")
        return currency, f"assumed: {assumption}" if assumption else None
    if not _BARE_DOLLAR_MENTION_RE.match(mention_text or ""):
        return None, None
    code = _BARE_DOLLAR_HQ.get((hq_country or "").strip().casefold())
    if code:
        return code, (f"bare $ read as {code} from {hq_country} "
                      f"HQ context (assumed)")
    if hq_country:
        return None, (f"bare $ ambiguous: {hq_country} HQ context "
                      f"does not resolve it")
    return None, "bare $ ambiguous: no HQ-country context recorded"


def _is_split_growth_total(item, headline):
    """Keep an issuer's reconciled package headline out of the round lane.

    Match the issuer's explicit breakdown, not mentions of a lender or an
    independent deal elsewhere on the page. The source and amounts remain in
    the raw news artifact for review; never generate tranche facts here.
    """
    name, url = item.get("startup"), item.get("url")
    if not name or not url or item.get("attribution") != "source-newsroom":
        return False
    total = re.escape(headline["mention"])
    title = item.get("title") or ""
    if STAGE_RE.search(title) or not re.match(
            rf"^{re.escape(name)} raises {total} in growth funding\b", title, re.I):
        return False
    # Use only exact positive amounts bearing the same written dollar marker
    # and parsed currency as the headline (including bare, ambiguous "$").
    marker = re.match(r"^(?:US\$|AU\$|A\$|\$)", headline["mention"], re.I)
    if not marker:
        return False
    amounts = []
    for position, mention in enumerate(item.get("amount_mentions", [])):
        raw, norm = mention.get("mention") or "", mention.get("normalised") or {}
        value = norm.get("value")
        if (mention.get("source") == url
                and re.match(re.escape(marker[0]) + r"\s*\d", raw, re.I)
                and norm.get("currency") == headline["currency"]
                and not norm.get("qualifier") and not norm.get("assumption")
                and type(value) in (float, int) and 0 < value < headline["value"]):
            amounts.append((position, raw, value, mention.get("context") or ""))
    for position, equity_raw, equity, equity_context in amounts:
        lead = (
            rf"^{re.escape(name)}(?: — , [^,]{{1,80}},)? today announced it has "
            rf"successfully closed {total} in growth funding\. The funding round "
            rf"was made up of {re.escape(equity_raw)} of equity led by\s*$"
        )
        if not re.match(lead, name + " — " + equity_context, re.I):
            continue
        if not any(re.match(lead, quote["text"], re.I)
                   for quotes in (item.get("evidence") or {}).values()
                   for quote in quotes if quote.get("source") == url and quote.get("text")):
            continue
        if any(next_position == position + 1 and equity + financing == headline["value"]
               and re.fullmatch(rf"and {re.escape(raw)} of growth financing from", context, re.I)
               for next_position, raw, financing, context in amounts):
            return True
    return False


def _is_fundraise_target(title, money):
    """An amount governed by an explicit target or ceiling is not proceeds."""
    positions = list(re.finditer(re.escape(money), title))
    if not positions:
        return False
    # The same literal can describe a target and an actual close in one
    # headline. A mention alone cannot tell which occurrence was extracted.
    return any(re.search(
        r"\b(?:targeting|(?:with )?(?:a |an )?(?:fundraising )?target of|"
        r"(?:a |an )?(?:maximum|ceiling) of|up to)\s+"
        r"(?:(?:CAD|USD|AUD|NZD|GBP|EUR|HKD|SGD)\s*)?$", title[:match.start()], re.I)
        for match in positions)


def _draft_round(item, investors=None, hq_country=None):
    """Draft funding round from a news item, or None when not a round.

    Requires a funding signal in the title and an amount mention that
    appears in the title (so valuations and product prices are skipped).
    Also requires the article to name the attributed startup itself
    (``_article_names_subject``, #1000).
    When ``investors`` (the recorded-investor registry) is supplied,
    investors the article itself names for the round are added as
    crawl-extracted, unverified candidates — see
    ``_extract_draft_investors`` for the conservative rules.
    """
    title = item.get("title") or ""
    if not FUNDING_TITLE_RE.search(title):
        return None
    if not _article_names_subject(item):
        return None
    amount = None
    for mention in item.get("amount_mentions", []):
        text = mention.get("mention") or ""
        normalised = mention.get("normalised") or {}
        value = normalised.get("value")
        # Floor (#1729): a sub-$1,000 "round" is an unscaled figure
        # ("$140 Mn" read as 140) or a price, never a funding round.
        if type(value) not in (int, float) or not (1000 <= value < float("inf")) or not text or text not in title:
            continue
        before = title.lower().split(text.lower(), 1)[0]
        if ("valuation" in before[-30:] or _value_event_for_mention(title, text)
                or _is_fundraise_target(title, text)):
            continue
        amount = {"value": value, "currency": normalised.get("currency"),
                  "mention": text}
        if (not normalised.get("qualifier") and not normalised.get("assumption")
                and _is_split_growth_total(item, amount)):
            return None
        # Resolve a bare "$" only after the split-total check, which
        # compares normalised currencies as the crawl parsed them.
        amount["currency"], amount["currency_basis"] = _draft_currency(
            text, normalised, hq_country,
            _explicit_currency_for_value(item, value))
        break
    if amount is None:
        return None
    stage_match = STAGE_RE.search(title)
    stage = stage_match.group(1) if stage_match else None
    if stage:
        stage = stage.lower().replace("series ", "Series ").title() \
            if stage.lower().startswith("series") else stage.title()
        stage = {"Pre-Seed": "Pre-Seed", "Seed": "Seed",
                 "Bridge": "Bridge"}.get(stage, stage)
    date, date_basis = _draft_date(item, stage, amount["mention"])
    draft = {
        "startup": item.get("startup") or "",
        "amount": amount["value"],
        "currency": amount["currency"],
        "stage": stage,
        "date": date,
        "date_basis": date_basis,
        "source_url": item.get("url") or "",
    }
    if amount.get("currency_basis"):
        draft["currency_basis"] = amount["currency_basis"]
    if investors:
        leads, participants = _extract_draft_investors(item, investors)
        # Headline check (#1000): when the title itself names the lead
        # ("… led by Goldman Sachs"), an extracted lead the headline
        # does not name is contradicted by the article's own headline
        # — the Aidoc draft named "Foundation" while its headline
        # named Goldman Sachs, and its participants were wrong too.
        # A contradiction discredits the whole extraction for this
        # item, so no investor fields are stamped; the round itself
        # still queues for human research.
        window = _title_lead_window(title)
        if window is not None and leads and not any(
                re.search(r"(?<!\w)" + re.escape(lead) + r"(?!\w)",
                          window, re.I)
                for lead in leads):
            leads, participants = [], []
        if leads or participants:
            draft["lead_investor"] = leads[0] if leads else None
            if len(leads) > 1:
                draft["lead_investors"] = leads
            draft["participants"] = participants
            draft["investors_source"] = "crawl-extracted (unverified)"
    return draft


def _dated_issuer_round(item, sources):
    """Human-review fallback when an approved issuer omits price from its headline."""
    title, name = item.get("title") or "", item.get("startup") or ""
    day = _reported_publication_day(item)
    source = sources.get(item.get("source_id"))
    if not day or item.get("publication_date_state") != "reported" or not (
            source and name and source.get("name") == name
            and item.get("attribution") == "source-newsroom"):
        return None
    url = item.get("url") or ""
    try:
        article, newsroom = urlparse(url), urlparse(source.get("url") or "")
        if article.scheme != "https" or not article.hostname or (
                article.netloc.lower() != newsroom.netloc.lower()):
            return None
    except ValueError:
        return None

    stages = list(STAGE_RE.finditer(title))
    if len(stages) != 1 or not stages[0].group(1).lower().startswith("series "):
        return None
    stage = stages[0].group(1)
    issuer = re.escape(name)
    if not re.match(
            rf"^{issuer}\s+(?:raises|raised|closes|closed|secures|secured|announces|announced)"
            rf"\s+(?:its\s+)?{re.escape(stage)}\b", title, re.I):
        return None
    if re.search(r"[$€£¥]|\b(?:extension|tranche|valuation|secondary|debt|total|cumulative)\b",
                 title, re.I):
        return None

    date = calendar_date.fromisoformat(day)
    # English spellings on the release, independent of the worker locale.
    month = ("January February March April May June July August September October "
             "November December").split()[date.month - 1]
    written_date = rf"(?:0?{date.day} {month} {date.year}|{month} 0?{date.day},? {date.year})"
    lead = (rf"^\s*(?:[A-Za-z][A-Za-z .,-]{{0,55}},\s*)?{written_date}\s*[.\u2013\u2014:-]\s*"
            rf"{issuer}\s+(?:today\s+)?announced\s+(?:the close of\s+)?(?:an?\s+)?")
    excerpts = [quote["text"] for quotes in (item.get("evidence") or {}).values()
                for quote in quotes if quote.get("source") == url and quote.get("text")]
    matches = set()
    for mention in item.get("amount_mentions", []):
        raw, norm = mention.get("mention"), mention.get("normalised") or {}
        value = norm.get("value")
        if (not raw or mention.get("source") != url or norm.get("qualifier")
                or type(value) not in (int, float) or not 0 < value < float("inf")):
            continue
        pattern = (rf"{lead}{re.escape(raw)}\s+{re.escape(stage)}\s+"
                   r"(?:equity\s+)?(?:funding|financing)\s+round"
                   r"(?=\s*(?:[.,;]|$|led by\b|with participation from\b))")
        if any(re.match(pattern, quote, re.I) for quote in excerpts):
            matches.add((value, None if norm.get("assumption") else norm.get("currency")))
    if len(matches) != 1:
        return None
    amount, currency = next(iter(matches))
    return {
        "startup": name, "amount": amount, "currency": currency,
        "stage": stage.title(), "date": day, "date_basis": "article-publication",
        "source_url": url, "amount_basis": "dated-issuer-lead",
    }


def _reviewed_rounds_by_company(data_dir):
    """Exact catalogue evidence, not a stale crawler's already-recorded flag."""
    rows = load_json(Path(data_dir) / "startup-research.json", {}) or {}
    rounds = {}
    for row in rows.get("startups", []):
        rounds.setdefault(row["name"], []).extend(row.get("funding_rounds") or [])
    return rounds


def _repeats_reviewed_series(draft, recorded):
    """Drop only a dated, exact-article repeat of a reviewed priced series.

    An unstated headline currency adds no contradiction. A changed price,
    day, stage, currency, article, or newly named investor stays reviewable.
    Never use an event date as an announcement date.
    """
    stage, day, source = draft["stage"], draft["date"], draft["source_url"]
    if not (stage and re.fullmatch(r"Series [A-Z]", stage) and day and source):
        return False
    names = set(draft.get("lead_investors") or []) | set(draft.get("participants") or [])
    if draft.get("lead_investor"):
        names.add(draft["lead_investor"])
    for row in recorded.get(draft["startup"], []):
        if not (row.get("source") == source and row.get("stage") == stage
                and row.get("announced_on") == day and row.get("amount") == draft["amount"]
                and row.get("currency")
                and draft["currency"] in (None, row["currency"])):
            continue
        known = set(row.get("lead_investors") or []) | set(row.get("participants") or [])
        if row.get("lead_investor"):
            known.add(row["lead_investor"])
        if names <= known:
            return True
    return False


def produce_facts(artifact_dir, data_dir, run):
    """Fact entries: draft funding rounds from news items.

    Items the crawl could not attribute to a tracked startup
    (``startup`` empty) never become drafts: a round without a company
    is not a fact, and stamping the publication as the subject was the
    F6 defect. Unattributed items stay in the crawl artifact, with the
    publication recorded as their source, for human triage.
    """
    news = load_artifact(artifact_dir, "news").get("candidates", [])
    investors = _known_investors(data_dir)
    hq_countries = _hq_countries(data_dir)
    registry = load_json(Path(data_dir) / "startup-news-sources.json", {}) or {}
    sources = {source["id"]: source for source in registry.get("sources", [])}
    recorded = _reviewed_rounds_by_company(data_dir)
    entries = []
    for item in news:
        if not item.get("startup"):
            continue
        # Queue-side defence for numeric names (#1254): only the
        # company's own newsroom may attribute a fact to it. Same
        # for common-word names (#1441) the article does not name
        # in exact capitalised brand form.
        if numeric_name_without_newsroom(item) \
                or common_word_without_exact_naming(item) \
                or source_mismatch_without_title_naming(item):
            continue
        draft = _draft_round(
            item, investors,
            hq_countries.get((item.get("startup") or "").casefold()))
        if draft is None:
            draft = _dated_issuer_round(item, sources)
        if draft is None or _repeats_reviewed_series(draft, recorded):
            continue
        confidence = 0.55 if draft["stage"] else 0.40
        if draft.get("amount_basis") == "dated-issuer-lead":
            confidence = 0.50
        key = f"{slug(draft['startup'])}:{slug(draft['stage'] or 'unknown')}" \
              f":{int(draft['amount'])}"
        entry = _new_entry(
            f"fact:{key}", "fact", f"startup:{slug(draft['startup'])}", key,
            [], [draft["source_url"], item.get("discovered_from")],
            confidence, run)
        entry["draft_round"] = draft
        entries.append(entry)
    return entries


def _signal_tail(text, window):
    """Title text after the last amount token, within ``window`` chars.

    Signal words describe the amount they sit next to, so when another
    figure intervenes ("raises $200 million at a $2 billion valuation")
    the words belong to that later figure, not to the mention being
    classified. Cutting the look-back at the last digit or ``$`` keeps
    each mention's signals its own.
    """
    return re.sub(r"^.*[\d$]", "", text[-window:], flags=re.S)


def _value_event_for_mention(title, mention_text):
    """Classify one title amount mention as a value event, or None.

    Returns ``(event, approximate)`` where ``event`` is one of
    ``latest_value``'s basis strings (``listed_market_cap``,
    ``secondary_sale``, ``last_round_post_money``,
    ``announced_valuation``). Title-only discipline, mirroring
    ``_draft_round``: the mention text must appear in the title, and
    the signal words must sit in the title around it.
    """
    position = title.find(mention_text)
    if position < 0:
        return None
    before = title[:position]
    after = title[position + len(mention_text):
                  position + len(mention_text) + 30]
    lowered = title.lower()
    before_tail = _signal_tail(before, 40).lower()
    after_lower = after.lower()
    after_basis = AFTER_VALUE_RE.match(after_lower)
    valuation_at = after_lower.find("valuation")
    after_signal = valuation_at >= 0 and not re.search(
        r"[\d$]", after_lower[:valuation_at])
    valuation_signal = (
        "valuation" in before_tail or "valued at" in before_tail
        or "valuing" in before_tail or after_signal)
    # Round size is not a valuation (#1729): "$300M Series D at a
    # valuation of $3B" / "valuation triples as X raises $300M" — an
    # amount the title itself binds to a stage/funding noun, or to a
    # raise verb, is the round's size even when a valuation signal
    # for a different figure sits nearby. Only a valuation word
    # directly after the amount ("$3B valuation") overrides this.
    if valuation_signal and not after_basis:
        if re.match(r"\s*(?:in\s+)?(?:series\s+[a-z]\b|pre-seed\b|"
                    r"seed\b|funding\b|financing\b|investment\b|"
                    r"round\b)", after_lower):
            return None
        if re.search(r"\b(?:raises?|raised|secures?|secured|closes?|"
                     r"closed|lands?|bags?)\s+(?:an?\s+)?$",
                     before_tail):
            return None
    cap_tail = _signal_tail(before, 60).lower()
    if "market cap" in cap_tail or "market capitalisation" in cap_tail \
            or "market capitalization" in cap_tail:
        event = "listed_market_cap"
    elif "secondary" in lowered and valuation_signal:
        event = "secondary_sale"
    elif valuation_signal:
        # A stage identifies the round, not the price basis. Read the
        # qualifier only beside this amount, not from another clause.
        before_clause = re.split(r"[;:.!?]", before_tail)[-1]
        qualifiers = set(PRICE_BASIS_RE.findall(before_clause))
        if after_basis and after_basis.group(1):
            qualifiers.add(after_basis.group(1))
        if "pre" in qualifiers:
            return None  # Not a comparable headline observation.
        event = ("last_round_post_money" if "post" in qualifiers
                 else "announced_valuation")
    else:
        return None
    approximate = bool(APPROX_RE.search(before[-25:]))
    return event, approximate


def _recorded_value_events(data_dir):
    """Gated value events already in the evidence stores, by startup id.

    Built through ``latest_value``'s own views (``private_events`` /
    ``market_caps``) so dedup can never disagree with the derivation
    that would consume an approved fact. Returns {} when the module or
    the stores are unavailable — dedup then relies on the queue alone.
    """
    if _latest_value is None:
        return {}
    data_dir = Path(data_dir)
    research = load_json(data_dir / "startup-research.json", {}) or {}
    evidence = load_json(data_dir / "treemap-evidence.json", {}) or {}
    rounds_by_id = {}
    for startup in research.get("startups", []):
        rounds_by_id[_latest_value.startup_id_for(startup["name"])] = \
            startup.get("funding_rounds", [])
    startup_ids = set(rounds_by_id)
    for record in (evidence.get("private_valuations") or []) + \
            (evidence.get("market_caps") or []):
        if isinstance(record, dict) and record.get("startup_id"):
            startup_ids.add(record["startup_id"])
    recorded = {}
    for startup_id in sorted(startup_ids):
        private = _latest_value.private_events(
            rounds_by_id.get(startup_id, []),
            [r for r in evidence.get("private_valuations") or []
             if r.get("startup_id") == startup_id])
        caps = _latest_value.market_caps(
            [r for r in evidence.get("market_caps") or []
             if r.get("startup_id") == startup_id])
        recorded[startup_id] = {"private": private, "caps": caps}
    return recorded


def _already_recorded(events, event, amount, currency, date, source,
                      *, stage=None):
    """True when the evidence stores already hold this figure.

    A match needs the same amount — within 1%, because headlines round
    ("$5.71 billion" for a recorded 5,711,863,282.64) — and the same
    year-month (when both dates are known); currency must agree
    whenever both sides state one. A crawl headline's currency is
    often unstated (bare ``$``). Without a publication date, only
    the exact source of an immutable round valuation can establish a
    repeat. A rolling market-cap page can reuse its URL every day.
    """
    if not events:
        return False
    pool = events["caps"] if event == "listed_market_cap" \
        else events["private"]
    for record in pool:
        if abs(record["amount"] - amount) > 0.01 * max(
                record["amount"], amount):
            continue
        if currency and record.get("currency") \
                and currency != record["currency"]:
            continue
        recorded_date = record.get("date") or record.get("observed_on")
        if date and recorded_date:
            if date[:7] != recorded_date[:7]:
                continue
        elif (event not in {"last_round_post_money", "announced_valuation"}
              or not stage
              or record.get("basis") not in {
                  "last_round_post_money", "announced_valuation"}
              or not source or record.get("source") != source):
            continue
        return True
    return False


def _draft_value(item, mention, event, approximate, hq_country=None):
    """Draft valuation/listing fact from a news item and one mention."""
    title = item.get("title") or ""
    normalised = mention.get("normalised") or {}
    stage_match = STAGE_RE.search(title)
    stage = None
    if stage_match and event != "listed_market_cap":
        stage = stage_match.group(1)
        stage = stage.lower().replace("series ", "Series ").title() \
            if stage.lower().startswith("series") else stage.title()
        stage = {"Pre-Seed": "Pre-Seed", "Seed": "Seed",
                 "Bridge": "Bridge"}.get(stage, stage)
    exchange = ticker = None
    if event == "listed_market_cap":
        ticker_match = TICKER_RE.search(title)
        if ticker_match:
            exchange = {"NASDAQ": "Nasdaq"}.get(
                ticker_match.group(1), ticker_match.group(1))
            ticker = ticker_match.group(2)
    date, date_basis = _draft_date(item, stage, mention.get("mention"))
    currency, currency_basis = _draft_currency(
        mention.get("mention"), normalised, hq_country,
        _explicit_currency_for_value(item, normalised.get("value")))
    draft = {
        "startup": item.get("startup") or "",
        "amount": normalised.get("value"),
        "currency": currency,
        "date": date,
        "date_basis": date_basis,
        "event": event,
        "stage": stage,
        "exchange": exchange,
        "ticker": ticker,
        "approximate": approximate,
        "source_url": item.get("url") or "",
    }
    if currency_basis:
        draft["currency_basis"] = currency_basis
    return draft


def produce_value_facts(artifact_dir, data_dir, run):
    """Fact entries: draft valuation/listing facts from news items (#414d).

    The continuous counterpart of the one-off 414c backfill: every
    crawl's news artifact is scanned for the valuation, secondary-sale
    and market-cap figures ``_draft_round`` deliberately skips, and
    each genuinely new one becomes a pending ``fact`` entry carrying a
    ``draft_value`` payload. Facts the evidence stores already hold are
    skipped (see ``_recorded_value_events``); queue-level dedup is
    ``add_entry``'s, as for every producer.
    """
    news = load_artifact(artifact_dir, "news").get("candidates", [])
    recorded = _recorded_value_events(data_dir)
    hq_countries = _hq_countries(data_dir)
    entries = []
    for item in news:
        title = item.get("title") or ""
        if not title:
            continue
        if not item.get("startup"):
            # Unattributed (F6): a valuation cannot be recorded against
            # an unknown company either.
            continue
        # Queue-side defence for numeric names (#1254): only the
        # company's own newsroom may attribute a fact to it. Same
        # for common-word names (#1441) the article does not name
        # in exact capitalised brand form.
        if numeric_name_without_newsroom(item) \
                or common_word_without_exact_naming(item) \
                or source_mismatch_without_title_naming(item):
            continue
        seen = set()
        for mention in item.get("amount_mentions", []):
            text = mention.get("mention") or ""
            normalised = mention.get("normalised") or {}
            if normalised.get("value") is None or not text:
                continue
            if type(normalised["value"]) not in (int, float) or not (1000 <= normalised["value"] < float("inf")):
                continue  # unscaled figure / price, not a valuation (#1729)
            classified = _value_event_for_mention(title, text)
            if classified is None:
                continue
            event, approximate = classified
            draft = _draft_value(
                item, mention, event, approximate,
                hq_countries.get((item.get("startup") or "").casefold()))
            dedup_key = (draft["startup"], event,
                         int(round(draft["amount"])))
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            startup_id = _latest_value.startup_id_for(draft["startup"]) \
                if _latest_value is not None \
                else f"startup:{slug(draft['startup'])}"
            if _already_recorded(recorded.get(startup_id), event,
                                 draft["amount"], draft["currency"],
                                 draft["date"], draft["source_url"],
                                 stage=draft["stage"]):
                continue
            month = draft["date"][:7] if draft["date"] else "undated"
            key = f"{slug(draft['startup'])}:value:{slug(event)}" \
                  f":{int(round(draft['amount']))}:{month}"
            entry = _new_entry(
                f"fact:{key}", "fact", f"startup:{slug(draft['startup'])}",
                key, [], [draft["source_url"], item.get("discovered_from")],
                VALUE_CONFIDENCE, run)
            entry["draft_value"] = draft
            entries.append(entry)
    return entries


def _candidate_identity(url):
    """Identity key from a candidate profile URL's last path segment.

    The segment's words with generic name tokens and trailing numeric
    tokens removed, or None when the URL has no usable segment. Variant
    slugs for one company (``foo`` vs ``foo-labs``) collapse to one
    identity; a genuinely different slug (``alloy`` vs ``alloy-index``)
    stays distinct (#487).
    """
    if not url or not isinstance(url, str):
        return None
    try:
        segments = [s for s in urlparse(url).path.split("/") if s]
    except ValueError:
        return None
    if not segments:
        return None
    words = re.findall(r"[a-z0-9]+", unquote(segments[-1]).casefold())
    while words and words[-1].isdigit():
        words.pop()
    words = [w for w in words if w not in GENERIC_NAME_TOKENS]
    return "-".join(words) or None


def _company_website(row):
    """A row's explicit company website, or "" when it is not one.

    ``candidate_url`` is the partner's portfolio/profile page for the
    company — evidence, never the company's own website (#641: run-49
    leads published the VC portfolio URL as each company's website).
    Only an explicit ``website`` field counts, and only when its host
    differs from the mentioning page's hosts, so a profile URL can
    never be re-labelled as the company website.
    """
    website = row.get("website")
    if not website or not isinstance(website, str):
        return ""
    try:
        # Harvesters also emit bare domains ("capimoney.com", #1385);
        # urlparse only finds a host once a scheme is present.
        host = urlparse(website if "://" in website
                        else "//" + website.strip()).hostname
        other_hosts = {urlparse(row.get(field) or "").hostname
                       for field in ("candidate_url", "source_url")}
    except ValueError:
        return ""
    if not host or host in other_hosts:
        return ""
    # A news/publication article is evidence about a company, never
    # the company's own website (#1385: a WSJ Digits article was
    # queued as the website of a fake "blogs" lead). The lead itself
    # still queues when its name is real; only the website drops.
    if is_news_publication_url(website):
        return ""
    return website


# Multi-company portfolio pages can pair a lead's name with a
# neighbouring entry's website (#1474: the Edinburgh Innovations
# portfolio queued Carbogenics with carcinotech.com, Carcinotech's
# site). When a lead's website domain is exactly another company
# harvested in the same batch — or an already-indexed startup — and
# is not the lead's own name, the website belongs to that other
# company: drop it rather than queue a mis-attribution for review.
# Only an exact domain-label match fires, so legitimate abbreviated
# or rebranded domains (amber-tx.com, oni.bio) are untouched.
_TWO_LABEL_SUFFIXES = frozenset({
    "co.uk", "org.uk", "ac.uk", "com.au", "net.au", "org.au",
    "co.nz", "com.br", "co.in", "com.sg", "com.hk", "co.jp",
})


def _domain_label(website):
    """Registrable label of a website host, compacted ('' if none)."""
    host = normalise_host(website)
    labels = [label for label in host.split(".") if label]
    if len(labels) < 2:
        return ""
    if ".".join(labels[-2:]) in _TWO_LABEL_SUFFIXES:
        if len(labels) < 3:
            return ""
        label = labels[-3]
    else:
        label = labels[-2]
    return re.sub(r"[^a-z0-9]", "", label)


def website_belongs_to_other_company(key, website, other_keys):
    """True when ``website``'s domain names a different company.

    ``key`` is the lead's own slug and ``other_keys`` the slugs of
    the other companies in scope (same-batch leads, indexed
    startups). Fires only when the domain label exactly equals
    another company's compacted slug and differs from the lead's.
    """
    label = _domain_label(website)
    if not label or label == re.sub(r"[^a-z0-9]", "", key):
        return False
    return any(label == re.sub(r"[^a-z0-9]", "", other)
               for other in other_keys if other != key)


# News/publication hosts (#1385): an outbound link from a portfolio
# page to a publication article is press coverage, not a portfolio
# company. The StartX companies page linked a 2013 WSJ Digits
# article about Apple acquiring WiFiSLAM; slugifying its host queued
# a fake startup-lead:blogs whose "website" was the article. A lead
# whose name is just a label of a publication host is that article's
# host, not a company, and a publication URL is never a company's
# own website (see _company_website). Registrable domains only, so
# any subdomain (blogs.wsj.com, www.wsj.com) matches. Mirrored in
# crawl.py so the harvester does not emit such rows in the first
# place; this queue-side copy stops already-harvested artifacts
# re-queueing them.
NEWS_PUBLICATION_DOMAINS = frozenset({
    "wsj.com", "nytimes.com", "ft.com", "bloomberg.com",
    "reuters.com", "forbes.com", "techcrunch.com", "venturebeat.com",
    "businessinsider.com", "axios.com", "cnbc.com", "wired.com",
    "theverge.com", "theguardian.com", "washingtonpost.com",
    "economist.com", "sifted.eu", "eu-startups.com",
    "crunchbase.com", "afr.com", "smh.com.au", "theage.com.au",
    "startupdaily.net", "smartcompany.com.au", "innovationaus.com",
    "zdnet.com", "theregister.com", "arstechnica.com",
    "fastcompany.com", "inc.com", "entrepreneur.com", "fortune.com",
    "barrons.com", "marketwatch.com", "theinformation.com",
})


def _registrable_domain(url):
    """Registrable domain of a URL/host ('' when there is none)."""
    host = normalise_host(url)
    if not host and url and isinstance(url, str) and "://" not in url:
        # Bare domain as harvested (e.g. "capimoney.com").
        host = normalise_host("//" + url.strip())
    labels = [label for label in host.split(".") if label]
    if len(labels) < 2:
        return ""
    if ".".join(labels[-2:]) in _TWO_LABEL_SUFFIXES:
        return ".".join(labels[-3:]) if len(labels) >= 3 else ""
    return ".".join(labels[-2:])


def is_news_publication_url(url):
    """True when ``url`` is on a known news/publication host."""
    return _registrable_domain(url) in NEWS_PUBLICATION_DOMAINS


def is_news_host_lead_name(name, urls):
    """True when ``name`` is just a label of a publication host.

    Fires only when one of ``urls`` is a publication URL and the
    lead's slug equals one of that host's labels (``blogs`` or
    ``wsj`` for blogs.wsj.com) — the name was slugified from the
    article's host, so there is no company behind the lead. A real
    company name that merely has press coverage as evidence (its
    slug matches no host label) is untouched.
    """
    key = slug(name)
    if not key or "-" in key:
        return False
    for url in urls:
        if not url or not is_news_publication_url(url):
            continue
        host = normalise_host(url)
        if key in [label for label in host.split(".") if label]:
            return True
    return False


def normalise_website_domain(website):
    """Normalised website host for same-company dedupe (#1385).

    Scheme, ``www.``, path, port and trailing slash/dot are stripped
    and a bare harvested domain (``capimoney.com``) is accepted, so
    ``capimoney.com`` and ``https://www.capimoney.com/`` normalise
    alike. Subdomains other than ``www`` stay distinct: app.foo.com
    is not foo.com. Returns '' when there is no usable host.
    """
    if not website or not isinstance(website, str):
        return ""
    host = normalise_host(website)
    if not host and "://" not in website:
        host = normalise_host("//" + website.strip())
    return host if "." in host else ""


def _name_variant(key_a, key_b):
    """True when two lead slugs are name variants of each other.

    One slug's tokens are a subset of the other's (``capi`` in
    ``capi-money``) or one compacted slug is a prefix of the other
    (``capi`` in ``capimoney``). Genuinely different names sharing a
    domain (parent/subsidiary, a mis-paired portfolio URL) are not
    variants and must not collapse.
    """
    if key_a == key_b:
        return True
    tokens_a = {t for t in key_a.split("-") if t}
    tokens_b = {t for t in key_b.split("-") if t}
    if tokens_a and tokens_b and (tokens_a <= tokens_b
                                   or tokens_b <= tokens_a):
        return True
    compact_a = re.sub(r"[^a-z0-9]", "", key_a)
    compact_b = re.sub(r"[^a-z0-9]", "", key_b)
    return bool(compact_a and compact_b
                and (compact_b.startswith(compact_a)
                     or compact_a.startswith(compact_b)))


def same_domain_name_variant(key_a, website_a, key_b, website_b):
    """True when two leads are one company: same site, variant names.

    Both conditions are required (#1385): the normalised website
    domains match exactly AND the names are variants of each other.
    Either alone is not enough to collapse two leads.
    """
    domain_a = normalise_website_domain(website_a)
    return bool(domain_a
                and domain_a == normalise_website_domain(website_b)
                and _name_variant(key_a, key_b))


def _better_lead_key(keys, domain):
    """The better-named of same-company variant lead keys.

    Prefer the key whose compacted slug exactly matches the website
    domain label (``capi-money`` -> capimoney.com, the company's
    full name), then the more complete name (more tokens, then
    longer), then sorted order for determinism.
    """
    label = _domain_label("//" + domain)

    def rank(key):
        compact = re.sub(r"[^a-z0-9]", "", key)
        return (compact != label, -len(key.split("-")), -len(compact),
                key)

    return sorted(keys, key=rank)[0]


def _lead_bucket(rows):
    bucket = {"partners": set(), "urls": set(), "evidence": set(),
              "website": ""}
    for row in rows:
        if row.get("partner"):
            bucket["partners"].add(row["partner"])
        if row.get("candidate_url"):
            bucket["urls"].add(row["candidate_url"])
        website = _company_website(row)
        if website:
            bucket["website"] = website
        for url in (row.get("source_url"), row.get("candidate_url")):
            if url:
                bucket["evidence"].add(url)
    return bucket


def produce_startup_leads(artifact_dir, data_dir, run, exclude_slugs=()):
    """Startup-lead entries: new portfolio-company names, capped at 100.

    Ranked by (distinct partners mentioning it, has a website), then
    name for determinism. Names already in the startup index, or already
    proposed as a merge into a known startup (``exclude_slugs``), are
    not new and are skipped.
    """
    profiles = load_artifact(artifact_dir, "profiles").get("candidates", [])
    research = load_json(Path(data_dir) / "startup-research.json", {}) or {}
    known = {slug(s["name"]) for s in research.get("startups", [])}
    known |= set(exclude_slugs)
    # OCR-canonical forms of the known slugs (#1083): a mangled
    # variant of an indexed company is that company, not a new lead.
    known_confusable = {confusable_key(k) for k in known}
    rows_by_name = defaultdict(list)
    for row in profiles:
        if row.get("kind") != "companies":
            continue
        name = (row.get("name") or "").strip()
        # A trailing "(Exit)" is the investor's holding-status tag,
        # not part of the company name (#1434).
        name = strip_status_tag(name)
        # Strip theme headings / description text baked into a card
        # label, keying the lead on the company name only (#462).
        name = clean_lead_name(name, row.get("candidate_url") or "")
        # UI link text is not a company (#501): drop the row — a
        # fresh crawl slug-derives the real name at extraction.
        name = lead_name_for_row(name, row.get("candidate_url") or "")
        if not name or slug(name) in known:
            continue
        # Harvest artifacts (#1083): a lone subdomain token is a URL
        # fragment, a known mega-cap on a legacy portfolio wall is
        # not a startup, and an OCR-mangled variant of an indexed
        # company is that company.
        if is_subdomain_token_name(name, [row.get("candidate_url") or "",
                                          row.get("website") or "",
                                          row.get("source_url") or ""]):
            continue
        if is_legacy_megacap(name):
            continue
        # News-host artifact (#1385): the name is a label of a
        # publication host among the row's URLs (blogs.wsj.com
        # queued as "blogs") — press coverage, not a company.
        if is_news_host_lead_name(name, [row.get("candidate_url") or "",
                                         row.get("website") or "",
                                         row.get("source_url") or ""]):
            continue
        if confusable_key(slug(name)) in known_confusable:
            continue
        # Theme/category pages are not companies (#460): a name made
        # only of taxonomy words labels a page profiling other firms.
        # The single-token form counts too (#1729): this producer used
        # the two-token is_theme_label, so lone "Enterprise"/"Fintech"/
        # "Ecosystem"/"FAQ" filter labels queued as leads.
        if is_theme_or_category_label(name):
            continue
        rows_by_name[name].append(row)
    # Same-name companies are distinct leads (#487): when one name's
    # mentions carry conflicting candidate-profile identities -- the
    # profile slug a partner itself uses for the company -- split the
    # group per identity instead of merging two companies into one
    # lead (the "Alloy" lead mixed Alloy, formerly Index, via
    # Blackbird's /portfolio/alloy-index with the robot-data company
    # via Square Peg's /portfolio/alloy). A partition whose identity
    # matches the name keeps the plain lead key; any other partition
    # is keyed by its profile identity. Mentions without a usable
    # profile identity stay with the name's own partition.
    grouped = {}
    for name, rows in rows_by_name.items():
        by_identity = defaultdict(list)
        unidentified = []
        for row in rows:
            identity = _candidate_identity(row.get("candidate_url"))
            if identity:
                by_identity[identity].append(row)
            else:
                unidentified.append(row)
        if len(by_identity) <= 1:
            grouped[slug(name)] = _lead_bucket(rows)
            continue
        name_identity = _stripped_slug(name) or slug(name)
        parts = {}
        for identity, part_rows in by_identity.items():
            key = slug(name) if identity == name_identity else identity
            parts.setdefault(key, []).extend(part_rows)
        if unidentified:
            parts.setdefault(slug(name), []).extend(unidentified)
        for key, part_rows in parts.items():
            grouped[key] = _lead_bucket(part_rows)
    # OCR-mangled duplicates within one run (#1083): two grouped keys
    # with the same confusable-canonical form are one company (the
    # "ApoIIo.io" lead duplicates the Apollo lead). Merge them into
    # the key that is already in canonical form when there is one,
    # else the first key in sorted order.
    by_confusable = defaultdict(list)
    for key in grouped:
        by_confusable[confusable_key(key)].append(key)
    for canon, keys in by_confusable.items():
        if len(keys) <= 1:
            continue
        keep = canon if canon in keys else sorted(keys)[0]
        for other in keys:
            if other == keep:
                continue
            bucket = grouped.pop(other)
            target = grouped[keep]
            target["partners"] |= bucket["partners"]
            target["urls"] |= bucket["urls"]
            target["evidence"] |= bucket["evidence"]
            target["website"] = target["website"] or bucket["website"]
    # Listing-page artifacts (#460): a subject whose evidence spans
    # many distinct candidate URLs per mentioning partner is a
    # portfolio listing scraped as one "company", not a company.
    grouped = {
        key: bucket for key, bucket in grouped.items()
        if len(bucket["urls"]) <= max(
            LEAD_URL_FLOOR,
            LEAD_MAX_URLS_PER_PARTNER * max(1, len(bucket["partners"])))}
    # Neighbour-entry website mis-pairing (#1474): a lead whose
    # website domain exactly names another company in this batch or
    # an indexed startup carries that company's website, not its
    # own — drop the website, keep the lead for review.
    other_keys = set(grouped) | known
    for key, bucket in grouped.items():
        if bucket["website"] and website_belongs_to_other_company(
                key, bucket["website"], other_keys):
            bucket["website"] = ""
    # Duplicate leads for one company (#1385): name variants that
    # resolve to the same website domain (capi / capi-money, both
    # capimoney.com) are one lead. Collapse only when the domains
    # match exactly AND the names are variants — distinct companies
    # that legitimately share a domain stay separate. The
    # better-named key survives (see _better_lead_key) and absorbs
    # the other's partners, URLs and evidence.
    by_domain = defaultdict(list)
    for key, bucket in grouped.items():
        domain = normalise_website_domain(bucket["website"])
        if domain:
            by_domain[domain].append(key)
    for domain, keys in by_domain.items():
        remaining = sorted(keys)
        while len(remaining) > 1:
            seed = remaining[0]
            variants = [k for k in remaining
                        if _name_variant(seed, k)]
            if len(variants) <= 1:
                remaining.remove(seed)
                continue
            keep = _better_lead_key(variants, domain)
            for other in variants:
                if other == keep:
                    continue
                bucket = grouped.pop(other)
                target = grouped[keep]
                target["partners"] |= bucket["partners"]
                target["urls"] |= bucket["urls"]
                target["evidence"] |= bucket["evidence"]
                target["website"] = target["website"] or bucket["website"]
            remaining = [k for k in remaining if k not in variants]
    ranked = sorted(
        grouped.items(),
        key=lambda kv: (-len(kv[1]["partners"]), -bool(kv[1]["website"]),
                        kv[0].lower()))
    entries = []
    for key, bucket in ranked[:STARTUP_LEAD_CAP]:
        confidence = 0.40 + 0.10 * min(len(bucket["partners"]) - 1, 2) \
            + (0.05 if bucket["website"] else 0.0)
        entry = _new_entry(
            f"startup-lead:{key}", "startup-lead",
            f"startup:{key}", key, [],
            sorted(bucket["evidence"]), confidence, run)
        entry["mentions"] = {
            "partners": sorted(bucket["partners"]),
            "website": bucket["website"] or None,
        }
        entries.append(entry)
    return entries


# ------------------------------------------------------------------ summary

def _profile_failure_labels(pages):
    """Summarize known transport dispositions without echoing raw fetch errors."""
    known = {
        "response exceeds size limit": "response exceeded the crawl size limit",
        "rate limited (429); host paused for this run": "rate limited (HTTP 429); host paused",
        "redirect leaves the approved HTTPS host": "redirect left the approved host",
        "HTTP 403": "access refused (HTTP 403)",
    }
    labels = set()
    for page in pages:
        if page.get("status") != "skipped":
            continue
        reason = page.get("reason")
        label = known.get(reason) if isinstance(reason, str) else None
        if label:
            labels.add(label)
        elif isinstance(reason, str) and reason.startswith("DNS lookup failed:"):
            labels.add("DNS lookup failed")
    return "; ".join(sorted(labels))


def _company_brand_logo_host_hold(row):
    if (row.get("status") != "not_fetched" or row.get("same_host") is not False
            or row.get("reason") != "External asset host requires separate review"):
        return False
    if row.get("kind") in ("structured-logo", "metadata-logo"):
        return True
    evidence = row.get("evidence")
    return (row.get("kind") == "page-logo-image" and isinstance(evidence, dict)
            and any(evidence.get(key) is True for key in ("home_link", "in_header_or_nav", "in_footer")))


def company_logo_review_summary(artifact_dir, data_dir):
    """Route unresolved staged company logos to the existing artifact review."""
    snapshot = load_artifact(artifact_dir, "company-profiles")
    graph = load_json(Path(data_dir) / "graph.json", {}) or {}
    startups = {row["name"]: row for row in graph.get("entities", [])
                if row.get("kind") == "startup" and row.get("name")}
    if not startups:
        return "## Company logos\n\nNo startup graph available to measure coverage.\n"
    missing = {name for name, row in startups.items()
               if not (row.get("logo") and row.get("logo_source"))}
    profiles = {row["name"]: row.get("pages", []) for row in snapshot.get("results", [])
                if row.get("name") in missing and not row.get("crawl_scope")}
    staged = defaultdict(list)
    for row in snapshot.get("company_logo_candidates", []):
        if row.get("company") in profiles:
            staged[row["company"]].append(row)
    groups = defaultdict(list)
    for name in sorted(missing, key=str.casefold):
        if name not in profiles:
            groups["Not included in this crawl"].append((name, None))
            continue
        pages = profiles[name]
        if not pages or pages[0].get("status") != "ok":
            groups["No successful homepage fetch"].append((name, None))
            continue
        home = pages[0]
        assets = [r for r in staged[name] if r.get("page") == home.get("final_url")
                  and r.get("review_required") is True and r.get("kind") != "social-image"]
        captures = [r for r in assets if r.get("status") == "captured"
                    and isinstance(r.get("sha256"), str)
                    and re.fullmatch(r"[a-f0-9]{64}", r["sha256"])]
        if captures:
            groups["Captured, needs identity and use review"].append((name, captures[0]))
        elif any(r.get("status") == "skipped" for r in assets):
            groups["Candidate fetch did not complete"].append((name, None))
        elif any(_company_brand_logo_host_hold(r) for r in assets):
            groups["Logo asset host needs review"].append((name, None))
        elif assets:
            groups["Candidate not fetched"].append((name, None))
        elif any(r.get("kind") != "social-image" for r in home.get("logo_candidates", [])):
            groups["Discovered, not staged in this run"].append((name, None))
        else:
            groups["No logo candidate observed"].append((name, None))
    lines = ["## Company logos", "",
             f"Recorded logo plus source: {len(startups)-len(missing)}/{len(startups)} startups in the input graph.",
             "Counts describe observations, not verified marks or live images.", ""]
    for label in ("Captured, needs identity and use review", "Candidate fetch did not complete",
                  "Logo asset host needs review", "Candidate not fetched", "Discovered, not staged in this run",
                  "No logo candidate observed", "No successful homepage fetch", "Not included in this crawl"):
        rows = groups[label]
        lines.append(f"- {label}: {len(rows)}")
        for raw_name, asset in rows:
            # Untrusted crawl URLs/paths are never rendered inline in the summary.
            # Operators can find the original evidence with this digest in the artifact.
            name = ' '.join(raw_name.split()).translate(str.maketrans({'<': '&lt;', '>': '&gt;', '[': '&#91;', ']': '&#93;', '`': '&#96;'}))
            disposition = _profile_failure_labels(profiles.get(raw_name, [])[:1]) if label == "No successful homepage fetch" else ""
            suffix = f" ({disposition})" if disposition else ""
            lines.append(f"  - {name}" + (f" (SHA-256 `{asset['sha256']}`)" if asset else suffix))
    return "\n".join(lines) + "\n"


def _company_linkedin_key(url):
    """Match a public company profile, never a person, post or tracking URL."""
    try:
        parts = urlparse(url or "")
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username or parts.password
                or parts.port is not None
                or not re.fullmatch(r"(?:[a-z]{2,3}\.|www\.)?linkedin\.com", host)):
            return None
    except (TypeError, ValueError, AttributeError):
        return None
    match = re.fullmatch(r"/company/([a-zA-Z0-9][a-zA-Z0-9_-]*)/?", parts.path)
    return match.group(1).casefold() if match else None


def company_linkedin_review_summary(artifact_dir, data_dir):
    """Surface exact issuer-page company candidates without enqueuing or publishing."""
    snapshot = load_artifact(artifact_dir, "company-profiles")
    graph = load_json(Path(data_dir) / "graph.json", {}) or {}
    startups = {r["name"]: r for r in graph.get("entities", [])
                if r.get("kind") == "startup" and r.get("name")}
    if not startups:
        return "## Company LinkedIn\n\nNo startup graph available to measure coverage.\n"
    missing = {name: row for name, row in startups.items()
               if not any(s.get("source") and _company_linkedin_key(s.get("url"))
                          for s in (row.get("socials") or []) if isinstance(s, dict))}
    results = {r["name"]: r.get("pages", []) for r in snapshot.get("results", [])
               if r.get("name") in missing and not r.get("crawl_scope")}
    page_keys = {
        name: {p["final_url"] for p in pages if p.get("status") == "ok"
               and p.get("final_url") and normalise_host(p["final_url"])
               and normalise_host(p["final_url"]) == normalise_host(missing[name].get("website"))}
        for name, pages in results.items()
    }
    candidates = defaultdict(set)
    for candidate in snapshot.get("candidates", []):
        name = candidate.get("company")
        if (candidate.get("kind") != "social" or candidate.get("review_required") is not True
                or name not in page_keys or candidate.get("source_url") not in page_keys[name]):
            continue
        label = " ".join(str(candidate.get("name") or "").casefold().split())
        issuer = " ".join(name.casefold().split())
        if label not in {"linkedin", "linkedin link", f"{issuer} linkedin",
                         f"{issuer} linkedin link"}:
            continue
        key = _company_linkedin_key(candidate.get("candidate_url"))
        if key:
            candidates[name].add(key)
    groups = defaultdict(list)
    for name in sorted(missing, key=str.casefold):
        if name not in results:
            label = "Not included in this crawl"
        elif not page_keys[name]:
            label = "No successful issuer-page fetch"
        elif len(candidates[name]) > 1:
            label = "Multiple company profiles, review needed"
        elif candidates[name]:
            label = "Company profile candidate, review needed"
        else:
            label = "No eligible company profile candidate observed"
        groups[label].append(name)
    lines = ["## Company LinkedIn", "",
             f"Recorded company LinkedIn plus source: {len(startups)-len(missing)}/{len(startups)} startups.",
             "Candidates are crawl observations, not identity verification. See the company-profiles artifact for exact URLs and sources.", ""]
    for label in ("Company profile candidate, review needed",
                  "Multiple company profiles, review needed",
                  "No eligible company profile candidate observed",
                  "No successful issuer-page fetch", "Not included in this crawl"):
        lines.append(f"- {label}: {len(groups[label])}")
        for name in groups[label]:
            escaped = " ".join(name.split()).translate(str.maketrans({
                '<': '&lt;', '>': '&gt;', '[': '&#91;', ']': '&#93;', '`': '&#96;'}))
            disposition = _profile_failure_labels(results[name]) if label == "No successful issuer-page fetch" else ""
            lines.append(f"  - {escaped}" + (f" ({disposition})" if disposition else ""))
    return "\n".join(lines) + "\n"


def build_summary(queue, added, skipped, run):
    """Human-readable markdown summary of the queue state after a run."""
    by_kind = Counter(e["kind"] for e in queue["entries"])
    by_status = Counter(e["status"] for e in queue["entries"])
    added_by_kind = Counter(e["kind"] for e in added)
    lines = [
        f"# Review queue — run {run}",
        "",
        f"Queue: {len(queue['entries'])} entries "
        f"({dict(sorted(by_kind.items()))})",
        f"Status: {dict(sorted(by_status.items()))}",
        f"Added this run: {len(added)} "
        f"({dict(sorted(added_by_kind.items())) or 'none'}); "
        f"skipped as duplicates/rejected: {skipped}",
        "",
        "## New entries this run",
        "",
    ]
    if not added:
        lines.append("None.")
    for entry in sorted(added, key=lambda e: (e["kind"], e["subject"])):
        lines.append(
            f"- [{entry['kind']}] `{entry['id']}` — {entry['subject']} "
            f"(confidence {entry['confidence']:.2f})")
        if entry["kind"] == "fact" and entry.get("draft_round"):
            draft = entry["draft_round"]
            lines.append(
                f"  - draft round: {draft['startup']} — "
                f"{draft['stage'] or 'stage unknown'} "
                f"{draft['amount']:,.0f} {draft['currency'] or '(currency unknown)'}"
                f" on {draft['date'] or 'date unknown'}")
        if entry["kind"] == "fact" and entry.get("draft_value"):
            draft = entry["draft_value"]
            listing = f" ({draft['exchange']}: {draft['ticker']})" \
                if draft.get("ticker") else ""
            lines.append(
                f"  - draft value: {draft['startup']} — "
                f"{draft['event']}{listing} "
                f"{draft['amount']:,.0f} {draft['currency'] or '(currency unknown)'}"
                f" on {draft['date'] or 'date unknown'}")
        if entry["kind"] == "startup-lead" and entry.get("mentions"):
            mentions = entry["mentions"]
            lines.append(
                f"  - mentioned by {len(mentions['partners'])} partner(s): "
                f"{', '.join(mentions['partners'])}")
        if entry["kind"] == "social" and entry.get("social"):
            social = entry["social"]
            lines.append(
                f"  - {social['platform']}: "
                f"{', '.join(social['candidate_urls'])}")
            if social.get("conflict"):
                lines.append(
                    f"  - CONFLICT: recorded profile is "
                    f"{', '.join(social['conflict']['recorded_urls'])}")
    lines.append("")
    lines.append("## Pending by kind")
    lines.append("")
    for kind in sorted(by_kind):
        pending = sum(1 for e in queue["entries"]
                      if e["kind"] == kind and e["status"] == "pending")
        lines.append(f"- {kind}: {pending} pending")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- CLI

def _recorded_photo_keys(data_dir):
    """Subject keys and name slugs of people who already record a photo.

    Founder rows record it as ``photo_url`` (startup-research.json),
    partner-people rows as ``photo`` (partner-profiles.json). Keys use
    the headshot producer's own subject-key shape
    (``<context slug>:<name slug>``); the bare name set covers rows
    whose crawl context is missing.
    """
    keys, names = set(), set()
    research = load_json(Path(data_dir) / "startup-research.json", {}) or {}
    for startup in research.get("startups", []):
        for founder in startup.get("founders") or []:
            if founder.get("photo_url") and founder.get("name"):
                keys.add(f"{slug(startup.get('name') or '')}:"
                         f"{slug(founder['name'])}")
                names.add(slug(founder["name"]))
    profiles = load_json(Path(data_dir) / "partner-profiles.json", {}) or {}
    for partner, entry in profiles.items():
        for person in (entry or {}).get("people") or []:
            if person.get("photo") and person.get("name"):
                keys.add(f"{slug(partner)}:{slug(person['name'])}")
                names.add(slug(person["name"]))
    return keys, names


def produce_headshots(artifact_dir, data_dir=None, run=""):
    """Headshot entries: staged portrait candidates from company profiles.

    A ``professional-bio`` row carrying a ``headshot_candidate`` (the
    binding landed with #354/#406) becomes a queue entry whose card
    shows the image itself. Confidence reflects the staging reason: an
    allowed/same-host candidate scores 0.80; an external asset host
    requiring separate review scores 0.50. Headshots are NEVER
    auto-approved by gating in v1 (see data/review-gating.json) —
    publication stays a human decision in the admin panel.

    The rows are emitted by the company-profiles mode
    (``professional_bio_observations`` in crawl.py), so they live in the
    company-profiles artifact; the profiles artifact is read second for
    legacy artifacts that predate the move, and the portraits artifact
    third — it carries the same bio rows plus the staging outcome, and
    it exists even when the company-profiles step failed
    (continue-on-error) or its snapshot was reused. Until both were
    read, this producer could never match a row and no headshot ever
    queued.

    Completeness rule (Nov 2026 coverage programme): the producer
    sweeps the whole crawl frontier for founders *currently missing* a
    recorded photo. A person who already records one never queues —
    their photo was either approved through this queue (dedup would
    block a re-proposal anyway) or recorded directly in the reviewed
    data, and queueing a second candidate for a covered founder is
    noise the panel should never see.
    """
    covered_keys, covered_names = _recorded_photo_keys(data_dir) \
        if data_dir is not None else (set(), set())
    rows = []
    for stem in ("company-profiles", "profiles", "portraits"):
        rows.extend(load_artifact(artifact_dir, stem).get("candidates", []))
    entries = []
    seen_ids = set()
    for row in rows:
        if row.get("kind") != "professional-bio":
            continue
        candidate = row.get("headshot_candidate") or {}
        url = candidate.get("candidate_url")
        name = (row.get("name") or "").strip()
        if not url or not name:
            continue
        company = row.get("company") or row.get("partner") or ""
        subject_key = f"{slug(company)}:{slug(name)}" if company else slug(name)
        if subject_key in seen_ids:
            continue
        seen_ids.add(subject_key)
        if subject_key in covered_keys or \
                (not company and slug(name) in covered_names):
            continue  # already records a photo; not a coverage gap
        confidence = 0.50 if candidate.get("reason") == \
            "External asset host requires separate review" else 0.80
        entry = _new_entry(
            f"headshot:{subject_key}", "headshot",
            f"person:{slug(name)}", subject_key, [],
            [url, candidate.get("source_url") or row.get("source_url")],
            confidence, run)
        entry["headshot"] = {
            "candidate_url": url,
            "source_url": candidate.get("source_url") or row.get("source_url"),
            "person_name": name,
            "company": company or None,
            "status": candidate.get("status"),
            "reason": candidate.get("reason"),
        }
        entries.append(entry)
    return entries


# ------------------------------------------------------------------ socials

# Social profile hosts the crawl captures: crawl.py's
# PROFILE_SOCIAL_HOSTS (labelled links on partner pages) plus the
# schema.org sameAs LinkedIn URLs on professional-bio rows. x.com is
# Twitter's current host; both spellings key to the one platform so a
# handle recorded under either host dedups against the other.
SOCIAL_PLATFORM_HOSTS = {
    "linkedin.com": "linkedin",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "instagram.com": "instagram",
    "facebook.com": "facebook",
    "youtube.com": "youtube",
}

# Socials are identity-adjacent — a wrong LinkedIn URL poisons the
# identity registry (#366 keys people by it) — so crawl socials score
# conservatively and the kind NEVER auto-approves in v1
# (data/review-gating.json pins social's auto_approve_at to null).
# The numbers only order the human worklist.
SOCIAL_STRUCTURED_CONFIDENCE = 0.70
SOCIAL_LABELLED_CONFIDENCE = 0.50
SOCIAL_CONFLICT_CONFIDENCE = 0.50


def _social_platform(url):
    """Platform name for a social profile URL, or None."""
    host = normalise_host(url)
    if not host:
        return None
    if host.endswith(".linkedin.com"):
        host = "linkedin.com"
    for domain, platform in SOCIAL_PLATFORM_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            return platform
    return None


def _social_value_key(platform, url):
    """Comparison key naming one social profile, however written.

    LinkedIn keys come from ``entity_resolution.normalise_linkedin``
    via :func:`linkedin_key` — the identity key itself — so a locale
    subdomain, ``www.`` or a trailing slash can never make a recorded
    profile look new. Other platforms key on normalised host + path.
    An empty key means the URL does not name a comparable person
    profile (a LinkedIn company page, a bare host) and never queues.
    """
    if platform == "linkedin":
        return linkedin_key(url)
    try:
        parts = urlparse(url or "")
    except ValueError:
        return ""
    host = normalise_host(url)
    path = (parts.path or "").rstrip("/").lower()
    return f"{host}{path}" if host and path else ""


def _recorded_socials(row):
    """``{platform: {value_key: recorded_url}}`` for one person row.

    Sources are the row's first-class ``linkedin`` field and its
    ``socials`` entries — the two places reviewed socials live, on
    founder rows (startup-research.json) and partner-people rows
    (partner-profiles.json) alike.
    """
    recorded = defaultdict(dict)
    urls = []
    if row.get("linkedin"):
        urls.append(row["linkedin"])
    for social in row.get("socials") or []:
        if isinstance(social, dict) and social.get("url"):
            urls.append(social["url"])
    for url in urls:
        platform = _social_platform(url)
        key = _social_value_key(platform, url) if platform else ""
        if platform and key:
            recorded[platform].setdefault(key, url)
    return recorded


def _people_index(data_dir):
    """Known people by casefolded name, with their recorded socials.

    Founders come from startup-research.json (context = the startup),
    partner people from partner-profiles.json (context = the
    partner). A person appearing in both files keeps two records, so
    a crawl row's own context can pick the right one.
    """
    people = defaultdict(list)
    research = load_json(Path(data_dir) / "startup-research.json", {}) or {}
    for startup in research.get("startups", []):
        for founder in startup.get("founders") or []:
            name = (founder.get("name") or "").strip()
            if name:
                people[name.casefold()].append({
                    "name": name, "context": startup.get("name") or "",
                    "context_kind": "startup",
                    "recorded": _recorded_socials(founder)})
    profiles = load_json(Path(data_dir) / "partner-profiles.json", {}) or {}
    for partner, entry in profiles.items():
        for person in (entry or {}).get("people") or []:
            name = (person.get("name") or "").strip()
            if name:
                people[name.casefold()].append({
                    "name": name, "context": partner,
                    "context_kind": "partner",
                    "recorded": _recorded_socials(person)})
    return people


def _match_person(people, name, context, context_kind):
    """The one known person a crawl social row refers to, or None.

    The row's own context wins (the startup whose structured data
    carried the URL, the partner whose page carried the link);
    otherwise the name must match exactly one known person. An
    ambiguous or unknown name queues nothing — an unattributable
    social stays a lead in the crawl artifact, not a queue item.
    """
    records = people.get(name.casefold(), [])
    if context:
        for record in records:
            if record["context_kind"] == context_kind and \
                    record["context"].casefold() == context.casefold():
                return record
    if len(records) == 1:
        return records[0]
    return None


def produce_socials(artifact_dir, data_dir, run):
    """Social entries: crawled social profile URLs for known people.

    Two crawl captures feed this producer and, until now, nothing
    consumed either (round-2 critique F5): professional-bio rows in
    the company-profiles artifact carry ``social_candidates`` — the
    schema.org sameAs LinkedIn URLs from the company's own structured
    data, the person already matched to the reviewed founder roster
    at crawl time — and profiles-mode ``social`` rows carry labelled
    social links from partner pages, keyed by anchor text.

    A candidate queues only when it names a known person and a
    profile that person does not already record. When the person
    records a DIFFERENT profile for the same platform, the entry is
    a conflict: one of the two URLs is wrong, and because LinkedIn
    keys the identity registry the conflict is keyed and flagged
    distinctly, so it can never be swallowed by an ordinary
    proposal's (kind, subject_key) dedup. Approval is the human's
    promotion decision under the #366 discipline — record the
    ``linkedin`` field / ``socials`` entry on the person row (by hand
    or via promote_profile_person.py); this producer only makes the
    captured evidence visible. Nothing here publishes data.
    """
    people = _people_index(data_dir)
    if not people:
        return []
    groups = {}
    order = []

    def observe(name, context, context_kind, url, source_url, via,
                confidence):
        platform = _social_platform(url)
        if not platform:
            return
        key = _social_value_key(platform, url)
        if not key:
            return
        person = _match_person(people, name, context, context_kind)
        if person is None:
            return
        group_key = (id(person), platform)
        group = groups.get(group_key)
        if group is None:
            group = groups[group_key] = {"person": person,
                                         "platform": platform,
                                         "urls": {}}
            order.append(group_key)
        slot = group["urls"].get(key)
        if slot is None:
            group["urls"][key] = {"url": url, "source_url": source_url,
                                  "vias": {via}, "confidence": confidence}
        else:
            slot["vias"].add(via)
            if confidence > slot["confidence"]:
                slot.update({"url": url, "source_url": source_url,
                             "confidence": confidence})

    # The portraits artifact carries the same professional-bio rows
    # (crawl_portraits builds on the company-profiles result), so sweep
    # both: the social evidence queues even when the company-profiles
    # step failed or its snapshot was reused by the portraits mode.
    # Observing the same URL twice is harmless — groups dedup by
    # person + platform + value key.
    bio_rows = []
    for stem in ("company-profiles", "portraits"):
        bio_rows.extend(load_artifact(artifact_dir, stem)
                        .get("candidates", []))
    for row in bio_rows:
        if row.get("kind") != "professional-bio":
            continue
        name = (row.get("name") or "").strip()
        if not name:
            continue
        for url in row.get("social_candidates") or []:
            observe(name, row.get("company") or "", "startup", url,
                    row.get("source_url"), "structured",
                    SOCIAL_STRUCTURED_CONFIDENCE)
    for row in load_artifact(artifact_dir, "profiles").get("candidates", []):
        if row.get("kind") != "social":
            continue
        name = (row.get("name") or "").strip()
        url = row.get("candidate_url")
        if not name or not url:
            continue
        observe(name, row.get("partner") or "", "partner", url,
                row.get("source_url"), "labelled-link",
                SOCIAL_LABELLED_CONFIDENCE)

    entries = []
    for group_key in order:
        group = groups[group_key]
        person, platform = group["person"], group["platform"]
        recorded = person["recorded"].get(platform, {})
        fresh = {key: slot for key, slot in group["urls"].items()
                 if key not in recorded}
        if not fresh:
            continue  # everything crawled is already recorded
        person_key = (f"{slug(person['context'])}:{slug(person['name'])}"
                      if person["context"] else slug(person["name"]))
        candidate_urls = sorted(slot["url"] for slot in fresh.values())
        evidence = candidate_urls + [slot["source_url"]
                                     for slot in fresh.values()]
        social = {
            "person_name": person["name"],
            "context": person["context"] or None,
            "context_kind": person["context_kind"],
            "platform": platform,
            "candidate_urls": candidate_urls,
            "sources": {slot["url"]: slot["source_url"]
                        for slot in sorted(fresh.values(),
                                           key=lambda s: s["url"])},
            "via": sorted({via for slot in fresh.values()
                           for via in slot["vias"]}),
            "conflict": None,
        }
        if recorded:
            social["conflict"] = {
                "recorded_urls": sorted(recorded.values())}
            entry = _new_entry(
                f"social:{person_key}:{platform}:conflict", "social",
                f"person:{slug(person['name'])}",
                f"{person_key}:{platform}:conflict", [],
                evidence, SOCIAL_CONFLICT_CONFIDENCE, run)
        else:
            entry = _new_entry(
                f"social:{person_key}:{platform}", "social",
                f"person:{slug(person['name'])}",
                f"{person_key}:{platform}", [],
                evidence,
                max(slot["confidence"] for slot in fresh.values()), run)
        entry["social"] = social
        entries.append(entry)
    # Conflicts first: a possibly-wrong recorded identity key outranks
    # a merely missing social on the human worklist.
    entries.sort(key=lambda e: (not e["social"]["conflict"],
                                e["subject_key"]))
    return entries


def build(artifact_dir, run, queue_path, data_dir, summary_path=None):
    """Build/update the queue from one crawl artifact. Returns the queue."""
    queue = load_queue(queue_path)
    merges = produce_merges(artifact_dir, data_dir, run)
    merged_slugs = {e["subject"].split(":", 1)[1] for e in merges
                    if e["subject"].startswith("startup:")}
    producers = [
        merges,
        produce_edges(data_dir, run),
        produce_facts(artifact_dir, data_dir, run),
        produce_value_facts(artifact_dir, data_dir, run),
        produce_startup_leads(artifact_dir, data_dir, run, merged_slugs),
        produce_headshots(artifact_dir, data_dir, run),
        produce_socials(artifact_dir, data_dir, run),
    ]
    added, skipped = [], 0
    for entries in producers:
        for entry in entries:
            if add_entry(queue, entry):
                added.append(entry)
            else:
                skipped += 1
    # Confidence gating: high-confidence entries proceed automatically;
    # the rest stay pending for the admin panel. Config is the single
    # place thresholds live; a missing config or module means no gating.
    if _review_gating is not None:
        gating_config = load_json(Path(data_dir) / "review-gating.json")
        if gating_config:
            _review_gating.apply_gating(queue, gating_config)
    save_queue(queue, queue_path)
    if summary_path:
        summary = "\n".join((build_summary(queue, added, skipped, run),
                             company_logo_review_summary(artifact_dir, data_dir),
                             company_linkedin_review_summary(artifact_dir, data_dir)))
        Path(summary_path).write_text(summary, encoding="utf-8")
    return queue, added, skipped


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build/update the Startup Atlas review queue.")
    parser.add_argument("--artifact-dir", required=True,
                        help="crawl-review artifact dir (latest-*.json)")
    parser.add_argument("--run", required=True,
                        help="crawl run label recorded on new entries")
    parser.add_argument("--summary-md", default=None,
                        help="write a human-readable markdown summary here")
    parser.add_argument("--queue", default=None,
                        help="queue file (default: data/review-queue.json)")
    parser.add_argument("--data-dir", default=None,
                        help="reviewed data dir (default: data/)")
    parser.add_argument("--identity", default=None,
                        help="identity registry (default: data/identity.json)")
    args = parser.parse_args(argv)
    queue_path = Path(args.queue) if args.queue else ROOT / "data" / "review-queue.json"
    data_dir = Path(args.data_dir) if args.data_dir else ROOT / "data"
    queue, added, skipped = build(args.artifact_dir, args.run, queue_path,
                                  data_dir, args.summary_md)
    counts = Counter(e["kind"] for e in added)
    print(f"run {args.run}: added {len(added)} "
          f"({dict(sorted(counts.items()))}), skipped {skipped} duplicates; "
          f"queue now holds {len(queue['entries'])} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
