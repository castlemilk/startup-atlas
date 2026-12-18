#!/usr/bin/env python3
"""Collect reviewable startup-programme metadata and partner identity candidates.

Website crawling starts only from the curated catalogue or a human-approved CSV.
The separate Wikidata mode is an API client, not a search-engine scraper. Nothing
is written into the public catalogue without an explicit review/import step.
"""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import difflib
import hashlib
from html import unescape
from html.parser import HTMLParser
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from xml.etree import ElementTree

try:
    from scripts import currency as _currency
except ImportError:  # run as scripts/crawl.py: scripts/ is on sys.path
    try:
        import currency as _currency
    except ImportError:
        # Standalone copy (scoped launcher): normalisation degrades
        # gracefully and mentions carry normalised=None rather than failing.
        _currency = None

try:
    from scripts import crawl_progress as _progress
except ImportError:  # run as scripts/crawl.py: scripts/ is on sys.path
    try:
        import crawl_progress as _progress
    except ImportError:
        _progress = None

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / 'data/catalogue.json'
PROGRAM_SOURCES = ROOT / 'data/program-sources.json'
STARTUP_NEWS_SOURCES = ROOT / 'data/startup-news-sources.json'
PARTNER_SOURCES = ROOT / 'data/partner-sources.json'
AGENT = 'StartupAtlasResearchBot/1.0 (+https://github.com/castlemilk/startup-atlas)'
BOT_TOKEN = 'startupatlasresearchbot'
MAX_BYTES = 1_000_000
PROFILE_LINK_LIMIT = 500
PROFILE_LEAD_LIMIT = 100
FOLLOW_WORDS = re.compile(r'apply|application|eligib|terms|conditions|credits|benefits|startup|pricing|program|grant|founder|accelerator|incubator|fellowship|invest', re.I)
SIGNAL_WORDS = re.compile(r'credit|eligib|expiry|expir|funding|equity|application|deadline|founded|invest|match|country|countries|regional|fee|startup|accelerator', re.I)
PROGRAM_WORDS = re.compile(r'\b(startups?|start-ups?|founders?|accelerators?|incubators?|fellowships?|grants?|funding|credits?|program(?:me)?s?|innovation)\b',re.I)
EVIDENCE_PATTERNS = {
    'benefits':re.compile(r'\b(credits?|grant|benefits?|funding|tokens?|characters?|discount|support|mentorship)\b|[$£€]',re.I),
    'eligibility':re.compile(r'\b(eligib\w*|qualif\w*|requirements?|applicants?|startups? must|companies must|founded|incorporated)\b',re.I),
    'funding_stage':re.compile(r'\b(bootstrap\w*|self.fund\w*|venture.backed|investors?|series\s+[a-f]|pre.seed|seed.stage|funding raised)\b',re.I),
    'equity_and_cost':re.compile(r'\b(equity|safe|fee|match\w*|co.match\w*|co.invest\w*|cash contribution|payment method|credit card)\b',re.I),
    'duration_and_deadlines':re.compile(r'\b(deadlines?|expir\w*|valid for|months?|years?|weeks?|applications? clos\w*|rolling|ends? on)\b|\b20\d{2}[-/]\d{1,2}[-/]\d{1,2}\b',re.I),
    'geography':re.compile(r'\b(country|countries|geograph\w*|worldwide|globally|australia\w*|singapore\w*|canada|united states|united kingdom|europe\w*|africa\w*|india\w*|region\w*)\b',re.I),
    'restrictions':re.compile(r'\b(exclud\w*|not cover\w*|not eligible|restrictions?|limitations?|cannot|non.transfer\w*|overage\w*|bill\w*)\b',re.I),
    'application':re.compile(r'\b(apply|application|deadline|referral|partner|enrol\w*|admission|waitlist)\b',re.I),
}
MAX_HEADCOUNT_MENTIONS = 12
MAX_HEADCOUNT_CONTEXT = 360
MAX_LOCATION_MENTIONS = 12
MAX_LOCATION_CONTEXT = 360
LOCATION_FIELDS = {
    'co-headquarters': r'co[- ]headquarters',
    'headquarters': r'(?:(?:corporate|global|world) )?headquarters|hq|principal executive offices?',
    'business-base': r'business base|principal place of business|main (?:business )?location',
}
LOCATION_LABEL = re.compile(
    r"(?:(?P<owner>.+?)[’']s |(?P<our>our) )?(?P<former>former |previous )?"
    r"(?P<label>" + '|'.join(LOCATION_FIELDS.values()) + r")"
    r"(?:\s*(?::|[–—])\s*| (?P<tense>is|are|was|were) (?:located )?in )(?P<place>.+)", re.I,
)
LOCATION_STATEMENT = re.compile(
    r"(?P<owner>.+?) (?P<tense>is|are|was|were) (?:(?P<former>formerly|previously|originally) )?"
    r"(?:(?:now|currently) )?(?P<claim>co[- ]headquartered|headquartered|(?:primarily )?based) in (?P<place>.+)", re.I,
)
LOCATION_LOCALE_PATH = r'/(?:[a-z]{2}(?:-[a-z]{2})?/)?'
LOCATION_ABOUT_PATH = re.compile(LOCATION_LOCALE_PATH + r'(?:about(?:-us)?|our-company|company)/?', re.I)
LOCATION_CONTACT_PATH = re.compile(LOCATION_LOCALE_PATH + r'(?:contact(?:-us)?|locations)/?', re.I)
LOCATION_SENTENCES = re.compile(r'(?<=[!?;])\s+|(?<!\bSt\.)(?<!\bMt\.)(?<!\b[A-Z]\.)(?<=\.)\s+', re.I)
LOCATION_QUALIFIERS = re.compile(
    r'\b(?:not|never|if|until|may|would|will|planned|proposed|relocat\w*|regional|registered office'
    r'|headquarters|headquartered|based in|contact us|see map)\b', re.I,
)
LOCATION_HIDDEN_STYLE = re.compile(r'\b(?:display\s*:\s*none|visibility\s*:\s*hidden)\b', re.I)
HEADCOUNT_INTEGER = r'(?:[0-9]{1,3}(?:,[0-9]{3}){1,2}|[0-9]{1,8})'
HEADCOUNT_NUMBER = rf'{HEADCOUNT_INTEGER}(?:k)?\+?'
HEADCOUNT_MEASURE = r'(?:(?:group|full[- ]time|part[- ]time) )?(?:employees|staff(?: members)?|workers|people)'
HEADCOUNT_MENTION = re.compile(
    rf'(?<![\w.,])(?:between {HEADCOUNT_NUMBER} and {HEADCOUNT_NUMBER}'
    rf'|(?:more than |over |at least |approximately |about |around |fewer than |less than )?'
    rf'{HEADCOUNT_NUMBER}(?:\s*(?:to|[–—-])\s*{HEADCOUNT_NUMBER})?)\s+'
    rf'(?P<measure>{HEADCOUNT_MEASURE})\b'
    r'(?! (?:positions?|postings?|openings?|roles?|vacancies)\b)',
    re.I,
)
HEADCOUNT_PREDICATE = re.compile(
    r'\b(?:currently )?(?:(?:has|have|had|reported|reports) )?(?:(?P<possessive>its) |(?:a|our) )?'
    r'(?:(?:global|local) )?(?P<workforce>team|workforce|headcount) (?:of|is|was|reached)\s*$'
    r'|\b(?:currently )?(?:(?P<employment>employ(?:s|ed)?)|has|have|had|reports?|reported'
    r'|states?|stated|says|said)\s*$',
    re.I,
)
HEADCOUNT_POSSESSIVE_SUBJECT = re.compile(r"['’]s$", re.I)
HEADCOUNT_NON_ASSERTED = re.compile(r"\b(?:not|never|no longer|without|if|unless|whether)\b|n['’]t\b", re.I)
HEADCOUNT_QUESTION = re.compile(r"""\?["'”’]*(?:\s|$)""")
HEADCOUNT_UNBOUND_SUBJECTS = {'', 'i', 'we', 'you', 'it', 'he', 'she', 'they', 'the company'}
HEADCOUNT_EXCLUDED = re.compile(
    r'\b(?:jobs?|hires?|hired|hiring|laid off|layoffs?|recruitment|recruiting|eligible|eligibility'
    r'|applicants?|visitors?|attendees?|will|would|forecast\w*|target\w*'
    r'|(?:plans?|planning|aims?|expects?|intends?|expected) to|(?:could|may|might) (?:have|employ))\b',
    re.I,
)
HEADCOUNT_FUTURE_CLAUSE = re.compile(
    r'(?:,\s+(?:(?:and|but|with) )?| (?:and|but|with) )'
    r'(?=(?:(?:it|the company) )?(?:also )?(?:(?:has )?plans? to|is planning to|aims? to|'
    r'expects? to|intends? to|will)\b)',
    re.I,
)
HEADCOUNT_EXTERNAL = re.compile(
    r'\b(?:(?:labou?r|staffing|employment|recruitment|temp) agenc(?:y|ies)'
    r'|(?:agency|vendor|third[- ]party)[- ](?:supplied|provided)'
    r'|(?:supplied|provided|seconded|employed|assigned) by)\b',
    re.I,
)
HEADCOUNT_FROM = re.compile(r'^\s+(?:from|through|on loan from|seconded from)\b', re.I)
HEADCOUNT_GROWTH_NUMBER = (
    rf'(?:{HEADCOUNT_NUMBER}|zero|one|two|three|four|five|six|seven|eight|nine|ten|'
    r'eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)'
)
HEADCOUNT_GROWTH = re.compile(
    r"\bwe(?:['’]ve| have| had)? (?:grew|grown|expanded|increased) "
    r'(?:(?:our |the )?(?:team|workforce|staff) )?from '
    rf'(?:(?:a (?:team|workforce|staff) of|just|only) )?{HEADCOUNT_GROWTH_NUMBER}'
    rf'(?: (?P<starting_measure>{HEADCOUNT_MEASURE}))?'
    r'(?: in (?:[A-Za-z]{3,9} )?[0-9]{4})?'
    rf' to (?:more than |over |about |nearly )?{HEADCOUNT_GROWTH_NUMBER}'
    rf'(?: (?P<ending_measure>{HEADCOUNT_MEASURE}))?(?![\w+])',
    re.I,
)
HEADCOUNT_OPERATIONS = re.compile(r'^\s+(?:across|within|in) (?:[\w-]+ ){0,6}operations\b', re.I)
HEADCOUNT_AS_OF = re.compile(
    r'^as of (?:(?:[0-9]{1,2} )?[A-Za-z]{3,9} [0-9]{4}|[0-9]{4}(?:-[0-9]{2}){0,2}),\s+', re.I,
)
HEADCOUNT_POSSESSIVE_TEAM = re.compile(
    r"^(?P<owner>[\w&.-]+(?: [\w&.-]+){0,7})['’]s "
    rf'(?P<quantity>{HEADCOUNT_INTEGER}\+ team)(?= (?:brings together|works|operates|spans|is based)\b)',
    re.I,
)
HEADCOUNT_OTHER_POPULATION = (
    r'(?:(?:(?:PhD|doctoral|postgraduate|graduate|undergraduate|research) )?students'
    r'|(?:(?:independent|external|temporary) )?contractors|consultants|interns|apprentices|volunteers)'
)
HEADCOUNT_MIXED_SUFFIX = re.compile(
    r'^(?:'
    rf'(?:,? and |, )(?:{HEADCOUNT_MEASURE}|{HEADCOUNT_OTHER_POPULATION})\b'
    rf'|,? including (?:{HEADCOUNT_NUMBER} )?{HEADCOUNT_OTHER_POPULATION}\b'
    r'){1,4}',
    re.I,
)
HEADCOUNT_PLACE = r'(?-i:[A-Z][\w-]*(?: [A-Z][\w-]*){0,3})'
HEADCOUNT_GLOBAL_TEAM = re.compile(
    rf'(?:founded in {HEADCOUNT_PLACE}, )?'
    r'(?P<owner>(?-i:[A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,7})) has '
    rf'(?P<quantity>(?:(?:more than|over|at least) {HEADCOUNT_INTEGER}|{HEADCOUNT_INTEGER}\+) team members globally)'
    # An operations list can describe locations, but cannot absorb mixed populations.
    rf'(?:, with operations in (?!.*\b(?:{HEADCOUNT_MEASURE}|{HEADCOUNT_OTHER_POPULATION}|teams?)\b)'
    rf'{HEADCOUNT_PLACE}(?:(?:, (?:and )?| and ){HEADCOUNT_PLACE}){{0,7}})?'
    r'[.!]?',
    re.I,
)
API = 'https://www.wikidata.org/w/api.php'
PROPERTIES = {'P856':'official_website','P17':'country','P159':'headquarters','P571':'inception',
              'P112':'founder','P31':'instance_of','P452':'industry','P154':'logo_file','P127':'owned_by','P1128':'employees',
              'P2002':'x_username','P4264':'linkedin_id','P2088':'crunchbase_id'}

class CrawlError(Exception):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def normalize_request_url(url):
    """Encode raw path/query characters from HTML while rejecting control characters."""
    if any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise CrawlError('URL contains a control character')
    parts=urlsplit(url)
    # Owner policy: never retrieve robots files, even via followed links or
    # redirects. Decode only for comparison; preserve request URL semantics.
    path=parts.path
    for _ in range(16):
        decoded=unquote(path)
        if decoded==path: break
        path=decoded
    else:
        raise CrawlError('URL path encoding exceeds source-policy limit')
    segments=path.replace('\\','/').split('/')
    if any(segment.split(';',1)[0].rstrip(' .').casefold()=='robots.txt' for segment in segments):
        raise CrawlError('robots.txt access is disabled by source policy')
    return urlunsplit((parts.scheme,parts.netloc,
                       quote(parts.path,safe="/%:@!$&'()*+,;=-._~"),
                       quote(parts.query,safe="/%?:@!$&'()*+,;=-._~"),''))

class Transport:
    """Requests only curated HTTPS hostnames; cross-host redirects are reported."""
    def __init__(self, delay=1.0, timeout=12):
        self.delay=max(1.0, delay)
        self.timeout=timeout
        self.last={}
        self.stopped=set()
        self.opener=build_opener(NoRedirect())  # retains normal environment proxy settings

    def request(self, url, allowed_host=None, accept='text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.1', delay=None, redirect_guard=None, validators=None):
        """Fetch ``url``; ``validators`` optionally carries stored HTTP
        validators ({'etag': ..., 'last_modified': ...}) which are sent as
        If-None-Match / If-Modified-Since (issue #77). A 304 response is
        returned as (304, headers, b'', url) with no body to parse."""
        url=normalize_request_url(url)
        original=urlsplit(url)
        allowed_host=allowed_host or original.hostname
        for _ in range(6):
            parsed=urlsplit(url)
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.hostname.lower() != (allowed_host or '').lower() or parsed.port not in (None, 443)
                or parsed.hostname.lower() in ('localhost',) or parsed.hostname.lower().endswith('.local')):
                raise CrawlError('URL is not on the approved HTTPS host')
            try:
                ipaddress.ip_address(parsed.hostname)
            except ValueError:
                pass
            else:
                raise CrawlError('IP-literal URLs are not accepted')
            host=parsed.hostname.lower()
            if host in self.stopped:
                raise CrawlError('host paused after rate limit')
            try:
                addresses={entry[4][0] for entry in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
            except OSError as exc:
                raise CrawlError(f'DNS lookup failed: {exc}') from exc
            if not addresses or any(not ipaddress.ip_address(ip.split('%')[0]).is_global for ip in addresses):
                raise CrawlError('host resolved to a non-public address')
            wait=(delay or self.delay)-(time.monotonic()-self.last.get(host,0))
            if wait>0: time.sleep(wait)
            request_headers={'User-Agent':AGENT,'Accept':accept}
            if validators:
                etag=validators.get('etag'); last_modified=validators.get('last_modified')
                if isinstance(etag,str) and etag.strip(): request_headers['If-None-Match']=etag.strip()
                if isinstance(last_modified,str) and last_modified.strip(): request_headers['If-Modified-Since']=last_modified.strip()
            req=Request(url,headers=request_headers)
            self.last[host]=time.monotonic()
            try:
                response=self.opener.open(req,timeout=self.timeout)
            except HTTPError as exc:
                response=exc
            except (URLError, OSError, TimeoutError) as exc:
                raise CrawlError(f'request failed: {exc}') from exc
            with response:
                status=response.status
                headers=dict(response.headers.items())
                if status==429:
                    self.stopped.add(host)
                    raise CrawlError('rate limited (429); host paused for this run')
                if status==304:
                    return status,headers,b'',url
                if status in (301,302,303,307,308):
                    location=response.headers.get('Location')
                    if not location: raise CrawlError('redirect has no Location header')
                    next_url=normalize_request_url(urljoin(url,location))
                    destination=urlsplit(next_url)
                    if destination.scheme!='https' or destination.hostname!=allowed_host:
                        raise CrawlError('redirect leaves the approved HTTPS host')
                    if redirect_guard: redirect_guard(next_url)
                    url=next_url
                    validators=None  # validators belong to the original URL only
                    continue
                content=response.read(MAX_BYTES+1)
                if len(content)>MAX_BYTES: raise CrawlError('response exceeds size limit')
                return status,headers,content,url
        raise CrawlError('too many redirects')

ARTICLE_TYPES={'Article','NewsArticle','BlogPosting'}
MAX_DATE_ASSERTIONS=32
VOID_TAGS={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
HEAD_TAGS={'base','link','meta','script','style','title'}
INACTIVE_TAGS={'template','noscript','iframe','textarea','xmp','noembed','noframes'}


class ArticleMarkup:
    """Collect document metadata and dates owned by an explicit article item."""
    def __init__(self,source):
        self.source=evidence_url(source,source)
        self.frames=[]
        self.head_dates=[]
        self.scoped_dates=[]
        self.canonicals=set()
        self.og_urls=set()
        self.truncated=False
        self.depth_limited=False
        self.seen_head=False
        self.body_started=False

    @staticmethod
    def retain(values, assertion):
        if assertion in values: return True
        if len(values)>=MAX_DATE_ASSERTIONS: return False
        values.append(assertion)
        return True

    def start(self,tag,attrs):
        if self.source is None or self.depth_limited: return
        if self.frames and self.frames[-1][0]=='head' and tag not in HEAD_TAGS:
            self.end('head')
        if tag=='head':
            if self.seen_head or self.body_started or self.frames: return
            self.seen_head=True
        elif not self.frames and tag!='html':
            self.body_started=True
        if self.frames and self.frames[-1][0]=='head':
            key=(attrs.get('property') or attrs.get('name') or '').lower().strip()
            if tag=='meta' and key=='article:published_time':
                value=evidence_text(attrs.get('content'),100)
                if value and not self.retain(self.head_dates,{'field':key,'value':value}):
                    self.truncated=True
            if tag=='meta' and key=='og:url' and len(self.og_urls)<2:
                self.og_urls.add(evidence_url(attrs.get('content'),self.source))
            if tag=='link' and 'canonical' in attrs.get('rel','').lower().split() and len(self.canonicals)<2:
                url=evidence_url(attrs.get('href'),self.source)
                if url and urlsplit(url).hostname==urlsplit(self.source).hostname: self.canonicals.add(url)

        owner='itemscope' in attrs or tag=='article'
        scope=self.frames[-1][1] if self.frames else None
        if owner:
            # Plain articles and non-article items still break inherited scope.
            scope=None
            types=structured_types({'@type':attrs.get('itemtype','').split()})
            if 'itemscope' in attrs and types & ARTICLE_TYPES:
                itemid=attrs.get('itemid')
                subject=evidence_url(itemid,self.source)
                scope={'subject':subject,'ambiguous':bool(itemid and subject is None),'dates':[],'truncated':False}
        elif scope is not None:
            props=attrs.get('itemprop','').lower().split()
            if 'url' in props and tag in ('a','link','meta'):
                raw=attrs.get('content' if tag=='meta' else 'href')
                subject=evidence_url(raw,self.source)
                if subject is None or scope['subject'] not in (None,subject):
                    scope['ambiguous']=True
                scope['subject']=subject
            value=None
            if tag=='time' and ('datepublished' in props or 'pubdate' in attrs):
                value=attrs.get('datetime')
            elif tag=='meta' and 'datepublished' in props:
                value=attrs.get('content')
            value=evidence_text(value,100)
            if value and not self.retain(scope['dates'],{'field':f'html.{tag}.publication','value':value}):
                scope['truncated']=True

        if tag not in VOID_TAGS and (self.frames or owner or tag=='head'):
            if len(self.frames)>=128:
                self.frames.clear()
                self.truncated=True
                self.depth_limited=True
                return
            self.frames.append((tag,scope,owner))

    def end(self,tag):
        for index in range(len(self.frames)-1,-1,-1):
            name,scope,owner=self.frames[index]
            if name!=tag: continue
            del self.frames[index:]
            if (owner and scope is not None and scope['subject'] and not scope['ambiguous']
                and scope['subject'] in (self.source,self.canonical_hint())):
                if scope['truncated']: self.truncated=True
                for assertion in scope['dates']:
                    if not self.retain(self.scoped_dates,{**assertion,'subject_url':scope['subject']}):
                        self.truncated=True
            break

    def canonical_hint(self):
        return next(iter(self.canonicals)) if len(self.canonicals)==1 else None

    def evidence(self):
        canonical=self.canonical_hint()
        subjects={self.source,canonical}-{None}
        dates=[]
        if self.og_urls <= subjects:
            dates.extend({**assertion,'subject_url':self.source} for assertion in self.head_dates)
        dates.extend(row for row in self.scoped_dates if row['subject_url'] in subjects)
        return {'canonical_hint':canonical,'date_evidence':dates[:MAX_DATE_ASSERTIONS],
                'truncated':self.truncated or len(dates)>MAX_DATE_ASSERTIONS}


# The existing approved Startmate portfolio uses labelled headings inside
# company cards, rather than short anchor text. Keep this exception local
# to that source and path; a matching slug is not name evidence.
STARTMATE_HOST = 'www.startmate.com'
STARTMATE_CARD_PATH = re.compile(r'/portfolio-companies/[a-z0-9][a-z0-9-]{0,119}')


def startmate_portfolio_page(parts):
    return (parts.scheme == 'https' and parts.netloc == STARTMATE_HOST
            and parts.path in ('/portfolio', '/portfolio/'))


def startmate_portfolio_card(parts):
    return (parts.scheme == 'https' and parts.netloc == STARTMATE_HOST
            and not parts.query and not parts.fragment and STARTMATE_CARD_PATH.fullmatch(parts.path) is not None)


# Startmate's demo-day page lists the current accelerator cohort as
# Webflow cards (an h3 name and a one-line description, no per-company
# link — the only anchor is a mailto intro request). The page itself is
# therefore the candidate source, like the Airtree cards. The cohort is
# named only by the section eyebrow ("Winter '26 cohort"); it is carried
# as staged context in the curated relationship style, never published
# as a relationship until review.
STARTMATE_DEMODAY_CARD_LIMIT = 200
STARTMATE_COHORT_EYEBROW = re.compile(r"(Summer|Winter)\s*['’](\d{2})\s+cohort", re.I)


def startmate_demo_day_page(parts):
    return (parts.scheme == 'https' and parts.netloc == STARTMATE_HOST
            and parts.path in ('/demo-day', '/demo-day/')
            and not parts.query and not parts.fragment)


def startmate_cohort_relationship(label):
    """'Winter '26 cohort' → 'Winter 2026 accelerator cohort', else ''."""
    match = STARTMATE_COHORT_EYEBROW.fullmatch(' '.join(str(label).split()))
    if not match:
        return ''
    return f'{match.group(1).capitalize()} 20{match.group(2)} accelerator cohort'


# USV portfolio cards expose the company in logo alt text or a fallback
# heading. Their flattened anchors usually contain only funding context.
USV_HOST = 'www.usv.com'
USV_CARD_PATH = re.compile(r'/portfolio/company/[a-z0-9][a-z0-9-]{0,119}')
USV_CARD_ID = re.compile(r'company-[a-z0-9][a-z0-9-]{0,119}')
USV_NAME_EVIDENCE = ('portfolio-card-logo-alt', 'portfolio-card-heading')
USV_INVESTMENT_LABEL = re.compile(
    r'^(?:(?:pre[- ]?)?seed|series [a-z]|token|common|growth|incubation),?\s+\d{4}\b|^\d{4}$', re.I)


def usv_portfolio_path(parts):
    return (parts.scheme == 'https' and parts.netloc == USV_HOST
            and parts.path in ('/portfolio', '/portfolio/'))


def usv_portfolio_page(parts):
    return usv_portfolio_path(parts) and not parts.query and not parts.fragment


def usv_portfolio_card(parts):
    return (parts.scheme == 'https' and parts.netloc == USV_HOST and not parts.query
            and not parts.fragment and USV_CARD_PATH.fullmatch(parts.path) is not None)


def add_usv_name(names, raw, evidence):
    name = ' '.join(raw.split())
    if 2 <= len(name) <= 100 and not USV_INVESTMENT_LABEL.match(name) and len(names) < 2:
        # Keep the heading as the evidence when both labels agree.
        if name not in names or evidence == 'portfolio-card-heading':
            names[name] = evidence


# Airtree portfolio cards are clickable list items, not anchors: there is
# no per-company URL to attach evidence to, so the /companies page itself
# (including its "Load more" pagination variants) is the candidate source.
# Card text carries the name, a one-sentence description and a combined
# partnered stage+year string (kept un-split: a portfolio entry is not a
# funding round); the list view adds founded year and category columns.
AIRTREE_HOST = 'www.airtree.vc'
AIRTREE_PAGE_QUERY = re.compile(r'[^=&]+_page=[1-9][0-9]*')
AIRTREE_CARD_LIMIT = 500
AIRTREE_YEAR = re.compile(r'(?:19|20)\d{2}')


def airtree_portfolio_page(parts):
    return (parts.scheme == 'https' and parts.netloc == AIRTREE_HOST
            and parts.path in ('/companies', '/companies/') and not parts.fragment
            and (not parts.query or AIRTREE_PAGE_QUERY.fullmatch(parts.query) is not None))


class CompanyLocationMarkup:
    """Keep bounded visible text blocks and adjacent heading/value pairs."""

    headings = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'dt', 'th'}
    values = {'p', 'address', 'li', 'dd', 'td', 'div'}
    tags = headings | values
    excluded = INACTIVE_TAGS | {'head', 'script', 'style', 'blockquote', 'q', 'nav', 'svg'}

    def __init__(self):
        self.blocks = []
        self.stack = [{'tag': '', 'hidden': False, 'children': 0}]
        self.active = None
        self.stopped = False

    def start(self, tag, attrs):
        if self.stopped:
            return
        if len(self.stack) == 128 or len(self.blocks) == 512:
            self.stopped = True
            return
        parent = self.stack[-1]
        parent['children'] += 1
        hidden = (parent['hidden'] or tag in self.excluded or 'hidden' in attrs
                  or attrs.get('aria-hidden', '').lower() == 'true'
                  or bool(LOCATION_HIDDEN_STYLE.search(attrs.get('style', ''))))
        if tag in VOID_TAGS:
            if tag == 'br' and not hidden:
                self.data(' ')
            return
        frame = {'tag': tag, 'hidden': hidden, 'children': 0}
        self.stack.append(frame)
        if hidden:
            self.active = None
        elif tag in self.tags:
            self.active = frame
            frame.update(parent=parent, position=parent['children'], text='')

    def data(self, text):
        if self.stopped:
            return
        if self.active is not None:
            self.active['text'] += text[:max(0, 1001 - len(self.active['text']))]
        elif text.strip():
            self.stack[-1]['children'] += 1

    def end(self, tag):
        if self.stopped:
            return
        for index in range(len(self.stack) - 1, 0, -1):
            frame = self.stack[index]
            if frame['tag'] != tag:
                continue
            closed = self.stack[index:]
            del self.stack[index:]
            if any(self.active is item for item in closed):
                active, self.active = self.active, None
                if active is frame and len(active['text']) <= 1000:
                    text = ' '.join(active['text'].split())
                    if text:
                        self.blocks.append((tag, active['parent'], active['position'], text))
            break

    def excerpts(self):
        previous = None
        for tag, parent, position, text in self.blocks:
            yield text
            if (previous and tag in self.values and previous[0] is parent
                    and previous[1] + 1 == position and len(text) <= 160):
                yield previous[2].rstrip(':') + ': ' + text
            previous = (parent, position, text) if tag in self.headings else None


ADVANCED_NAV_PRESS = 'https://www.advancednavigation.com/press-kit/'
PRESS_PORTRAIT_EVENT_LIMIT = 240
MERCHMIX_PRESS = 'https://merchmix.co/press'
MERCHMIX_PRESS_LINKS = {
    'EIN Presswire (original release)': (
        'www.einpresswire.com', re.compile(r'/article/[0-9]{9}/merchmix-[a-z0-9-]+')),
    'Retail Technology Innovation Hub, Innovation of the Week': (
        'retailtechinnovationhub.com',
        re.compile(r'/home/[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}/'
                   r'retail-technology-innovation-of-the-week-[a-z0-9-]*-merchmix-[a-z0-9-]+')),
}


class MerchmixPressMarkup:
    """Source-specific visible anchor bindings, not a frontier or article parser."""

    def __init__(self):
        self.frames = []
        self.links = {}
        self.stopped = False

    def start(self, tag, attrs):
        if self.stopped or tag in VOID_TAGS:
            return
        if len(self.frames) == 128:
            self.stopped = True
            return
        parent = self.frames[-1] if self.frames else {}
        hidden = (parent.get('hidden') or tag in CompanyLocationMarkup.excluded | {'header', 'footer', 'aside'}
                  or 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(attrs.get('style', '')))
        main = parent.get('main') or tag == 'main'
        coverage = parent.get('coverage') or (main and tag == 'section' and attrs.get('id') == 'coverage')
        in_row = coverage and (parent.get('in_row') or tag == 'li')
        frame = {'tag': tag, 'hidden': hidden, 'main': main, 'coverage': coverage, 'in_row': in_row}
        if tag == 'a' and in_row and not hidden:
            frame.update(href=attrs.get('href', ''), label='')
        self.frames.append(frame)

    def data(self, value):
        if self.stopped or not self.frames or self.frames[-1]['hidden']:
            return
        for frame in reversed(self.frames):
            if frame['tag'] == 'a':
                if 'label' in frame:
                    frame['label'] += value[:max(0, 161-len(frame['label']))]
                break

    def end(self, tag):
        if self.stopped:
            return
        for i in range(len(self.frames)-1, -1, -1):
            frame = self.frames[i]
            if frame['tag'] != tag:
                continue
            del self.frames[i:]
            if len(self.links) >= 12 or 'label' not in frame:
                break
            label = ' '.join(frame['label'].split())
            rule = MERCHMIX_PRESS_LINKS.get(label)
            url = frame['href']
            if rule and evidence_url(url, MERCHMIX_PRESS) == url:
                parts = urlsplit(url)
                host, article_path = rule
                if parts.netloc == host and article_path.fullmatch(parts.path):
                    self.links[url] = label
            break


CRCP_RESULTS = ('https://business.gov.au/grants-and-programs/cooperative-research-centres-'
                'projects-crcp-grants/crc-projects-selection-round-outcomes')
CRCP_LEGACY_ROLL_TO_ROLL = 'Roll-to-roll production of ultra-low cost perovskite cells'
CRCP_LEGACY_PARTNERS = ('Greatcell Energy Limited', 'Queensland University of Technology', 'First Graphene Limited')
CRCP_HALOCELL_PROJECT = 'Sovereign manufacturing of lead-free perovskite solar modules'
CRCP_HALOCELL_NAMES = ('Halocell Energy Limited', 'Halocell Energy Ltd')
CRCP_HEADERS = {
    14: ('Title', 'Partners*', 'Description', 'Start/End Date', 'Total Grant Amount', 'Total Project Value'),
    17: ('Title', 'Partners*', 'Description', 'Start/End Date', 'Total Grant Amount', 'Total Project Value'),
    19: ('Title', 'Partners*', 'Project description', 'Start/End Date**', 'Total Grant Amount', 'Total Project Value'),
}
# Bind to already reviewed projects, not every recipient on the government page.
CRCP_REVIEWED_PROJECTS = {
    14: ((CRCP_LEGACY_ROLL_TO_ROLL, CRCP_LEGACY_PARTNERS[0]),),
    17: (('Perio-Detect: AI-Powered Support Tool for Periodontal Screening', 'Eyes Of AI Pty Ltd'),),
    19: (
        ('AI-enabled quantum sensors for low-cost and portable magnetic brain imaging', 'Q-CTRL Pty Ltd'),
        ('Agentic AI for Hospital Workflow Automation: Admission to Discharge', 'Facere Australia Pty Ltd'),
        ('AgriGuard: Agentic AI for Commodities Export Compliance', 'Originsnext Pty Ltd'),
        (CRCP_HALOCELL_PROJECT, CRCP_HALOCELL_NAMES[0]),
    ),
}


class VisibleGrantTableParser(HTMLParser):
    """Collect bounded text only from a grantor-specific visible table scope."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.frames = []
        self.containers = []
        self.stopped = False

    def handle_starttag(self, tag, attributes):
        if self.stopped:
            return
        a = {key: value or '' for key, value in attributes}
        p = self.frames[-1] if self.frames else {}
        classes = a.get('class', '').split()
        hidden = (p.get('hidden') or tag in CompanyLocationMarkup.excluded | {'header', 'footer', 'aside'}
                  or 'hidden' in a or a.get('aria-hidden', '').lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(a.get('style', '')))
        if tag in VOID_TAGS:
            if tag == 'br' and not hidden and p.get('capture') is not None and len(p['capture']) < 100:
                p['capture'].append('\n')
            return
        if len(self.frames) == 128:
            self.stopped = True
            return
        frame = dict(tag=tag, hidden=hidden, capture=None if hidden else p.get('capture'),
                     main=p.get('main') or tag == 'main')
        self.grant_scope(tag, a, classes, p, frame)
        if not hidden and tag in ('thead', 'tbody') and 'table_rows' in p:
            frame['section_rows'] = p['table_rows']
        if not hidden and tag == 'tr' and 'section_rows' in p:
            frame.update(row_owner=p['section_rows'], cells=[])
        if tag in ('th', 'td') and 'cells' in p:
            frame.update(cell_owner=p['cells'], capture=[],
                         cell_valid=not hidden and not {'colspan', 'rowspan'} & a.keys())
        self.frames.append(frame)

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, value):
        if self.stopped or not self.frames:
            return
        text = self.frames[-1].get('capture')
        if text is not None and len(text) < 100:
            text.append(re.sub(r'[\r\n]', ' ', value[:512]))

    def handle_endtag(self, tag):
        if self.stopped:
            return
        for i in range(len(self.frames)-1, -1, -1):
            f = self.frames[i]
            if f['tag'] != tag:
                continue
            proper_close = i == len(self.frames)-1
            del self.frames[i:]
            if 'cell_owner' in f and len(f['cell_owner']) < 7:
                f['cell_owner'].append((tag, ''.join(f['capture'])) if proper_close and f['cell_valid'] else None)
            elif 'row_owner' in f and len(f['row_owner']) < 301:
                f['row_owner'].append(f['cells'] if proper_close else [])
            elif 'caption_owner' in f and len(f['caption_owner']['headings']) < 2:
                f['caption_owner']['headings'].append(' '.join(''.join(f['capture']).split()) if proper_close else '')
            elif 'table_owner' in f and len(f['table_owner']['tables']) < 2:
                f['table_owner']['tables'].append(f['table_rows'] if proper_close else [])
            elif 'container' in f and proper_close:
                if len(self.containers) == 64:
                    self.stopped = True
                else:
                    self.containers.append(f['container'])
            break

class CrcpGrantTableParser(VisibleGrantTableParser):
    def grant_scope(self, tag, attrs, classes, p, frame):
        if frame['hidden']:
            return
        if tag == 'div':
            if frame['main'] and 'table-container' in classes:
                frame['container'] = {'headings': [], 'legacy_heading': [], 'tables': []}
            elif 'container' in p:
                if 'table-caption' in classes:
                    frame['caption'] = p['container']
                if 'table-styled' in classes:
                    frame['table_wrapper'] = p['container']
                    if 'table-collapse' in classes and attrs.get('data-testid') == 'table-collapse':
                        frame['legacy_caption'] = p['container']
        if tag == 'h2' and 'caption' in p:
            frame.update(caption_owner=p['caption'], capture=[])
        if tag == 'h2' and 'legacy_caption' in p:
            frame.update(caption_owner={'headings': p['legacy_caption']['legacy_heading']}, capture=[])
        if tag == 'table' and 'table_wrapper' in p:
            frame.update(table_owner=p['table_wrapper'], table_rows=[])

    def evidence(self):
        if self.stopped:
            return []
        output = []
        for round_number, projects in CRCP_REVIEWED_PROJECTS.items():
            caption = f'Successful CRC Projects Round {round_number}'
            legacy = round_number == 14
            caption_key = 'legacy_heading' if legacy else 'headings'
            owners = [c for c in self.containers if caption in c[caption_key]]
            if len(owners) != 1 or owners[0][caption_key] != [caption] or len(owners[0]['tables']) != 1:
                continue
            rows = owners[0]['tables'][0]
            expected_header = [('th', k) for k in CRCP_HEADERS[round_number]]
            if not 1 < len(rows) <= 300:
                continue
            header = ([(cell[0], cell[1].strip()) if cell else None for cell in rows[0]]
                      if legacy else rows[0])
            if header != expected_header:
                continue
            for title, legal_name in projects:
                matching = [row for row in rows[1:] if row and row[0] and row[0][0] == 'td'
                            and (row[0][1].strip() if legacy else row[0][1]) == title]
                if len(matching) != 1 or len(matching[0]) != len(expected_header):
                    continue
                row = matching[0]
                if any(cell is None or cell[0] != 'td' for cell in row):
                    continue
                partners = [' '.join(v.split()) for v in row[1][1].splitlines() if v.strip()]
                # The publisher specifies that the first listed partner is the lead.
                if legacy:
                    # This exact source cell omits a <br> after Greatcell Energy Limited.
                    # The named QUT project partner corroborates the boundary independently.
                    first, second, third = CRCP_LEGACY_PARTNERS
                    if tuple(partners) == (f'{first} {second}', third):
                        partners = list(CRCP_LEGACY_PARTNERS)
                    if tuple(partners) != CRCP_LEGACY_PARTNERS:
                        continue
                lead_names = CRCP_HALOCELL_NAMES if title == CRCP_HALOCELL_PROJECT else (legal_name,)
                if not partners or partners[0] not in lead_names or len(partners) > 15:
                    continue
                if title == CRCP_HALOCELL_PROJECT and any(name in lead_names for name in partners[1:]):
                    continue
                raw_amounts = [row[4][1].strip(), row[5][1].strip()]
                if not all(re.fullmatch(r'\$[1-9][0-9]{0,2}(?:,[0-9]{3}){0,2}', v) for v in raw_amounts):
                    continue
                grant, total = (int(v[1:].replace(',', '')) for v in raw_amounts)
                period = ' '.join(row[3][1].split())
                date_pattern = r'\d{1,2} [A-Za-z]{3,4} \d{4}'
                if grant > total or not re.fullmatch(date_pattern + r' [–-] ' + date_pattern, period):
                    continue
                output.append(dict(kind='public-grant-selection', programme_round=round_number,
                                   project_title=title, lead_partner=partners[0], other_project_partners=partners[1:],
                                   grant_amount=grant, total_project_value=total, currency='AUD',
                                   project_period_as_listed=period, source_url=CRCP_RESULTS, review_required=True))
        return output


WA_FHRI_NOTICE = ('https://fhrifund.health.wa.gov.au/News-and-Events/2022/06/20/'
                  'Investment-in-innovation-projects-to-improve-mental-health-in-children-and-young-people')
WA_FHRI_PROGRAMME = 'Innovation Challenge 2021: Child and Youth Mental Health'
WA_FHRI_STAGE = ('More than $547,000 has been awarded to 11 innovation projects across Australia '
                 f'through Stage 1 of the {WA_FHRI_PROGRAMME} program.')
WA_FHRI_HEADERS = ('Innovation Lead', 'Responsible Entity', 'Innovation Feasibility Activity Title', 'Funding Awarded')
WA_FHRI_GHEORG = ('Louise Metcalf', 'Gheorg Pty Ltd',
                  'An AI enhanced mental health care app, delivering a collaborative, '
                  'measurement based, dynamic care system for children')


class WaFhriGrantTableParser(VisibleGrantTableParser):
    """Read only the WA notice's visible Stage 1 table and reviewed row."""

    def __init__(self):
        super().__init__()
        self.regions = 0
        self.conflicting_canonical = False

    def handle_starttag(self, tag, attributes):
        if tag == 'link' and self.frames and self.frames[-1]['tag'] == 'head':
            attrs = {key: value or '' for key, value in attributes}
            if 'canonical' in attrs.get('rel', '').casefold().split():
                href = attrs.get('href')
                try:
                    matches_notice = bool(href) and urljoin(WA_FHRI_NOTICE, href) == WA_FHRI_NOTICE
                except ValueError:
                    matches_notice = False
                if not matches_notice:
                    self.conflicting_canonical = True
        super().handle_starttag(tag, attributes)

    def grant_scope(self, tag, attrs, classes, parent, frame):
        if frame['hidden']:
            return
        if tag == 'div' and attrs.get('id') == 'divMainContent' and attrs.get('role') == 'main':
            frame['wa_main'] = True
        elif tag == 'div' and 'news-content' in classes and any(f.get('wa_main') for f in self.frames):
            frame['wa_article'] = True
        elif tag == 'span' and attrs.get('id') == 'newsContent' and parent.get('wa_article'):
            self.regions += 1
            frame['container'] = {'headings': [], 'tables': [], 'invalid': False}
        elif tag == 'p' and 'container' in parent and not parent['container']['headings']:
            frame.update(caption_owner=parent['container'], capture=[])
        elif tag == 'table' and 'container' in parent:
            owner = parent['container']
            if owner['headings'] != [WA_FHRI_STAGE]:
                owner['invalid'] = True
            frame.update(table_owner=owner, table_rows=[])
        elif tag == 'table' and any('table_rows' in f for f in self.frames):
            for f in reversed(self.frames):
                if 'table_owner' in f:
                    f['table_owner']['invalid'] = True
                    break

    def evidence(self):
        if self.stopped or self.conflicting_canonical or self.regions != 1 or len(self.containers) != 1:
            return []
        owner, = self.containers
        if owner['invalid'] or len(owner['tables']) != 1:
            return []
        rows, = owner['tables']
        rows = [[(cell[0], ' '.join(cell[1].split())) if cell else None for cell in row] for row in rows]
        if not 1 < len(rows) <= 30 or rows[0] != [('td', h) for h in WA_FHRI_HEADERS]:
            return []
        matches = [r for r in rows[1:] if len(r) >= 2 and r[1] == ('td', WA_FHRI_GHEORG[1])]
        if len(matches) != 1 or matches[0] != [('td', v) for v in (*WA_FHRI_GHEORG, '$50,000')]:
            return []
        lead, recipient, activity = WA_FHRI_GHEORG
        return [dict(kind='public-grant-selection', programme=WA_FHRI_PROGRAMME, programme_stage=1,
                     innovation_lead=lead, responsible_entity=recipient, activity_title=activity,
                     grant_amount=50000, currency='AUD', source_url=WA_FHRI_NOTICE, review_required=True)]


# Deliberately narrow issuer-card shape. Free-text mentions (including
# "assistant to the founder") and anchor titles/ARIA alone are not cards.
FOUNDER_CARD_LABEL = re.compile(
    r'(?P<name>[^<>&,]{2,100}?)(?:, PhD)? '
    r'(?:(?:CEO|CTO|COO|CPO|CSO) (?:&|and) )?(?:Co[- ]Founder|Founder)', re.I
)
FOUNDER_CARD_LIMIT = 80


TERRIA_AUTHOR_ARTICLE = 'https://terria.com/insights/blog-post-from-code-to-collaboration'


class TerriaAuthorMarkup:
    """Bind the name, founder role and link from one visible publisher byline."""

    def __init__(self):
        self.frames = []
        self.cards = []
        self.invalid = False

    def start(self, tag, attrs):
        if self.invalid or tag in VOID_TAGS:
            return
        if len(self.frames) >= 128:
            self.invalid = True
            return
        parent = self.frames[-1] if self.frames else {}
        hidden = (parent.get('hidden') or tag in CompanyLocationMarkup.excluded | {'header', 'footer', 'aside'}
                  or 'hidden' in attrs or attrs.get('aria-hidden', '').lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(attrs.get('style', '')))
        card = parent.get('card')
        classes = attrs.get('class', '').split()
        owner = (tag == 'div' and 'blog-item-author-profile-wrapper' in classes
                 and attrs.get('data-content-field') == 'author')
        if owner and not hidden:
            if card is not None or len(self.cards) >= 2:
                self.invalid = True
                return
            card = {'name': [], 'role': [], 'link': []}
        frame = {'tag': tag, 'hidden': hidden, 'card': card, 'owner': owner and not hidden}
        frame['bio'] = parent.get('bio') or ('author-bio' in classes and tag == 'div')
        field = ('name' if tag == 'span' and 'author-name' in classes
                 else 'role' if tag == 'strong' and parent.get('bio')
                 else 'link' if tag == 'a' and 'author-website' in classes else None)
        if card is not None and not hidden and field:
            frame.update(field=field, content='', href=attrs.get('href', ''))
        self.frames.append(frame)

    def data(self, value):
        if self.invalid or not self.frames or self.frames[-1]['hidden']:
            return
        for frame in reversed(self.frames):
            if 'field' in frame:
                frame['content'] += value[:max(0, 241-len(frame['content']))]
                break

    def end(self, tag):
        if self.invalid:
            return
        for i in range(len(self.frames)-1, -1, -1):
            frame = self.frames[i]
            if frame['tag'] != tag:
                continue
            del self.frames[i:]
            if 'field' in frame:
                values = frame['card'][frame['field']]
                if len(values) >= 2:
                    self.invalid = True
                    return
                value = ' '.join(frame['content'].split())
                values.append((value, frame['href']) if frame['field'] == 'link' else value)
            if frame['owner']:
                self.cards.append(frame['card'])
            break

    def observation(self):
        if self.invalid or self.frames or len(self.cards) != 1:
            return None
        card = self.cards[0]
        if (card['name'] != ['Ana Belgun'] or card['role'] != ['Co-Founder/CEO']
                or len(card['link']) != 1 or card['link'][0][0] != card['link'][0][1]):
            return None
        raw = card['link'][0][1]
        if terria_author_profile(raw):
            return {'url': raw, 'text': 'Ana Belgun Co-Founder', 'binding': 'terria-author-byline'}
        return None


AMBROOK_PRESS = 'https://ambrook.com/press'
AMBROOK_PRESS_ROLE = frozenset({'Co-Founder & CEO', 'Co-Founder & Head of Design', 'Co-Founder & Head of Product'})


def ambrook_press_profile(raw):
    """Only remove the exact issuer ref marker from this known link shape."""
    if not isinstance(raw, str) or not re.fullmatch(
            r'https://www[.]linkedin[.]com/in/[A-Za-z0-9-]+/\?ref=ambrook', raw):
        return None
    return founder_card_profile(raw.removesuffix('?ref=ambrook'))


class AmbrookPressMarkup(HTMLParser):
    """Read an exact visible press card: linked H3, then its sibling role P."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.frames = []
        self.cards = []
        self.invalid = False

    def handle_starttag(self, tag, attributes):
        if self.invalid or tag in VOID_TAGS:
            return
        if len(self.frames) >= 128:
            self.invalid = True
            return
        attrs = dict(attributes)
        parent = self.frames[-1] if self.frames else {}
        hidden = (parent.get('hidden') or tag in CompanyLocationMarkup.excluded | {'header', 'footer', 'aside', 'nav'}
                  or 'hidden' in attrs or (attrs.get('aria-hidden') or '').lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(attrs.get('style') or ''))
        frame = {'tag': tag, 'hidden': hidden}
        if not hidden:
            if 'fields' in parent and len(parent['fields']) < 3:
                parent['fields'].append(frame)
            if tag == 'div':
                frame['fields'] = []
            elif tag == 'h3' and parent.get('tag') == 'div':
                frame['links'] = []
            elif tag == 'a' and 'links' in parent and len(parent['links']) < 2:
                hrefs = [value for key, value in attributes if key == 'href']
                frame.update(href=(hrefs[0] or '') if len(hrefs) == 1 else '', content='')
                parent['links'].append(frame)
            elif tag == 'p' and parent.get('tag') == 'div':
                frame['content'] = ''
        self.frames.append(frame)

    def handle_data(self, value):
        if self.invalid or not self.frames or self.frames[-1]['hidden']:
            return
        for frame in reversed(self.frames):
            if 'content' in frame:
                frame['content'] += value[:max(0, 241 - len(frame['content']))]
                break

    def handle_endtag(self, tag):
        if self.invalid or tag in VOID_TAGS:
            return
        for i in range(len(self.frames) - 1, -1, -1):
            frame = self.frames[i]
            if frame['tag'] == tag:
                break
        else:
            return
        if i != len(self.frames) - 1:
            # Do not bind a name/role across an unclosed child.
            for ancestor in self.frames:
                ancestor['malformed'] = True
            del self.frames[i:]
            return
        self.frames.pop()
        fields = frame.get('fields', ())
        if (frame.get('malformed') or len(fields) != 2
                or [child['tag'] for child in fields] != ['h3', 'p']):
            return
        links = fields[0].get('links', ())
        role = ' '.join(fields[1].get('content', '').split())
        if len(links) != 1 or role not in AMBROOK_PRESS_ROLE:
            return
        raw = links[0]['href']
        label = ' '.join(links[0]['content'].split()) + ' Co-Founder'
        if ambrook_press_profile(raw) and FOUNDER_CARD_LABEL.fullmatch(label):
            if len(self.cards) >= FOUNDER_CARD_LIMIT:
                self.invalid = True
            else:
                self.cards.append({'url': raw, 'text': label, 'observed_role': role,
                                   'binding': 'ambrook-press-card'})


_SRCSET_SPACE = ' \t\n\f\r'
_SRCSET_URL = re.compile(r'[^ \t\n\f\r]+')
_SRCSET_DESCRIPTOR = re.compile(r'(?:[0-9]+w|(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?x)')


def logo_srcset_urls(value):
    """Yield at most eight URL tokens; commas inside a URL are not separators.

    This is a conservative subset of HTML srcset parsing for logo evidence,
    not browser image selection. Keep the previous no-data-srcset policy.
    """
    if 'data:' in value.lower():
        return
    pos = 0
    for _ in range(8):
        while pos < len(value) and value[pos] in _SRCSET_SPACE + ',':
            pos += 1
        match = _SRCSET_URL.match(value, pos)
        if not match:
            return
        raw = match[0]
        pos = match.end()
        if raw.endswith(','):
            yield raw.rstrip(',')
            continue
        start = pos
        parens = 0
        while pos < len(value):
            char = value[pos]
            if char == ',' and not parens:
                break
            if char == '(':
                parens += 1
            elif char == ')' and parens:
                parens -= 1
            pos += 1
        descriptor = value[start:pos].strip(_SRCSET_SPACE)
        if not descriptor or _SRCSET_DESCRIPTOR.fullmatch(descriptor):
            yield raw
        pos += 1


class PageParser(HTMLParser):
    def __init__(self,base,*,company_locations=False,company_name=None):
        super().__init__(convert_charrefs=True); self.base=base; self.meta={}; self.links=[]; self.headings=[]
        self.title=''; self.lang=''; self._captures=[]; self._contexts=[]; self._heading_links=[]; self._hidden=0
        self._inactive=[]
        self._ld=False; self._ldbuf=[]; self.structured=[]; self.text=[]; self.logo_images=[]; self.images=[]
        self.paragraphs = []
        self.founder_cards = []
        self._company_page = company_locations
        self._founder_hidden = []
        self._brand_regions=[]; self._anchor_homes=[]; self._footer_depth=0
        self.company_social_icons=[]
        self.reviewed_company_footer_icons = []
        self._reviewed_footer_company = (base, company_name if isinstance(company_name, str) else None)
        self._issuer_social_footer = (base == LEARNING360_SOCIAL_HOME and isinstance(company_name, str)
                                      and company_name.casefold() == '360learning')
        self.tables=[]; self._table_depth=0; self._table=None; self._row=None; self._cell=None
        self.article_markup=ArticleMarkup(base)
        self.terria_author = TerriaAuthorMarkup() if base == TERRIA_AUTHOR_ARTICLE and company_locations else None
        self.press_markup = MerchmixPressMarkup() if base == MERCHMIX_PRESS and company_locations else None
        self.press_portrait_events = [] if base == ADVANCED_NAV_PRESS and company_locations else None
        self.location_markup = CompanyLocationMarkup() if company_locations else None
        self._startmate_portfolio = startmate_portfolio_page(urlsplit(base))
        self.startmate_card_names = {}
        self._usv_portfolio = usv_portfolio_page(urlsplit(base))
        self._usv_invisible = []
        self.usv_card_names = {}
        self._usv_pending_stream = False
        self._usv_in_main = False
        self._usv_stream_boundaries = 0
        self._usv_stream_segments = 0
        self._usv_stream_div_depth = 0
        self.usv_stream_card_names = {}
        self._airtree_portfolio = airtree_portfolio_page(urlsplit(base))
        self.airtree_cards = []
        self._airtree_card = None
        self._airtree_stack = []
        self._airtree_capture = None
        self._startmate_demo_day = startmate_demo_day_page(urlsplit(base))
        self.startmate_demoday_cards = []
        self.startmate_demoday_cohort = ''
        self._demoday_card = None
        self._demoday_stack = []
        self._demoday_capture = None

    def _press_portrait_event(self, event):
        events = self.press_portrait_events
        if events is not None and len(events) <= PRESS_PORTRAIT_EVENT_LIMIT:
            events.append(event)

    def handle_comment(self, data):
        self._usv_pending_stream = (self._usv_portfolio and self._usv_in_main and not self._inactive and not self._hidden
                                    and not self._usv_invisible and data == '$?')

    def usv_company_names(self, url):
        names = self.usv_card_names.get(url, {}).copy()
        if self._usv_stream_boundaries == self._usv_stream_segments == 1:
            for name, evidence in self.usv_stream_card_names.get(url, {}).items():
                add_usv_name(names, name, evidence)
        return names

    # --- Airtree Webflow CMS cards (list items, never anchors) ---
    def _airtree_start(self, tag, a):
        if tag in VOID_TAGS:
            return
        classes = a.get('class', '').split()
        if self._airtree_card is None:
            if ('portfolio-item' in a or any(c.startswith('portfolio-cards') for c in classes)) \
                    and 'hidden' not in a and a.get('aria-hidden', '').lower() != 'true':
                self._airtree_card = {'name': '', 'description': '', 'partnered': '',
                                      'category': '', 'list_labels': []}
                self._airtree_stack = [{'tag': tag, 'view': None}]
            return
        view = None
        if 'portfolio-gridview' in classes:
            view = 'grid'
        elif 'portfolio-listview' in classes:
            view = 'list'
        self._airtree_stack.append({'tag': tag, 'view': view})
        if self._airtree_capture is not None:
            if tag == self._airtree_capture['tag']:
                self._airtree_capture['nested'] += 1
            return
        if 'hidden' in a or a.get('aria-hidden', '').lower() == 'true':
            return
        current_view = next((f['view'] for f in reversed(self._airtree_stack) if f['view']), None)
        field = None
        if a.get('fs-cmsfilter-field') == 'name':
            field = 'name'
        elif a.get('fs-cmsfilter-field') == 'sector':
            field = 'category'
        elif current_view == 'list' and 'text-labels-medium' in classes:
            field = 'list_label'
        elif 'text-labels-small' in classes and 'is-p' in classes:
            field = 'description'
        elif 'text-labels-small' in classes and 'ch40' in classes:
            field = 'partnered'
        if field is not None:
            self._airtree_capture = {'tag': tag, 'field': field, 'text': [], 'nested': 0}

    def _airtree_data(self, data):
        if self._airtree_capture is not None and len(self._airtree_capture['text']) < 100:
            self._airtree_capture['text'].append(data[:500])

    def _airtree_end(self, tag):
        if self._airtree_card is None:
            return
        capture = self._airtree_capture
        if capture is not None and tag == capture['tag']:
            if capture['nested']:
                capture['nested'] -= 1
            else:
                value = ' '.join(' '.join(capture['text']).split())[:400]
                if capture['field'] == 'list_label':
                    if value:
                        self._airtree_card['list_labels'].append(value)
                elif value and not self._airtree_card[capture['field']]:
                    self._airtree_card[capture['field']] = value
                self._airtree_capture = None
        for index in range(len(self._airtree_stack) - 1, -1, -1):
            if self._airtree_stack[index]['tag'] == tag:
                del self._airtree_stack[index:]
                break
        else:
            return
        if not self._airtree_stack:
            card, self._airtree_card = self._airtree_card, None
            self._airtree_capture = None
            labels = card.pop('list_labels')
            for label in labels:
                if not card.get('founded') and AIRTREE_YEAR.fullmatch(label):
                    card['founded'] = label
                elif not card['partnered'] and not AIRTREE_YEAR.fullmatch(label):
                    card['partnered'] = label
            card.setdefault('founded', '')
            if len(self.airtree_cards) < AIRTREE_CARD_LIMIT:
                self.airtree_cards.append(card)

    # --- Startmate demo-day cohort cards (headings, never anchors) ---
    def _demoday_start(self, tag, a):
        if tag in VOID_TAGS:
            return
        classes = a.get('class', '').split()
        if self._demoday_card is None:
            if 'dd-card' in classes and 'hidden' not in a \
                    and a.get('aria-hidden', '').lower() != 'true':
                self._demoday_card = {'name': '', 'description': ''}
                self._demoday_stack = [{'tag': tag}]
                return
            if self._demoday_capture is None and 'dd-eyebrow-blue' in classes:
                self._demoday_capture = {'tag': tag, 'field': 'cohort', 'text': [], 'nested': 0}
            return
        self._demoday_stack.append({'tag': tag})
        if self._demoday_capture is not None:
            if tag == self._demoday_capture['tag']:
                self._demoday_capture['nested'] += 1
            return
        if 'hidden' in a or a.get('aria-hidden', '').lower() == 'true':
            return
        field = None
        if tag == 'h3' and 'dd-card-co' in classes:
            field = 'name'
        elif tag == 'p' and 'dd-card-what' in classes:
            field = 'description'
        if field is not None:
            self._demoday_capture = {'tag': tag, 'field': field, 'text': [], 'nested': 0}

    def _demoday_data(self, data):
        if self._demoday_capture is not None and len(self._demoday_capture['text']) < 100:
            self._demoday_capture['text'].append(data[:500])

    def _demoday_end(self, tag):
        capture = self._demoday_capture
        if capture is not None and tag == capture['tag']:
            if capture['nested']:
                capture['nested'] -= 1
            else:
                value = ' '.join(' '.join(capture['text']).split())[:400]
                if capture['field'] == 'cohort':
                    # The eyebrow class labels every section; only a real
                    # cohort label ("Winter '26 cohort") is kept, first wins.
                    if value and not self.startmate_demoday_cohort \
                            and startmate_cohort_relationship(value):
                        self.startmate_demoday_cohort = value
                elif self._demoday_card is not None and value \
                        and not self._demoday_card[capture['field']]:
                    self._demoday_card[capture['field']] = value
                self._demoday_capture = None
        if self._demoday_card is None:
            return
        for index in range(len(self._demoday_stack) - 1, -1, -1):
            if self._demoday_stack[index]['tag'] == tag:
                del self._demoday_stack[index:]
                break
        else:
            return
        if not self._demoday_stack:
            card, self._demoday_card = self._demoday_card, None
            self._demoday_capture = None
            if len(self.startmate_demoday_cards) < STARTMATE_DEMODAY_CARD_LIMIT:
                self.startmate_demoday_cards.append(card)

    def handle_starttag(self,tag,attrs):
        tag=tag.lower()
        if self.location_markup is not None:
            self.location_markup.start(tag, {key: value or '' for key, value in attrs})
        if self.press_markup is not None:
            self.press_markup.start(tag, {key: value or '' for key, value in attrs})
        if self.terria_author is not None:
            self.terria_author.start(tag, {key: value or '' for key, value in attrs})
        if self._usv_pending_stream:
            if tag == 'template' and dict(attrs).get('id') == 'B:0':
                self._usv_stream_boundaries += 1
            self._usv_pending_stream = False
        # Preserve nested template boundaries. Other inactive containers are
        # treated as raw fallback text until their own closing tag.
        if tag in INACTIVE_TAGS and (not self._inactive or self._inactive[-1]=='template'):
            self._inactive.append(tag)
        if self._inactive: return
        a={k.lower():(v or '') for k,v in attrs}
        if self._usv_portfolio:
            # The witnessed index has a single paired React suspense
            # placeholder and a streamed HTML segment. This is structural
            # provenance for unreviewed labels, not JS execution or a DOM read.
            if tag == 'main': self._usv_in_main = True
            stream_segment = (not self._usv_in_main and tag == 'div' and a.get('id') == 'S:0' and 'hidden' in a
                              and a.get('aria-hidden', '').lower() != 'true'
                              and not self._usv_invisible and not self._usv_stream_div_depth
                              and not self._hidden)
            if stream_segment:
                self._usv_stream_segments += 1
            if tag == 'div' and (stream_segment or self._usv_stream_div_depth):
                self._usv_stream_div_depth += 1
            visible = (not self._usv_invisible and ('hidden' not in a or stream_segment)
                       and a.get('aria-hidden', '').lower() != 'true')
            if not visible and tag not in VOID_TAGS:
                self._usv_invisible.append(tag)
            if visible and not self._hidden and tag == 'img':
                anchor = next((c for c in reversed(self._captures) if c['tag'] == 'a'), {})
                names = anchor.get('usv_names')
                alt = ' '.join(a.get('alt', '').split())
                if names is not None and alt.lower().endswith(' logo'):
                    add_usv_name(names, alt[:-5], 'portfolio-card-logo-alt')
        if self._airtree_portfolio:
            self._airtree_start(tag, a)
        if self._startmate_demo_day:
            self._demoday_start(tag, a)
        if (self._company_page and tag not in VOID_TAGS
                and (self._founder_hidden or 'hidden' in a or a.get('aria-hidden', '').lower() == 'true')):
            self._founder_hidden.append(tag)
        if not self._hidden: self.article_markup.start(tag,a)
        if tag=='html': self.lang=a.get('lang','')[:40]
        if tag=='meta':
            key=(a.get('property') or a.get('name') or a.get('itemprop') or '').lower(); val=a.get('content','').strip()
            if key and val and key not in self.meta: self.meta[key]=val[:2000]
        if tag=='link' and a.get('href'):
            try:
                linked_url = urljoin(self.base, a['href'])
            except ValueError:
                pass  # Malformed head links are not URLs or crawl observations.
            else:
                self.links.append({'rel': a.get('rel', '').lower(), 'url': linked_url})
        if tag in ('header','nav'): self._brand_regions.append(tag)
        if tag=='footer': self._footer_depth+=1
        if tag=='a':
            target=urlsplit(urljoin(self.base,a.get('href','')))
            self._anchor_homes.append(bool(a.get('href')) and target.scheme=='https' and target.hostname==urlsplit(self.base).hostname and target.path in ('','/'))
            if (self._company_page and not self._hidden and not self._founder_hidden
                    and ('nav' in self._brand_regions or self._footer_depth)
                    and len(self.company_social_icons) < PROFILE_SOCIAL_LINK_LIMIT):
                origin = urlsplit(self.base)
                if origin.scheme == 'https' and origin.path in ('', '/') and not (origin.query or origin.fragment):
                    icon = company_homepage_social_icon(a)
                    if icon is None and self._footer_depth and self.base == GO1_SOCIAL_HOME:
                        icon = go1_footer_social_icon(a)
                    if icon is not None:
                        self.company_social_icons.append(icon)
                    if (icon is None and self._footer_depth
                            and len(self.reviewed_company_footer_icons) < PROFILE_SOCIAL_LINK_LIMIT):
                        reviewed_icon = reviewed_company_footer_icon(self._reviewed_footer_company, a)
                        if reviewed_icon:
                            self.reviewed_company_footer_icons.append(reviewed_icon)
        if (self._issuer_social_footer and self._footer_depth and tag == 'img'
                and not self._hidden and not self._founder_hidden and 'hidden' not in a
                and a.get('aria-hidden', '').lower() != 'true'):
            anchor = next((c for c in reversed(self._captures) if c['tag'] == 'a'), {})
            labels = anchor.get('issuer_footer_icon')
            if labels is not None and len(labels) < 2:
                # More than one visible image is ambiguous.
                labels.append(a.get('alt', '')[:160])
        if (self.press_portrait_events is not None and not self._hidden and not self._founder_hidden
                and not self._brand_regions and not self._footer_depth and tag == 'img'
                and 'hidden' not in a and a.get('aria-hidden', '').lower() != 'true'):
            self._press_portrait_event(('img',
                (a.get('data-src') or a.get('data-lazy-src') or a.get('src') or '')[:2049],
                a.get('alt', '')[:161]))
        if not self._hidden and tag=='img' and a.get('alt') and len(self.images)<200:
            raw=a.get('data-src') or a.get('data-lazy-src') or a.get('src')
            if raw:
                resolved=urljoin(self.base,raw); parts=urlsplit(resolved)
                if parts.scheme=='https' and parts.hostname and not parts.username and not parts.password:
                    self.images.append({'url':resolved,'alt':a['alt'][:160]})
        if not self._hidden and tag=='img' and re.search(r'logo', ' '.join((a.get('class',''),a.get('id',''),a.get('alt',''))),re.I):
            evidence={'in_header_or_nav':bool(self._brand_regions),'home_link':any(self._anchor_homes),'in_footer':self._footer_depth>0,'alt':a.get('alt','')[:160]}
            def add_logo(raw):
                if not raw or len(self.logo_images) >= 200:
                    return
                try:
                    resolved = urljoin(self.base, raw)
                except ValueError:
                    return  # Malformed URL observations should not discard the page.
                self.logo_images.append({'url':resolved,**evidence})
            for attr in ('data-src','data-lazy-src','data-original','src'):
                add_logo(a.get(attr,''))
            for attr in ('data-srcset','srcset'):
                for url in logo_srcset_urls(a.get(attr,'')):
                    add_logo(url)
        if tag=='script':
            self._hidden+=1
            if self._hidden==1 and a.get('type','').lower()=='application/ld+json':
                self._ld=True; self._ldbuf=[]
        elif tag=='style': self._hidden+=1
        if not self._hidden:
            if tag=='table':
                self._table_depth+=1
                if self._table_depth==1 and len(self.tables)<12: self._table={'rows':[]}
            elif self._table_depth==1 and self._table is not None:
                if tag=='tr': self._row=[]
                elif tag in ('th','td') and self._row is not None: self._cell={'text':[],'links':[]}
                elif tag=='a' and self._cell is not None and a.get('href') and len(self._cell['links'])<5:
                    self._cell['links'].append(urljoin(self.base,a['href']))
        if not self._hidden and tag in ('article','li'):
            self._contexts.append({'tag':tag,'start':len(self.links),'text':[]})
        if not self._hidden and tag in ('h1','h2','h3','h4'): self._heading_links=[]
        if not self._hidden and tag in ('title','h1','h2','h3','h4','a','p'):
            self._captures.append({'tag':tag,'text':[],'href':a.get('href') if tag=='a' else None,'link_start':len(self.links),'label':(a.get('aria-label') or a.get('title') or '')[:160]})
            capture = self._captures[-1]
            if (tag == 'a' and self._issuer_social_footer and self._footer_depth
                    and not self._founder_hidden and a.get('href') in LEARNING360_FOOTER_ICON_ALTS):
                capture['issuer_footer_icon'] = []
            if tag == 'a' and self._company_page and not self._founder_hidden and a.get('href'):
                capture['founder_label'] = []
            if (self.press_portrait_events is not None and tag in ('h1','h2','h3','h4')
                    and not self._founder_hidden and not self._brand_regions and not self._footer_depth):
                capture['press_portrait_heading'] = True
            if tag == 'p':
                capture['visible_text'] = []
            elif self._startmate_portfolio:
                if tag == 'a' and a.get('href') and startmate_portfolio_card(target):
                    capture['company_names'] = set()
                elif tag == 'h3' and a.get('fs-cmsfilter-field') == 'company-name':
                    capture['company_heading'] = True
            elif self._usv_portfolio and visible:
                if (tag == 'a' and a.get('href') and usv_portfolio_card(target)
                        and 'portfolio-company-card' in a.get('class', '').split()
                        and USV_CARD_ID.fullmatch(a.get('id', ''))):
                    capture['usv_names'] = {}
                    capture['usv_streamed'] = bool(self._usv_stream_div_depth)
                elif tag == 'h3':
                    capture['usv_heading'] = []
    def handle_endtag(self,tag):
        tag=tag.lower()
        if self.location_markup is not None:
            self.location_markup.end(tag)
        if self.press_markup is not None:
            self.press_markup.end(tag)
        if self.terria_author is not None:
            self.terria_author.end(tag)
        if self._inactive:
            if tag==self._inactive[-1]: self._inactive.pop()
            return
        if self._airtree_portfolio:
            self._airtree_end(tag)
        if self._startmate_demo_day:
            self._demoday_end(tag)
        if tag in self._founder_hidden:
            index = len(self._founder_hidden) - 1 - self._founder_hidden[::-1].index(tag)
            del self._founder_hidden[index:]
        if tag == 'main': self._usv_in_main = False
        if tag == 'div' and self._usv_stream_div_depth:
            self._usv_stream_div_depth -= 1
        if self._usv_invisible and tag in self._usv_invisible:
            index = len(self._usv_invisible) - 1 - self._usv_invisible[::-1].index(tag)
            del self._usv_invisible[index:]
        if not self._hidden or tag in ('script','style'): self.article_markup.end(tag)
        if tag in ('header','nav') and tag in self._brand_regions: self._brand_regions.remove(tag)
        if tag=='footer' and self._footer_depth: self._footer_depth-=1
        if tag=='a' and self._anchor_homes: self._anchor_homes.pop()
        if tag=='script' and self._ld:
            try:
                value=json.loads(''.join(self._ldbuf)[:50_000]); self.structured.extend(summarise_jsonld(value))
            except (ValueError,TypeError): pass
            self._ld=False
        if tag in ('script','style') and self._hidden: self._hidden-=1
        if self._table_depth==1 and self._table is not None:
            if tag in ('th','td') and self._cell is not None:
                if self._row is not None and len(self._row)<25:
                    self._row.append({'text':' '.join(' '.join(self._cell['text']).split())[:300], 'links':self._cell['links']})
                self._cell=None
            elif tag=='tr' and self._row is not None:
                if self._row and len(self._table['rows'])<2000: self._table['rows'].append(self._row)
                self._row=None; self._cell=None
        if tag=='table' and self._table_depth:
            if self._table_depth==1:
                if self._table is not None and self._table['rows']: self.tables.append(self._table)
                self._table=None; self._row=None; self._cell=None
            self._table_depth-=1
        capture=next((entry for entry in reversed(self._captures) if entry['tag']==tag),None)
        if capture is not None:
            self._captures.remove(capture)
            if tag == 'p' and len(self.paragraphs) < 256:
                paragraph = ''.join(capture['visible_text'])
                if len(paragraph) <= 1000:
                    self.paragraphs.append(paragraph)
            value=' '.join(' '.join(capture['text']).split())[:300]
            if capture.get('press_portrait_heading'):
                self._press_portrait_event((tag, value, ''))
            if 'usv_heading' in capture:
                anchor = next((c for c in reversed(self._captures) if c['tag'] == 'a'), {})
                names = anchor.get('usv_names')
                if names is not None:
                    add_usv_name(names, ''.join(capture['usv_heading']), 'portfolio-card-heading')
            if 'founder_label' in capture and len(self.founder_cards) <= FOUNDER_CARD_LIMIT:
                founder_label = ' '.join(' '.join(capture['founder_label']).split())
                if FOUNDER_CARD_LABEL.fullmatch(founder_label) and (ref := founder_card_profile(capture['href'])):
                    self.founder_cards.append({'url': ref[0], 'text': founder_label})
            if tag=='a' and not value: value=capture.get('label','')
            if not value and capture.get('issuer_footer_icon') and self._footer_depth:
                expected = LEARNING360_FOOTER_ICON_ALTS[capture['href']]
                if capture['issuer_footer_icon'] == [expected] and len(self.company_social_icons) < PROFILE_SOCIAL_LINK_LIMIT:
                    self.company_social_icons.append({'url':capture['href'],'text':expected})
            if tag=='title' and not self.title: self.title=value
            elif tag in ('h1','h2','h3','h4') and value:
                if len(self.headings)<40: self.headings.append({'level':tag,'text':value})
                self._heading_links=list(range(capture['link_start'],len(self.links)))
                if capture.get('company_heading'):
                    anchor = next((c for c in reversed(self._captures) if c['tag'] == 'a'), {})
                    names = anchor.get('company_names')
                    if names is not None and len(names) < 2:
                        names.add(value)
            elif tag=='a' and capture['href'] and (value or capture.get('usv_names')) and len(self.links)<1000:
                link = {'text':value,'url':urljoin(self.base,capture['href'])}
                names = capture.get('company_names', ())
                if names:
                    observed = self.startmate_card_names.setdefault(link['url'], set())
                    for name in names:
                        if len(observed) >= 2: break
                        observed.add(name)
                if capture.get('usv_names'):
                    observations = self.usv_stream_card_names if capture['usv_streamed'] else self.usv_card_names
                    observed_usv = observations.setdefault(link['url'], {})
                    for name, evidence in capture['usv_names'].items():
                        add_usv_name(observed_usv, name, evidence)
                self.links.append(link)
            elif tag=='p' and value:
                for index in set(self._heading_links + list(range(capture['link_start'],len(self.links)))):
                    if self.links[index].get('text') and not self.links[index].get('context'): self.links[index]['context']=value[:600]
                self._heading_links=[]
        context=next((entry for entry in reversed(self._contexts) if entry['tag']==tag),None)
        if context is not None:
            self._contexts.remove(context)
            text=' '.join(' '.join(context['text']).split())[:600]
            for link in self.links[context['start']:]:
                if link.get('text') and not link.get('context'): link['context']=text
    def handle_data(self,data):
        if self.location_markup is not None:
            self.location_markup.data(data)
        if self.press_markup is not None:
            self.press_markup.data(data)
        if self.terria_author is not None:
            self.terria_author.data(data)
        if self._usv_pending_stream and data.strip(): self._usv_pending_stream = False
        if self._inactive: return
        if self._ld and sum(map(len,self._ldbuf))<50_000: self._ldbuf.append(data)
        # JSON-LD has its own bounded stream. Script and style text is not
        # visible evidence and must not become a title, link label or context.
        if self._hidden: return
        if self._airtree_portfolio:
            self._airtree_data(data)
        if self._startmate_demo_day:
            self._demoday_data(data)
        if self._table_depth==1 and self._cell is not None and len(self._cell['text'])<100:
            self._cell['text'].append(data[:500])
        for capture in self._captures:
            capture['text'].append(data)
            if 'founder_label' in capture and not self._founder_hidden:
                capture['founder_label'].append(data)
            if 'usv_heading' in capture and not self._usv_invisible:
                capture['usv_heading'].append(data)
            if capture['tag'] == 'p':
                capture['visible_text'].append(data)
        for context in self._contexts[-3:]:
            if len(context['text'])<100: context['text'].append(data[:500])
        if len(self.text)<3000 and data.strip(): self.text.append(data.strip()[:1000])

# Shared profile hosts do not imply issuer ownership. The issuer's About
# page links this exact account (reviewed in #1552); other user pages, aliases
# and newly claimed destinations require their own review. This is not a seed.
_REVIEWED_BRAND_PROFILE = 'https://linktr.ee/linktr.ee'
_REVIEWED_BRAND_SOCIALS = {
    'https://instagram.com/linktr.ee': 'Instagram',
    'https://tiktok.com/@linktr.ee': 'TikTok',
    'https://www.youtube.com/channel/UC8We2IKQo4lbongz7uOn2vA': 'YouTube',
    'https://www.linkedin.com/company/linktree': 'LinkedIn',
    'https://discord.com/invite/5x846ZdjHK': 'Discord',
}


def summarise_jsonld(value):
    keep={'@type','@id','name','description','url','logo','image','foundingDate','address','areaServed','sameAs','offers','applicationCategory','jobTitle','worksFor','headline','publisher','datePublished','mainEntityOfPage'}
    if isinstance(value,list): return sum((summarise_jsonld(x) for x in value[:10]),[])
    if not isinstance(value,dict): return []
    out=[]
    if '@graph' in value: out.extend(summarise_jsonld(value['@graph']))
    selected={k:v for k,v in value.items() if k in keep}
    if (value.get('@type') == 'ProfilePage' and value.get('@id') == _REVIEWED_BRAND_PROFILE
            and isinstance(value.get('mainEntity'), dict)):
        # Retain only the fields needed for binding and exact, reviewed URLs.
        main = value['mainEntity']
        reduced = {k: main[k] for k in ('@type', 'name', 'url')
                   if isinstance(main.get(k), str) and len(main[k]) <= 250}
        links = main.get('sameAs')
        if isinstance(links, list) and len(links) <= 40:
            reduced['sameAs'] = [u for u in links if isinstance(u, str) and u in _REVIEWED_BRAND_SOCIALS]
        selected['mainEntity'] = reduced
    types=selected.get('@type')
    if isinstance(types,str): types=[types]
    if isinstance(types,list) and any(t in ('Organization','Corporation') for t in types):
        founders=value.get('founder')
        if isinstance(founders,dict): founders=[founders]
        if isinstance(founders,list) and 0<len(founders)<=16:
            embedded=[]
            for item in founders:
                if not isinstance(item,dict) or item.get('@type')!='Person': continue
                name=item.get('name')
                role=item.get('jobTitle')
                if not isinstance(name,str) or not 0<len(name.strip())<=120: continue
                row={'name':name}
                if isinstance(role,str) and 0<len(role.strip())<=160:
                    row['jobTitle']=role
                embedded.append(row)
            if embedded and len(json.dumps({**selected,'founder':embedded},ensure_ascii=False))<=15_000:
                selected['founder']=embedded
    if selected:
        # Bound untrusted embedded data without interpreting it as facts.
        encoded=json.dumps(selected,ensure_ascii=False)
        if len(encoded)<=15_000: out.append(selected)
    return out[:10]

def clean_capture_line(raw):
    line=re.sub(r'^L\d+:\s*','',str(raw)).strip()
    line=re.sub(r'【\d+†([^】]*)】',lambda m: '' if m.group(1).lower().startswith('image') else m.group(1).split('†',1)[0],line)
    line=re.sub(r'^\s*(?:\*|#{1,6})\s*','',line)
    return ' '.join(line.split())

def extract_evidence(parts,url):
    output={key:[] for key in EVIDENCE_PATTERNS}
    previous=''
    for position,raw in enumerate(parts):
        line=clean_capture_line(raw)
        if not line: continue
        combined=(previous+' — '+line) if previous and len(previous)<110 and len(line)<400 else line
        for topic,pattern in EVIDENCE_PATTERNS.items():
            if pattern.search(combined):
                excerpt=combined[:280]
                score=min(len(line)//45,4)+(3 if re.search(r'\d|[$£€]',line) else 0)+(2 if len(line)>45 else 0)
                if not any(x[2]['text']==excerpt for x in output[topic]): output[topic].append((score,position,{'text':excerpt,'source':url}))
        previous=line
    return {key:[entry for _,_,entry in sorted(value,key=lambda row:(-row[0],row[1]))[:8]] for key,value in output.items() if value}

def extract_amount_mentions(parts,url,context_country=None,rate_bundle=None):
    """Capture money mentions with a USD normalisation for each one.

    The raw ``mention`` string is always kept verbatim. ``normalised`` adds
    the parsed currency, value, USD conversion, FX rate, rate date and rate
    source (see scripts/currency.py and docs/CURRENCY.md). A bare ``$`` with
    no ``context_country`` stays ``ambiguous`` and is left unconverted rather
    than guessed. Rates are fetched at most once per process (live
    Frankfurter, else the committed fallback table) and never fail the crawl.
    """
    spaced_us = ('(?P<spaced_us>' + _currency.SPACED_US_DOLLAR_MARKER + ')|'
                 if _currency is not None else '')
    common_codes = r'USD|AUD|EUR|GBP|SGD|NZD|CAD|HKD'
    suffix_codes = (rf'(?(spaced_us)(?:{common_codes}|JPY|CNY|INR)|(?:{common_codes}))'
                    if spaced_us else rf'(?:{common_codes})')
    pattern = re.compile(
        r'(?<!\w)(?:' + spaced_us
        + rf'USD\$|US\$|AU\$|A\$|NZ\$|CA\$|C\$|HK\$|SG\$|S\$|(?:{common_codes})\s*|[$£€])'
        + rf'\s*\d[\d,.]*(?:\s*(?:million|billion|thousand|mn\b|bn\b|[kmb]\b))?(?:\s+{suffix_codes}\b)?'
        + rf'(?:\s*\(\s*(?:{common_codes})\s*\))?',
        re.I)
    found=[]; seen=set()
    for raw in parts:
        line=clean_capture_line(raw)
        for match in pattern.finditer(line):
            # Retain the opening excerpt unless it would omit the amount.
            # Anchor an unusually long token at its start rather than growing
            # the bounded evidence field or dropping the observation.
            end=match.end()
            start=max(0,min(match.start(),end+48-240)) if end>240 else 0
            context=line[start:start+240]
            token=match.group(0)
            # An explicit trailing code on a bare-dollar amount is source
            # evidence ("$10 million AUD"), unlike the company's location.
            suffix=re.fullmatch(r'\$\s*(.+?)\s+(USD|AUD|EUR|GBP|SGD|NZD|CAD|HKD)',token,re.I)
            if suffix is None:
                # Parenthesised trailing code ("$26.4M (USD)", #1885).
                suffix=re.fullmatch(r'\$\s*(.+?)\s*\(\s*(USD|AUD|EUR|GBP|SGD|NZD|CAD|HKD)\s*\)',token,re.I)
            parse_text=f'{suffix[2].upper()} {suffix[1]}' if suffix else token
            key=(token,context)
            if key not in seen:
                seen.add(key); found.append({'mention':match.group(0),'context':context,'source':url,
                    'normalised':(_currency.normalise_mention(parse_text,context_country=context_country,rate_bundle=rate_bundle)
                                 if _currency is not None else None)})
            if len(found)>=30: return found
    return found

def extract_headcount_mentions(parts, url, company_name=None):
    """Keep staff or team quantities and their complete sentence as review evidence."""
    found = []
    seen = set()
    for part in parts:
        for sentence in re.split(r'(?<=[.!?;])\s+', clean_capture_line(part)):
            if len(sentence) > MAX_HEADCOUNT_CONTEXT or HEADCOUNT_QUESTION.search(sentence):
                continue
            clause = HEADCOUNT_FUTURE_CLAUSE.split(sentence, maxsplit=1)[0]
            if HEADCOUNT_EXCLUDED.search(clause) or HEADCOUNT_EXTERNAL.search(clause):
                continue
            growth_quotes = [
                growth for growth in HEADCOUNT_GROWTH.finditer(clause)
                if growth['starting_measure'] or growth['ending_measure']
            ]
            # First-person growth quotes preserve the change as unbound evidence.
            quantities = [
                (growth.group(), False) for growth in growth_quotes
                if company_name is None and not HEADCOUNT_NON_ASSERTED.search(clause[:growth.start()])
                and not HEADCOUNT_FROM.match(clause[growth.end():])
            ]
            team_clause = HEADCOUNT_AS_OF.sub('', clause)
            team = HEADCOUNT_POSSESSIVE_TEAM.match(team_clause) or HEADCOUNT_GLOBAL_TEAM.fullmatch(team_clause)
            if team and not HEADCOUNT_NON_ASSERTED.search(clause):
                owner = team['owner'].casefold()
                if owner not in HEADCOUNT_UNBOUND_SUBJECTS and (company_name is None or owner == company_name.casefold()):
                    quantities.append((team['quantity'], True))
            for mention in HEADCOUNT_MENTION.finditer(clause):
                suffix = clause[mention.end():]
                if (HEADCOUNT_FROM.match(suffix)
                        or any(growth.start() <= mention.start() < growth.end() for growth in growth_quotes)):
                    continue
                prefix = clause[:mention.start()]
                predicate = HEADCOUNT_PREDICATE.search(prefix)
                if predicate is None or HEADCOUNT_NON_ASSERTED.search(prefix):
                    continue
                subject = HEADCOUNT_AS_OF.sub('', prefix[:predicate.start()].strip())
                possessive_subject = predicate['workforce'] and HEADCOUNT_POSSESSIVE_SUBJECT.search(subject)
                if possessive_subject:
                    subject = subject[:possessive_subject.start()]
                subject = subject.casefold()
                has_employer = subject not in HEADCOUNT_UNBOUND_SUBJECTS and bool(
                    predicate['employment'] or predicate['possessive'] or possessive_subject
                )
                if company_name is not None and (
                    not has_employer or subject != company_name.casefold()
                ):
                    continue
                if (mention['measure'].casefold().endswith('people')
                        and not (predicate['employment'] or predicate['workforce'])
                        and not HEADCOUNT_OPERATIONS.match(suffix)):
                    continue
                # An immediate list or inclusion can bring other groups into the quantity.
                mixed = HEADCOUNT_MIXED_SUFFIX.match(suffix)
                if mixed:
                    if company_name is None:
                        quantities.append((mention.group() + mixed.group(), False))
                    continue
                quantities.append((mention.group(), has_employer))
            for quantity, attributed in quantities:
                key = (quantity, sentence)
                if key in seen:
                    continue
                seen.add(key)
                row = {'mention': quantity, 'context': sentence, 'source': url}
                if not attributed:
                    row['employer_attribution'] = 'unbound'
                found.append(row)
                if len(found) == MAX_HEADCOUNT_MENTIONS:
                    return found
    return found


def company_headcount_mentions(company_name, page):
    """Retain saved mentions with exact employment or team attribution."""
    mentions = page.get('headcount_mentions', [])
    if not isinstance(mentions, list) or len(mentions) > MAX_HEADCOUNT_MENTIONS:
        return []
    source = page['final_url']
    contexts = [row['context'] for row in mentions
                if isinstance(row, dict) and row.get('source') == source
                and isinstance(row.get('context'), str) and len(row['context']) <= MAX_HEADCOUNT_CONTEXT]
    return [row for row in extract_headcount_mentions(contexts, source, company_name) if row in mentions]


def extract_location_mentions(excerpts, source, company_name):
    """Classify explicit location wording while keeping it available for review."""
    path = urlsplit(source).path
    site_location_page = (path in ('', '/') or LOCATION_ABOUT_PATH.fullmatch(path)
                          or LOCATION_CONTACT_PATH.fullmatch(path))
    mentions = []
    for excerpt in excerpts:
        for context in LOCATION_SENTENCES.split(excerpt):
            if len(context) > MAX_LOCATION_CONTEXT:
                continue
            context = context.strip()
            label = LOCATION_LABEL.fullmatch(context)
            claim = label or LOCATION_STATEMENT.fullmatch(context)
            if not claim:
                continue
            owner = (claim['owner'] or '').casefold()
            if owner == company_name.casefold():
                attribution = 'named-company'
            elif site_location_page and (owner == 'we' or (label and not owner)):
                attribution = 'company-page'
            else:
                continue
            place = claim['place'].rstrip(' .')
            if (not 2 <= len(place) <= 160 or not any(c.isalpha() for c in place)
                    or any(c in context for c in '!?') or ':' in place or LOCATION_QUALIFIERS.search(place)):
                continue
            if label:
                kind = next(kind for kind, pattern in LOCATION_FIELDS.items()
                            if re.fullmatch(pattern, label['label'], re.I))
            elif claim['claim'].casefold().endswith('based'):
                kind = 'business-base'
            else:
                kind = 'co-headquarters' if claim['claim'].casefold().startswith('co') else 'headquarters'
            historical = (claim['former'] or (claim['tense'] or '').casefold() in ('was', 'were')
                          or place.casefold().endswith(' (historical)'))
            mention = {'kind': kind, 'location': place, 'context': context, 'source': source,
                       'attribution': attribution, 'time_scope': 'historical' if historical else 'unspecified'}
            if mention not in mentions:
                mentions.append(mention)
            if len(mentions) == MAX_LOCATION_MENTIONS:
                return mentions
    return mentions


def company_location_mentions(company_name, page):
    """Bind the candidate subset to its saved page and claim wording."""
    mentions = page.get('location_mentions', [])
    if not isinstance(mentions, list) or len(mentions) > MAX_LOCATION_MENTIONS:
        return []
    source = page['final_url']
    contexts = [row['context'] for row in mentions
                if isinstance(row, dict) and row.get('source') == source
                and isinstance(row.get('context'), str) and len(row['context']) <= MAX_LOCATION_CONTEXT]
    return [row for row in extract_location_mentions(contexts, source, company_name) if row in mentions]


PROFILE_SOCIAL_HOSTS = ('linkedin.com','instagram.com','facebook.com','youtube.com','twitter.com','x.com')
PROFILE_SOCIAL_LINK_LIMIT = 250
BARE_LINKEDIN_COMPANY_PROFILE = re.compile(r'https://(?:www[.])?linkedin[.]com/company/[A-Za-z0-9-]+/?')

# An image can be the entire accessible name of a link. The reviewed
# issuer footer pairs each exact destination with a company-naming alt.
LEARNING360_SOCIAL_HOME = 'https://360learning.com/'
LEARNING360_FOOTER_ICON_ALTS = {
    'https://www.linkedin.com/company/360learning/': 'Linkedin logo to access 360Learning Linkedin page',
    'https://www.instagram.com/360learningsuite/': 'Instagram logo to access 360Learning Instagram channel',
    'https://www.youtube.com/channel/UCFnvDYsEPBZjEnYEm4Er72w': 'YouTube logo to access 360Learning YouTube channel',
}

GO1_SOCIAL_HOME = 'https://www.go1.com/'
GO1_FOOTER_SOCIAL_LINKS = {
    'https://www.linkedin.com/company/go1/': 'LinkedIn (footer icon)',
    'https://www.youtube.com/channel/UCL0rzER3FHXQMjAziF31wgA': 'YouTube (footer icon)',
}


def go1_footer_social_icon(attrs):
    # Go1's unlabelled SVG links share generic utility classes. Those
    # classes are not evidence of a platform; only the reviewed exact pair
    # on the issuer homepage footer is eligible, as a review lead.
    if (attrs.get('target') != '_blank'
            or 'noreferrer' not in attrs.get('rel', '').lower().split()
            or not {'flex', 'h-5', 'items-center'} <= set(attrs.get('class', '').split())):
        return None
    href = attrs.get('href', '')
    if label := GO1_FOOTER_SOCIAL_LINKS.get(href):
        return {'url': href, 'text': label}
    return None


_REVIEWED_FOOTER_PROFILES = {
    ('https://www.bugcrowd.com/', 'Bugcrowd'): {
        'https://x.com/bugcrowd?lang=en': 'X',
        'https://www.instagram.com/bugcrowd/': 'Instagram',
        'https://www.youtube.com/channel/UCo1NHk_bgbAbDBc4JinrXww': 'YouTube',
    },
    ('https://www.emesent.com/', 'Emesent'): {
        'https://www.facebook.com/emesent/': 'Facebook',
        'https://x.com/emesent/': 'X',
        'https://www.instagram.com/emesent_official/': 'Instagram',
    },
}


def reviewed_company_footer_icon(company, attrs):
    # Both issuers use unlabelled icons in their homepage footers.
    # Match observed anchor literals and layout roles as research leads only.
    profiles = _REVIEWED_FOOTER_PROFILES.get(company)
    if not profiles:
        return None
    if company[1] == 'Bugcrowd':
        if 'social-link' not in attrs.get('class', '').split():
            return None
    elif attrs.get('target') != '_blank' or attrs.get('rel', '').split() != ['noopener']:
        return None
    href = attrs.get('href', '')
    if label := profiles.get(href):
        return {'url': href, 'text': f'{label} (issuer footer icon)'}
    return None


def company_homepage_social_icon(attrs):
    """Identify the limited social-item/platform class pattern as a review lead."""
    classes = set(attrs.get('class', '').lower().split())
    if 'social-item' not in classes or len(classes & {'linkedin', 'instagram'}) != 1:
        return None
    href = attrs.get('href', '')
    if not href.startswith('https://') or re.search(r'[\x00-\x20\x7f%?#]', href):
        return None
    try:
        target = urlsplit(href)
    except ValueError:
        return None
    # Exact host and profile shape: no personal LinkedIn, resource or post
    # URLs, and no redirects, queries, signed links, credentials or ports.
    if ('linkedin' in classes and target.netloc.lower() in ('linkedin.com', 'www.linkedin.com')
            and re.fullmatch(r'/company/[A-Za-z0-9-]+/?', target.path)):
        return {'url': href, 'text': 'LinkedIn (social icon)'}
    if ('instagram' in classes and target.netloc.lower() in ('instagram.com', 'www.instagram.com')
            and re.fullmatch(r'/[A-Za-z0-9_][A-Za-z0-9._]{0,29}/?', target.path)
            and target.path.strip('/').lower() not in ('about','accounts','direct','explore','p','reel','reels','stories')):
        return {'url': href, 'text': 'Instagram (social icon)'}
    return None


def profile_social_links(links, *, company_homepage=False):
    """Select labelled anchors or bounded icon observations, not resource hints."""
    found=[]; seen=set()
    for item in links:
        url=item.get('url',''); text=item.get('text','')
        if item.get('rel') or not text.strip(): continue
        try:
            parts=urlsplit(url)
            host=(parts.hostname or '').lower()
        except ValueError:
            continue
        if (parts.scheme!='https' or parts.username or parts.password
                or not any(host==h or host.endswith('.'+h) for h in PROFILE_SOCIAL_HOSTS)): continue
        # For company-homepage review only, collapse the observed optional
        # slash on bare LinkedIn company paths. Never rewrite retained evidence
        # or combine different hosts, path case, subpages or query parameters.
        key = (url.rstrip('/') if company_homepage and BARE_LINKEDIN_COMPANY_PROFILE.fullmatch(url)
               else url)
        if key in seen: continue
        seen.add(key)
        found.append({'url':url,'text':text})
        if len(found)>=PROFILE_SOCIAL_LINK_LIMIT: break
    return found

GOOGLE_ANZ_ROSTER = 'https://startup.google.com/programs/accelerator/australia-new-zealand/'
GOOGLE_ANZ_ASSET = re.compile(
    r'https://www[.]gstatic[.]com/marketing-cms/assets/images/[A-Za-z0-9_./-]+[.]webp'
    r'(?:=n-w[0-9]{1,5}-h[0-9]{1,5}-fcrop64=1,[0-9a-f]{16}-rw)?'
)


class GoogleAnzCohortLogos(HTMLParser):
    """Read one issuer's current-roster card evidence. This parser performs no I/O."""

    def __init__(self):
        super().__init__()
        self.frames = []
        self.cards = []
        self.stopped = False

    def handle_starttag(self, tag, attributes):
        if self.stopped:
            return
        a = {key: value or '' for key, value in attributes}
        p = self.frames[-1] if self.frames else {}
        classes = set(a.get('class', '').split())
        hidden = (p.get('hidden') or len(a) != len(attributes) or 'hidden' in a
                  or a.get('aria-hidden', '').lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(a.get('style', ''))
                  or tag in CompanyLocationMarkup.excluded | {'header', 'footer', 'aside'})
        main = not hidden and (p.get('main') or tag == 'main')
        cohort = p.get('cohort', False)
        if 'accelerator-alumnus' in classes:
            cohort = main and {'gray-background', 'load-more-section-gray', 'cloud'} <= classes
        card = p.get('card')
        if tag == 'a':
            if card is not None:
                card['nested_anchor'] = True
            card = None
            if (main and cohort and {'accelerator-alumni-card', 'glue-card'} <= classes
                    and a.get('data-category') == 'accelerator' and a.get('data-action') == 'alumni card'
                    and 0 < len(a.get('data-label', '')) <= 100):
                card = {'name': a['data-label'], 'website': a.get('href', ''), 'images': set()}
        if tag == 'img' and not hidden and cohort and card is not None:
            alt = evidence_text(a.get('alt', '')).casefold()
            name = card['name'].casefold()
            expected = {name + ' logo'}
            if name == 'bower':
                expected.add('bower labs logo')
            elif name == 'blunge':
                expected.add('blunge alumni logo')
            image = a.get('src', '')
            if (alt in expected and len(image) <= 450 and GOOGLE_ANZ_ASSET.fullmatch(image)
                    and not {'', '.', '..'} & set(urlsplit(image).path.split('/')[1:])):
                if len(card['images']) >= 8 and image not in card['images']:
                    card['too_many_images'] = True
                else:
                    card['images'].add(image)
        if tag not in VOID_TAGS:
            if len(self.frames) >= 128:
                self.stopped = True
                return
            self.frames.append(dict(tag=tag, hidden=hidden, main=main, cohort=cohort, card=card))

    def handle_startendtag(self, tag, attributes):
        self.handle_starttag(tag, attributes)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.stopped:
            return
        for i in range(len(self.frames)-1, -1, -1):
            frame = self.frames[i]
            if frame['tag'] != tag:
                continue
            del self.frames[i:]
            card = frame['card']
            if tag == 'a' and card is not None and not card.get('nested_anchor'):
                if len(self.cards) == 50:
                    self.stopped = True
                else:
                    self.cards.append(card)
            break


def google_anz_logo_candidates(html, startups):
    parser = GoogleAnzCohortLogos()
    parser.feed(html)
    parser.close()
    if parser.stopped:
        return []
    recognized = {}
    for row in startups:
        name = evidence_text(row.get('name'))
        website = row.get('website')
        if name and website:
            recognized.setdefault(name.casefold(), []).append((name, website))
    observations, asset_owners = {}, {}
    for card in parser.cards:
        company = recognized.get(card['name'].casefold(), [])
        mentana_alias = (card['name'] == 'Mentana'
                         and card['website'] == 'https://www.mentana.ai/')
        if mentana_alias:
            # The issuer terms and ABR link this trading name to the reviewed record.
            # Refuse to guess if either name has a competing catalogue identity.
            canonical = recognized.get('pi.exchange', [])
            if company or canonical != [('PI.EXCHANGE', card['website'])]:
                continue
            company = canonical
        if len(company) != 1:
            continue
        name, website = company[0]
        accepted_hrefs = {website}
        if name == 'Unseen' and website == 'https://unseen.id/':
            accepted_hrefs.add('https://www.unseen.id/')  # reviewed redirect, not a general www alias
        if card['website'] not in accepted_hrefs:
            continue
        assets = observations.setdefault(name, {})
        if card.get('too_many_images'):
            assets[None] = None
        for url in card['images']:
            # The same input image with a different Google resize suffix is
            # still shared evidence, not two company-specific marks.
            asset_owners.setdefault(url.split('=n-', 1)[0], set()).add(name)
            if mentana_alias or not assets.get(url, {}).get('issuer_card_name'):
                assets[url] = {
                    'company': name, 'url': url, 'company_website': website, 'issuer_card_website': card['website'],
                    'source_url': GOOGLE_ANZ_ROSTER, 'kind': 'issuer-cohort-logo',
                    'review_required': True,
                    **({'issuer_card_name': card['name']} if mentana_alias else {}),
                }
    return [row for _, assets in sorted(observations.items())
            if len(assets) == 1 and None not in assets
            for url, row in assets.items() if len(asset_owners[url.split('=n-', 1)[0]]) == 1]



class LabelledCompanyFooter(HTMLParser):
    """Collect issuer-labelled, non-hidden footer anchors as offline review evidence."""

    def __init__(self, company, source):
        super().__init__()
        self.source = source
        self.company = company.casefold()
        self.canonical_seen = False
        self.conflicting_identity = False
        self.frames = []
        self.links = []
        self.stopped = False
        self.label = re.compile(re.escape(company) + r' on (LinkedIn|Instagram|Facebook|YouTube|X)'
                                r'(?:, Opens in a new window)?', re.I)

    def handle_starttag(self, tag, attributes):
        if self.stopped:
            return
        if len(self.frames) >= 128:
            self.links.clear()
            self.stopped = True
            return
        attrs = {key: value or '' for key, value in attributes}
        _, hidden, footer, parent_link = self.frames[-1] if self.frames else ('', False, False, None)
        hidden = (hidden or len(attrs) != len(attributes) or tag in INACTIVE_TAGS
                  or tag in {'head', 'script', 'style', 'svg', 'blockquote', 'q'}
                  or 'hidden' in attrs or 'inert' in attrs
                  or attrs.get('aria-hidden', '').strip().lower() == 'true'
                  or LOCATION_HIDDEN_STYLE.search(attrs.get('style', '')))
        if tag == 'link' and 'canonical' in attrs.get('rel', '').lower().split():
            if len(attrs) != len(attributes) or attrs.get('href') != self.source:
                self.conflicting_identity = True
            self.canonical_seen = True
        if tag == 'meta' and (attrs.get('property') or attrs.get('name', '')).lower() == 'og:site_name':
            if len(attrs) != len(attributes) or ' '.join(attrs.get('content', '').split()).casefold() != self.company:
                self.conflicting_identity = True
        footer = footer or tag == 'footer'
        link = parent_link
        if tag == 'a':
            if parent_link is not None:
                parent_link['nested'] = True
            else:
                match = self.label.fullmatch(' '.join(attrs.get('aria-label', '').split()))
                href = attrs.get('href', '')
                title = ' '.join(attrs.get('title', '').split())
                approved = labelled_company_profile(href, match.group(1)) if match and not hidden and footer else None
                if approved and title and title.casefold() != match.group().casefold():
                    approved = None
                link = {'observation': approved, 'nested': False}
        if tag not in VOID_TAGS:
            self.frames.append((tag, hidden, footer, link))

    def handle_endtag(self, tag):
        if self.stopped:
            return
        for i in range(len(self.frames) - 1, -1, -1):
            if self.frames[i][0] != tag:
                continue
            link = self.frames[i][3]
            del self.frames[i:]
            if (tag == 'a' and link and not link['nested'] and link['observation']
                    and link['observation'] not in self.links):
                if len(self.links) == PROFILE_SOCIAL_LINK_LIMIT:
                    self.links.clear()
                    self.stopped = True
                else:
                    self.links.append(link['observation'])
            break


def labelled_company_profile(url, label):
    if (not url.startswith('https://') or len(url) > 300
            or re.search(r'[\x00-\x20\x7f%?#\\]', url)):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host, path = parts.netloc.lower().removeprefix('www.'), parts.path.rstrip('/')
    if path != parts.path and parts.path != path + '/':
        return None
    if host in {'linkedin.com', 'facebook.com', 'youtube.com'}:
        rows = organization_social_claims([{'sameAs': url}], '')
        if rows and rows[0]['platform'].casefold() == label.casefold():
            return {'platform': rows[0]['platform'], 'url': url}
    if (host == 'instagram.com' and label.casefold() == 'instagram'
            and re.fullmatch(r'/[A-Za-z0-9_][A-Za-z0-9._]{0,29}', path)
            and path.casefold() not in {'/about', '/accounts', '/direct', '/explore', '/p',
                                        '/reel', '/reels', '/stories', '/legal', '/help', '/developer'}):
        return {'platform': 'Instagram', 'url': url}
    if (host == 'x.com' and label.casefold() == 'x' and re.fullmatch(r'/[A-Za-z0-9_]{1,15}', path)
            and path.casefold() not in {'/home', '/search', '/share', '/intent', '/explore', '/i',
                                        '/login', '/logout', '/signup', '/settings', '/help', '/about',
                                        '/privacy', '/tos', '/jobs', '/messages', '/notifications'}):
        return {'platform': 'X', 'url': url}
    return None


def extract_page(body,url,*,company_name=None):
    html=body.decode('utf-8','replace')
    parser=PageParser(url, company_locations=company_name is not None, company_name=company_name); parser.feed(html)
    press_portrait = (extract_press_portrait(parser.press_portrait_events, url)
                      if company_name == 'Advanced Navigation' else None)
    grant_selections=[]
    grant_parser=None
    canonical=parser.article_markup.canonical_hint()
    if company_name == 'Terria' and parser.terria_author is not None and canonical == url:
        author = parser.terria_author.observation()
        if author:
            parser.founder_cards.append(author)
    if company_name == 'Ambrook' and url == canonical == AMBROOK_PRESS:
        press = AmbrookPressMarkup()
        press.feed(html)
        press.close()
        if not press.invalid and not press.frames:
            parser.founder_cards.extend(press.cards)
    issuer_logos = (google_anz_logo_candidates(html, _load_tracked_startups())
                    if url == canonical == GOOGLE_ANZ_ROSTER else [])
    if url == CRCP_RESULTS and canonical == CRCP_RESULTS:
        grant_parser=CrcpGrantTableParser()
    elif url == WA_FHRI_NOTICE and canonical in (None, '', WA_FHRI_NOTICE):
        grant_parser=WaFhriGrantTableParser()
    if grant_parser is not None:
        grant_parser.feed(html)
        grant_parser.close()
        grant_selections=grant_parser.evidence()
    metadata={key:value for key,value in parser.meta.items() if key in ('description','keywords','author','logo','og:logo','og:url','og:title','og:description','og:site_name','og:image','og:type','og:locale','twitter:site','twitter:title','twitter:description','twitter:image','article:published_time','article:modified_time')}
    links=[]; seen=set()
    for link in parser.links:
        u=link.get('url',''); p=urlsplit(u)
        if p.scheme!='https' or not p.hostname or u in seen: continue
        if link.get('rel') or FOLLOW_WORDS.search(link.get('text','')+' '+link.get('context','')) or any(x in p.hostname.lower() for x in ('linkedin.com','twitter.com','youtube.com','instagram.com','facebook.com','x.com')):
            seen.add(u); links.append(link)
        if len(links)>=250: break
    # Keep a bounded research-only link set for team/portfolio extraction.
    profile_links=[]; profile_seen=set()
    for link in parser.links:
        candidate=link.get('url',''); parts=urlsplit(candidate); text=link.get('text','').strip()
        usv_names = parser.usv_company_names(candidate)
        if ((not text and not usv_names) or parts.scheme!='https'
                or parts.hostname!=urlsplit(url).hostname or parts.username or parts.password or candidate in profile_seen): continue
        if re.search(r'(?:^|&)(?:token|access_token|api_key|code|session)=',parts.query,re.I): continue
        profile_seen.add(candidate)
        row = {'url':candidate,'text':text[:140],'context':link.get('context','')[:400]}
        names = parser.startmate_card_names.get(candidate, ())
        if len(names) == 1:
            name = next(iter(names))
            if 2 <= len(name) <= 100: row['portfolio_company_name'] = name
        if len(usv_names) == 1:
            name, evidence = next(iter(usv_names.items()))
            row.update(portfolio_company_name=name, portfolio_company_name_evidence=evidence)
        profile_links.append(row)
        if len(profile_links)>=PROFILE_LINK_LIMIT: break
    snippets=[]
    for piece in parser.text:
        if SIGNAL_WORDS.search(piece):
            line=' '.join(piece.split())[:240]
            if line not in snippets: snippets.append(line)
        if len(snippets)>=15: break
    # Candidates are evidence, not verified brand marks. Never infer identity from a filename.
    logo_candidates=[]; logo_seen=set()
    def candidate(raw,kind,evidence=None):
        if not isinstance(raw,str) or not raw.strip(): return
        resolved=urljoin(url,raw); parts=urlsplit(resolved)
        if parts.scheme!='https' or not parts.hostname or parts.username or parts.password or resolved in logo_seen: return
        logo_seen.add(resolved)
        logo_candidates.append({'url':resolved,'kind':kind,'source':url,'same_host':parts.hostname==urlsplit(url).hostname,'review_required':True,**({'evidence':evidence} if evidence else {})})
    for item in parser.structured:
        logo=item.get('logo')
        if isinstance(logo,dict): logo=logo.get('url') or logo.get('contentUrl')
        candidate(logo,'structured-logo')
    # Header/home-link images are stronger evidence than generic portfolio logos.
    preferred=[image for image in parser.logo_images if image['home_link'] or image['in_header_or_nav']]
    footer=[image for image in parser.logo_images if image['in_footer'] and not (image['home_link'] or image['in_header_or_nav'])]
    generic=[image for image in parser.logo_images if not (image['home_link'] or image['in_header_or_nav'] or image['in_footer'])]
    for image in preferred: candidate(image['url'],'page-logo-image',{k:image[k] for k in ('home_link','in_header_or_nav','alt')})
    for key in ('logo','og:logo'): candidate(parser.meta.get(key),'metadata-logo')
    # Footer logos often identify the site itself; candidates still require review.
    for image in footer: candidate(image['url'],'page-logo-image',{k:image[k] for k in ('home_link','in_header_or_nav','in_footer','alt')})
    for link in parser.links:
        if any(rel in ('icon','apple-touch-icon','apple-touch-icon-precomposed','mask-icon') for rel in link.get('rel','').split()): candidate(link.get('url'),'site-icon')
    for image in generic: candidate(image['url'],'page-logo-image',{k:image[k] for k in ('home_link','in_header_or_nav','alt')})
    for key in ('og:image','twitter:image'):
        candidate(parser.meta.get(key),'social-image')
    headcount = extract_headcount_mentions(parser.paragraphs or parser.text, url)
    locations = (extract_location_mentions(parser.location_markup.excerpts(), url, company_name)
                 if parser.location_markup is not None else [])
    origin = urlsplit(url)
    company_homepage = (company_name is not None and origin.scheme == 'https'
                        and origin.path in ('', '/') and not (origin.query or origin.fragment))
    footer_icons = parser.reviewed_company_footer_icons if canonical == url else []
    labelled_footer = []
    if company_homepage and canonical == url:
        footer_parser = LabelledCompanyFooter(company_name, url)
        footer_parser.feed(html)
        if footer_parser.canonical_seen and not footer_parser.conflicting_identity:
            labelled_footer = footer_parser.links
    return {'title':parser.title,'language':parser.lang,'metadata':metadata,'headings':parser.headings,
            'structured_data':parser.structured[:10],'links':links,'profile_links':profile_links,
            'profile_social_links':profile_social_links(parser.links + parser.company_social_icons + footer_icons,
                                                        company_homepage=company_homepage),
            **({'labelled_company_footer_links': labelled_footer} if labelled_footer else {}),
            'signals':snippets,'evidence':extract_evidence(parser.text,url),
            'amount_mentions':extract_amount_mentions(parser.text,url),'logo_candidates':logo_candidates[:40], 'image_candidates':parser.images,
            **({'press_portrait_observation': press_portrait} if press_portrait else {}),
            **({'issuer_logo_candidates': issuer_logos} if issuer_logos else {}),
            **({'founder_card_links': parser.founder_cards}
               if 0 < len(parser.founder_cards) <= FOUNDER_CARD_LIMIT else {}),
            **({'airtree_cards': parser.airtree_cards} if parser.airtree_cards else {}),
            **({'startmate_demoday_cards': parser.startmate_demoday_cards} if parser.startmate_demoday_cards else {}),
            **({'startmate_demoday_cohort': parser.startmate_demoday_cohort} if parser.startmate_demoday_cohort else {}),
            **({'headcount_mentions': headcount} if headcount else {}),
            **({'location_mentions': locations} if locations else {}),
            **({'press_link_bindings': parser.press_markup.links}
               if parser.press_markup and not parser.press_markup.stopped and parser.press_markup.links else {}),
            **({'grant_selection_candidates': grant_selections} if grant_selections else {}),
            'tables':parser.tables,'article_markup':parser.article_markup.evidence()}

def follow_links(extracted,base,max_follow):
    if max_follow<=0: return []
    host=urlsplit(base).hostname; found=[]
    for item in extracted['links']:
        u=item.get('url',''); p=urlsplit(u)
        if p.scheme=='https' and p.hostname==host and FOLLOW_WORDS.search(item.get('text','')):
            clean=urlunsplit((p.scheme,p.netloc,p.path,p.query,''))
            if clean!=base and clean not in found: found.append(clean)
        if len(found)>=max_follow: break
    return found

def scope_url(url, host):
    """Conservative document identity: no aliases, traversal or ambiguous encodings."""
    if not isinstance(url,str) or len(url)>4096 or url!=url.strip():
        raise CrawlError('Invalid scoped document URL')
    normalized=normalize_request_url(url)
    parts=urlsplit(normalized)
    if (parts.scheme!='https' or parts.hostname!=host or parts.username or parts.password
        or parts.port not in (None,443) or parts.fragment or urlsplit(url).fragment):
        raise CrawlError('Scoped document must be on the approved HTTPS host without a fragment')
    # Exact paths only. Reject encodings and path forms which servers/proxies may
    # reinterpret rather than broadening the approved document through aliases.
    if ('%' in parts.path or '\\' in parts.path or ';' in parts.path or '//' in parts.path
        or any(x in ('.','..') or x.rstrip(' .')!=x for x in parts.path.split('/') if x)):
        raise CrawlError('Ambiguous scoped document path')
    return urlunsplit(('https',parts.hostname,parts.path or '/',parts.query,''))


def parse_crawl_scope(raw, seed_url):
    """An opt-in narrowing of existing approval, never a new source approval."""
    if not raw or not raw.strip(): return None  # preserve existing reviewed rows
    if len(raw)>65536: raise CrawlError('Crawl scope exceeds size limit')
    def unique_object(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise CrawlError('Duplicate crawl scope key')
            result[key]=value
        return result
    try: scope=json.loads(raw,object_pairs_hook=unique_object)
    except (ValueError,TypeError,RecursionError) as exc: raise CrawlError('Invalid crawl scope JSON') from exc
    if (not isinstance(scope,dict) or set(scope)-{'version','allowed_urls','denied_urls','max_follow'}
        or type(scope.get('version')) is not int or scope['version']!=1
        or type(scope.get('max_follow')) is not int or not 0<=scope['max_follow']<=20):
        raise CrawlError('Invalid crawl scope contract')
    host=urlsplit(seed_url).hostname
    for field in ('allowed_urls','denied_urls'):
        values=scope.get(field,[])
        if not isinstance(values,list) or len(values)>100 or (field=='allowed_urls' and not values):
            raise CrawlError('Crawl scope requires bounded document lists')
        scope[field]=list(dict.fromkeys(scope_url(value,host) for value in values))
    check_crawl_scope(seed_url,scope,host)
    return scope


def check_crawl_scope(url, scope, host):
    if scope is None: return
    key=scope_url(url,host)
    if key in scope['denied_urls'] or key not in scope['allowed_urls']:
        raise CrawlError('URL is outside the approved document scope')


def scoped_request(transport, url, host, scope, validators=None):
    """Check before transport and on every redirect; verify returned URL as well."""
    extra={'validators':validators} if validators else {}
    if scope is None: return transport.request(url,host,**extra)
    guard=lambda target: check_crawl_scope(target,scope,host)
    guard(url)
    result=transport.request(url,host,redirect_guard=guard,**extra)
    guard(result[3])
    return result


def _response_validators(headers):
    """(etag, last_modified) from a response header dict, case-insensitive."""
    etag=None; last_modified=None
    for key,value in (headers or {}).items():
        if not isinstance(value,str) or not value.strip(): continue
        lowered=str(key).lower()
        if lowered=='etag': etag=value.strip()
        elif lowered=='last-modified': last_modified=value.strip()
    return etag,last_modified


def validate_seed_headers(headers):
    """Reject ambiguous reserved policy spelling instead of dropping its scope."""
    headers=headers or []
    if any(not re.fullmatch(r'[a-z][a-z0-9_]*',header) for header in headers):
        raise CrawlError('Malformed seed CSV header; exact lowercase snake_case required')
    semantic=[header.strip().casefold() for header in headers]
    if len(semantic)!=len(set(semantic)):
        raise CrawlError('Ambiguous duplicate seed CSV columns')
    if any(key=='crawl_scope' and header!='crawl_scope' for header,key in zip(headers,semantic)):
        raise CrawlError('Malformed reserved crawl_scope header')


def require_scoped_launcher(path):
    """New CLIs reject scoped inputs outside the digest-verified route."""
    if path is None: return
    with open(path,newline='',encoding='utf-8-sig') as handle:
        reader=csv.DictReader(handle); validate_seed_headers(reader.fieldnames)
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise CrawlError('Seed CSV row width does not match header')
            if (row.get('crawl_scope') or '').strip() and not globals().get('__implementation__'):
                raise CrawlError('Scoped CLI input requires the reviewed digest-verified launcher')


def load_approved_csv(path,valid_names,require_qid=True):
    with open(path,newline='',encoding='utf-8-sig') as handle:
        reader=csv.DictReader(handle)
        validate_seed_headers(reader.fieldnames)
        return parse_approved_rows(reader,valid_names,require_qid)

def parse_approved_rows(rows,valid_names,require_qid=True):
    """Shared approval validation for file and pinned in-memory planning inputs."""
    result=[]; seen=set()
    for row in rows:
        validate_seed_headers([key for key in row if key is not None])
        if None in row or any(value is None for value in row.values()):
            raise CrawlError('Seed CSV row width does not match header')
        name=(row.get('partner') or '').strip(); qid=(row.get('qid') or '').strip(); url=(row.get('official_website') or '').strip()
        if (row.get('approved') or '').strip().lower() not in ('yes','true','1'): continue
        parsed=urlsplit(url)
        if (name not in valid_names or (qid and not re.fullmatch(r'Q[1-9]\d*',qid)) or (require_qid and not qid) or parsed.scheme!='https'
            or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,443)):
            raise CrawlError(f'Invalid approved row for {name!r}')
        try: ipaddress.ip_address(parsed.hostname)
        except ValueError: pass
        else: raise CrawlError(f'IP-literal website for {name!r} is not accepted')
        if name in seen: raise CrawlError(f'Multiple approved candidates for {name}')
        hosts=[]
        for host in (row.get('asset_hosts') or '').split('|'):
            host=host.strip().lower()
            if not host: continue
            if (len(host)>253 or not re.fullmatch(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host)
                or host.endswith('.local')):
                raise CrawlError(f'Invalid asset host for {name!r}')
            if host not in hosts: hosts.append(host)
        if len(hosts)>5: raise CrawlError(f'Too many asset hosts for {name!r}')
        scope=parse_crawl_scope(row.get('crawl_scope'),url)
        seen.add(name); result.append({'name':name,'qid':qid,'url':url,'description':(row.get('description') or '')[:500],'asset_hosts':hosts,**({'crawl_scope':scope} if scope is not None else {})})
    return result

def write_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True); temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(temporary,path)

def utc_now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
def stamp(): return dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')

_SAMPLER=None
_SAMPLER_TRIED=False

def _sampler():
    """Load scripts/crawl_sampling.py on first use (advisory only).

    crawl.py is also loaded via importlib in tests, where the scripts
    directory is not on sys.path, so the sibling import needs the fallback.
    Returns None when the sampler is unavailable; callers then run
    unsampled, in input order, and skip-unchanged stays disabled.
    """
    global _SAMPLER,_SAMPLER_TRIED
    if _SAMPLER_TRIED: return _SAMPLER
    _SAMPLER_TRIED=True
    try:
        import crawl_sampling as module
    except ImportError:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        try:
            import crawl_sampling as module
        except ImportError:
            return None
    _SAMPLER=module
    return _SAMPLER

_LEDGER=None
_LEDGER_TRIED=False

def _coverage_ledger():
    """Load scripts/crawl_coverage_ledger.py on first use (advisory only).

    Mirrors _sampler(): crawl.py is also loaded via importlib in tests,
    where the scripts directory is not on sys.path, so the sibling
    import needs the fallback. Returns None when the ledger module is
    unavailable; a ledger failure must never fail the crawl.
    """
    global _LEDGER,_LEDGER_TRIED
    if _LEDGER_TRIED: return _LEDGER
    _LEDGER_TRIED=True
    try:
        import crawl_coverage_ledger as module
    except ImportError:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        try:
            import crawl_coverage_ledger as module
        except ImportError:
            return None
    _LEDGER=module
    return _LEDGER

def _stored_validators(source_state, url):
    """Stored HTTP validators for one source's seed URL, or None.

    The read side of issue #77's revalidation pair: the sampler's
    record_run_outcomes stores the seed page's ETag / Last-Modified in
    the source state keyed by the seed URL, and the transport turns the
    dict returned here into If-None-Match / If-Modified-Since. None
    means no validators are on record, so the caller must fetch
    unconditionally.
    """
    record=((source_state or {}).get('sources') or {}).get(url) or {}
    validators={}
    etag=record.get('etag'); last_modified=record.get('last_modified')
    if isinstance(etag,str) and etag.strip(): validators['etag']=etag.strip()
    if isinstance(last_modified,str) and last_modified.strip(): validators['last_modified']=last_modified.strip()
    return validators or None


def _apply_sampling(entries, state, key='url'):
    """Order source entries by sampler priority; returns (ordered, skipped).

    Without a state (or without the sampler module) entries are returned
    unchanged and nothing is skipped: sampling is advisory. Only the
    3+-failure backoff drops a source, and it is reported via ``skipped``.
    """
    if state is None: return list(entries),[]
    sampler=_sampler()
    if sampler is None: return list(entries),[]
    return sampler.order_sources(entries,state,key=key)

def partner_update_candidates(snapshot, approved, reviewed=None):
    """Prepare unreviewed evidence for MCP; never write catalogue data.

    ``reviewed`` optionally maps a partner name to its reviewed record
    from data/partners-reviewed.json. A candidate whose fresh site
    description AND website both match the reviewed record is unchanged
    since import, so it is skipped and counted in ``skipped_unchanged``
    instead of being re-emitted for review. This fixes #349: the previous
    implementation compared against the reviewed record's
    ``site_description``, a field reviewed records do not carry (they
    carry ``description``), so the skip never fired. Names with no
    reviewed record, or with an empty description on either side, are
    always emitted: absence of evidence is not evidence of no change.
    """
    if snapshot.get('mode') not in ('sites', 'logos') or not isinstance(snapshot.get('results'), list):
        raise CrawlError('Expected a sites or logos crawl snapshot')
    seeds={(row['name'],row['url']) for row in approved}
    sampler=_sampler() if isinstance(reviewed,dict) else None
    candidates=[]; skipped=0; skipped_names=[]
    for row in snapshot['results']:
        if (row.get('name'),row.get('url')) not in seeds: continue
        page=next((p for p in row.get('pages',[]) if p.get('status')=='ok' and p.get('url')==row['url']),None)
        if not page: continue
        description=page.get('metadata',{}).get('description') or page.get('metadata',{}).get('og:description') or ''
        description=' '.join(description.split())[:500]
        if len(description)<8: continue
        candidate={'name':row['name'],'review_required':True,'evidence_url':page.get('final_url',row['url']),'captured_at':page.get('checked_at',''), 'site_description':description, 'suggested_record':{'website':row['url'],'description':description,'source':page.get('final_url',row['url'])}}
        record=reviewed.get(row['name']) if isinstance(reviewed,dict) else None
        if (record is not None and sampler is not None
                and sampler.should_skip_unchanged(candidate,record)):
            skipped+=1; skipped_names.append(row['name']); continue
        candidates.append(candidate)
    return {'version':1,'mode':'partner-update-candidates','warning':'Unreviewed extracted text; verify identity, source and claims, then add the review date before MCP validation.','candidates':candidates,'skipped_unchanged':skipped,'skipped_unchanged_names':skipped_names}

def _first_page_error(pages):
    """Reason recorded by the first non-ok page, if any.

    Passed as ``error=`` to the progress reporter so a failed source's
    cause survives in the durable crawl-progress record (critique R2 F3).
    """
    for page in pages:
        if page.get('status')!='ok':
            return page.get('reason')
    return None

def crawl_sites(catalogue,args,transport,source_state=None,progress=None):
    entries=[{'id':item['id'],'name':item['name'],'url':item['url'],'additional_urls':item.get('extra',[])} for item in catalogue['opportunities']]
    if args.partners_only: entries=[]
    if args.only: entries=[x for x in entries if x['id'] in set(args.only)]
    if args.approved:
        entries += [{'id':'partner:'+(x['qid'] or 'url-'+hashlib.sha256(x['url'].encode()).hexdigest()[:16]),'name':x['name'],'url':x['url'],'asset_hosts':x['asset_hosts'],**({'crawl_scope':x['crawl_scope']} if 'crawl_scope' in x else {})} for x in load_approved_csv(args.approved,set(catalogue['partnerLeads']),require_qid=False)]
    entries,sampling_skipped=_apply_sampling(entries,source_state)
    entries=entries[:args.limit] if args.limit else entries
    if not entries: raise CrawlError('No site seeds matched the requested options')
    if progress: progress.set_total(args.mode,len(entries))
    results=[]; seen={}
    for item in entries:
        seeds=list(dict.fromkeys([item['url'],*item.get('additional_urls',[])]))
        queue=seeds[:]; pages=[]
        scope=item.get('crawl_scope'); follow=min(args.follow,scope['max_follow']) if scope else args.follow
        while queue and len(pages)<len(seeds)+follow:
            url=queue.pop(0)
            cache_key=(url,json.dumps(scope,sort_keys=True))
            if cache_key in seen: pages.append(seen[cache_key]); continue
            try:
                # Extraction needs a page body, including to discover follow
                # links. Source-state stores validators, not the prior body.
                status,headers,body,final=scoped_request(transport,url,urlsplit(item['url'] if scope else url).hostname,scope)
                if status==304: raise CrawlError('HTTP 304 without a saved page body')
                if status!=200: raise CrawlError(f'HTTP {status}')
                content_type=headers.get('Content-Type','').lower()
                if content_type and 'html' not in content_type: raise CrawlError(f'not HTML: {content_type[:100]}')
                page={'url':url,'final_url':final,'checked_at':utc_now(),'status':'ok','http_status':status,**extract_page(body,final)}
                etag,last_modified=_response_validators(headers)
                if etag: page['etag']=etag
                if last_modified: page['last_modified']=last_modified
                if len(pages)==0 and follow: queue.extend(u for u in follow_links(page,final,follow) if u not in queue)
            except (CrawlError,ValueError) as exc: page={'url':url,'checked_at':utc_now(),'status':'skipped','reason':str(exc)}
            seen[cache_key]=page; pages.append(page)
        row={**item,'pages':pages}
        if source_state is not None: row['sampling_priority']=item.get('sampling_priority')
        results.append(row)
        if progress: progress.source_done(args.mode,item['name'],failed=not any(p['status']=='ok' for p in pages),error=_first_page_error(pages))
        print(f"[{len(results)}/{len(entries)}] {item['name']}: {pages[0]['status']}",file=sys.stderr)
    output={'version':1,'mode':'sites','generated_at':utc_now(),'results':results,
            'coverage':page_fetch_coverage(results)}
    if source_state is not None: output['sampling_skipped']=sampling_skipped
    return output

PROFILE_PAGE_RULES={
    'people':re.compile(r'\b(team|people|leadership|our people|who we are)\b',re.I),
    'companies':re.compile(r'\b(portfolio|companies|investments|our founders)\b',re.I),
}
PROFILE_INDEX_PATHS={
    'people':re.compile(r'/(?:team|our-team|people|our-people|leadership|who-we-are)(?:\.html)?/?',re.I),
    'companies':re.compile(r'/(?:portfolio|companies|our-companies|investments)(?:\.html)?/?',re.I),
}
PROFILE_PATH_RULES={
    'people':re.compile(r'/(team|people|leadership|members?)/[^/]+',re.I),
    'companies':re.compile(r'/(portfolio|companies|investments?)/[^/]+',re.I),
}
PROFILE_GENERIC=re.compile(r'^(view|learn more|read more|meet|contact|all|our team|team|people|portfolio|companies|investments|about|careers|jobs|news|home|founders|apply|see all)\b',re.I)
# Link text that is a call-to-action or badge rather than a name. Unlike
# PROFILE_GENERIC (navigation labels, skipped outright), these links point
# at a real person/company page, so R1 derives the name from the URL slug.
PROFILE_GENERIC_TEXT=re.compile(r'^\(?\s*(full profile|view profile|see profile|profile|link|view more|more|details)\s*\)?$',re.I)
PROFILE_ROUND_BADGE=re.compile(r'^(?:pre-seed|seed|series [a-f](?:-\d+)?|bridge|grant|convertible|debt|equity)\b.*\b(?:19|20)\d{2}\b',re.I)
# Portfolio titles tag exited holdings in the name itself (HTGF:
# "c-LEcta (Exit)", "Fidlock (Exit)", #1434). The parenthesised tag is
# the investor's holding status, not part of the company name; strip
# it before the name is keyed, keeping the raw link text as evidence.
# Mirrors build-review-queue.py's strip_status_tag for artifacts
# produced before this guard.
PROFILE_STATUS_TAG=re.compile(r'\s*\(\s*exit(?:ed)?\s*\)\s*$',re.I)

# News/publication hosts (#1385): an outbound portfolio-page link to a
# publication article is press coverage, not a portfolio company. The
# StartX companies page linked a 2013 WSJ Digits article and
# slugifying its host queued a fake "blogs" lead. Never emit a lead
# for a publication-host link, and never derive a name that is just a
# generic host label. Registrable domains; mirrors
# build-review-queue.py's queue-side defence for older artifacts.
NEWS_PUBLICATION_DOMAINS=frozenset({
    'wsj.com','nytimes.com','ft.com','bloomberg.com','reuters.com',
    'forbes.com','techcrunch.com','venturebeat.com',
    'businessinsider.com','axios.com','cnbc.com','wired.com',
    'theverge.com','theguardian.com','washingtonpost.com',
    'economist.com','sifted.eu','eu-startups.com','crunchbase.com',
    'afr.com','smh.com.au','theage.com.au','startupdaily.net',
    'smartcompany.com.au','innovationaus.com','zdnet.com',
    'theregister.com','arstechnica.com','fastcompany.com','inc.com',
    'entrepreneur.com','fortune.com','barrons.com','marketwatch.com',
    'theinformation.com',
})
GENERIC_HOST_LABELS=frozenset({
    'www','blog','blogs','news','press','articles','journal',
    'magazine','app','portal','login','mail','shop','store',
})
_TWO_LABEL_SUFFIXES=frozenset({
    'co.uk','org.uk','ac.uk','com.au','net.au','org.au','co.nz',
    'com.br','co.in','com.sg','com.hk','co.jp',
})

def is_news_publication_url(url):
    """True when url is on a known news/publication host (#1385)."""
    try:
        host=(urlsplit(url).hostname or '').lower()
    except ValueError:
        return False
    if host.startswith('www.'): host=host[4:]
    labels=[label for label in host.split('.') if label]
    if len(labels)<2: return False
    if '.'.join(labels[-2:]) in _TWO_LABEL_SUFFIXES:
        if len(labels)<3: return False
        domain='.'.join(labels[-3:])
    else:
        domain='.'.join(labels[-2:])
    return domain in NEWS_PUBLICATION_DOMAINS

def strip_status_tag(name):
    stripped=PROFILE_STATUS_TAG.sub('',str(name)).strip()
    return stripped or name
# Link text longer than this is a card/theme label, not a name (Main Sequence
# theme + tagline, Blackbird role + quote). It is only slug-derived when the
# slug's words appear in the text, so a genuinely long name is never replaced.
# 40 chars: no clean person/company name in the run #44 data exceeds it --
# every longer link text is a label or a name plus role/tagline text.
PROFILE_LONG_LABEL=40

SIDESTAGE_PROFILE_HOME = 'https://www.sidestage.vc/'


def is_sidestage_profile_home(page, base):
    return (base in (SIDESTAGE_PROFILE_HOME, SIDESTAGE_PROFILE_HOME[:-1])
            and page.get('final_url') == SIDESTAGE_PROFILE_HOME)


def sidestage_home_team_batch(page):
    """Use visible Team headings, never the placeholder text or inferred slug."""
    headings = {}
    in_team = False
    for heading in page.get('headings', []):
        level = heading['level']
        label = ' '.join(heading['text'].split())
        if level in ('h1', 'h2'):
            in_team = level == 'h2' and label.casefold() == 'team'
        elif in_team and level == 'h3' and re.fullmatch(r'[^\W\d_]+(?:[ -][^\W\d_]+)+', label):
            key = label.casefold().replace(' ', '-')
            headings.setdefault(key, set()).add(label)

    links = page.get('profile_links', [])[:PROFILE_LINK_LIMIT]
    matches = {}
    for link in links:
        url = link['url']
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc, parts.query, parts.fragment) != ('https', 'www.sidestage.vc', '', ''):
            continue
        match = re.fullmatch(r'/team/([a-z]+(?:-[a-z]+)+)(?:-[0-9]+)?', parts.path)
        if not match or link.get('text') != 'Dummy Link': continue
        key = match[1]
        if key in headings:
            matches.setdefault(key, set()).add(url)
    rows = [
        {'kind': 'people', 'name': next(iter(headings[key])), 'candidate_url': next(iter(urls)),
         'source_url': page['final_url'], 'checked_at': page['checked_at'],
         'name_evidence': 'homepage-team-heading-and-profile-path',
         'link_text': 'Dummy Link', 'review_required': True}
        for key, urls in matches.items() if len(urls) == len(headings[key]) == 1
    ]
    returned = rows[:PROFILE_LEAD_LIMIT]
    return returned, {
        'eligible_within_retained_links': len(rows), 'returned': len(returned),
        'omitted_by_lead_limit': len(rows)-len(returned), 'profile_links_at_limit': len(links)==PROFILE_LINK_LIMIT,
    }


def profile_landing_links(page, base, max_follow, include_about=False, *, founder_sources=()):
    """Select bounded same-host profile pages, with location pages for startups."""
    if max_follow<=0: return []
    host=urlsplit(base).hostname; selected=[]
    rules=dict(PROFILE_PAGE_RULES)
    if include_about:
        rules['about']=re.compile(r'\b(about|our company)\b',re.I)
        if founder_sources and max_follow >= 2:
            rules['press-kit']=re.compile(r'/press-kit/?')
        rules['contact']=LOCATION_CONTACT_PATH
    for kind,pattern in rules.items():
        preferred_path=PROFILE_INDEX_PATHS.get(kind)
        fallback=None
        for link in page.get('profile_links',[]):
            parts=urlsplit(link.get('url',''))
            if parts.scheme!='https' or parts.hostname!=host or parts.username or parts.password: continue
            if kind == 'press-kit':
                # Follow only a homepage-linked issuer page already reviewed as
                # founder evidence. Do not prefer marketing/news links on labels alone.
                if (not pattern.fullmatch(parts.path) or parts.netloc != urlsplit(base).netloc
                        or parts.query or evidence_text(link.get('text'), 140).casefold() != 'press kit'
                        or evidence_url(link.get('url'), base) not in founder_sources):
                    continue
            elif kind == 'contact':
                if not pattern.fullmatch(parts.path): continue
            elif not pattern.search(link.get('text','')+' '+parts.path.replace('-',' ')): continue
            if parts.netloc == STARTMATE_HOST and parts.path.startswith('/portfolio-companies/'): continue
            if kind in PROFILE_PATH_RULES and PROFILE_PATH_RULES[kind].search(parts.path): continue
            clean=urlunsplit((parts.scheme,parts.netloc,parts.path,parts.query,''))
            if (kind=='people' and is_sidestage_profile_home(page,base)
                and clean==SIDESTAGE_PROFILE_HOME+'outliers-report-2025'
                and link.get('text','').casefold().startswith('thought leadership ')): continue
            if clean==base or any(x['url']==clean for x in selected): continue
            candidate={'kind':kind,'url':clean}
            # A broad label/path word can match a theme or a founder portal.
            # Prefer the direct root index when it is already an eligible
            # same-host link; otherwise keep the original first match.
            if preferred_path is None or preferred_path.fullmatch(parts.path):
                fallback=candidate
                break
            if fallback is None: fallback=candidate
        if fallback is not None: selected.append(fallback)
        if len(selected)>=max_follow: break
    # Startmate's demo-day page is a companies source in its own right
    # (the current cohort), never a substitute for the portfolio index:
    # select it in addition when a fetched page links it and a follow
    # slot remains.
    if len(selected) < max_follow:
        for link in page.get('profile_links', []):
            parts = urlsplit(link.get('url', ''))
            if not (parts.scheme == 'https' and parts.netloc == STARTMATE_HOST
                    and parts.path in ('/demo-day', '/demo-day/')):
                continue
            clean = urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))
            if clean != base and not any(x['url'] == clean for x in selected):
                selected.append({'kind': 'companies', 'url': clean})
            break
    return selected[:max_follow]

def slug_derived_name(url):
    """Derive a display name from the last URL path segment, title-cased.

    Inferred, never verified: callers flag it with ``name_source: url_slug``
    and the row still requires review. Returns None when no usable segment
    exists (empty, numeric-only, or shorter than two characters).
    """
    try:
        parts=urlsplit(url)
    except ValueError:
        return None
    segments=[segment for segment in parts.path.split('/') if segment]
    if not segments: return None
    last=unquote(segments[-1]).strip(' .')
    words=[word for word in re.split(r'[-_]+',last) if word]
    if not words: return None
    name=' '.join(words).title()
    if len(name)<2 or name.replace(' ','').isdigit(): return None
    # A lone generic host label (blogs/www/news/...) is a URL
    # fragment, never a company or person name (#1385).
    if len(words)==1 and words[0].casefold() in GENERIC_HOST_LABELS:
        return None
    return name

def _is_category_label_text(name,url):
    """True when long link text is a card/theme label for the slug's entity.

    The slug's words (trailing numeric disambiguators dropped, e.g.
    ``gilmour-space-2``) must appear as a contiguous run in the text, so a
    long genuine name is never mistaken for a label.
    """
    if len(name)<=PROFILE_LONG_LABEL: return False
    try:
        segments=[segment for segment in urlsplit(url).path.split('/') if segment]
    except ValueError:
        return False
    if not segments: return False
    slug_words=re.findall(r'[a-z0-9]+',unquote(segments[-1]).casefold())
    while slug_words and slug_words[-1].isdigit(): slug_words.pop()
    if not slug_words: return False
    text_words=re.findall(r'[a-z0-9]+',name.casefold())
    return any(text_words[i:i+len(slug_words)]==slug_words
               for i in range(len(text_words)-len(slug_words)+1))

def airtree_card_batch(partner, page):
    """Build company leads from Airtree card observations, not links.

    Cards have no per-company URL, so every candidate points at the
    portfolio page itself. The combined partnered stage+year string is
    carried un-split as context; it is not treated as a funding round.
    Nameless cards and names with conflicting card observations are
    counted unresolved, never guessed.
    """
    cards = page.get('airtree_cards', [])[:AIRTREE_CARD_LIMIT]
    source_url = page['final_url']
    by_name = {}
    unresolved = 0
    for card in cards:
        if not isinstance(card, dict):
            unresolved += 1
            continue
        name = ' '.join(str(card.get('name', '')).split())
        if (not (2 <= len(name) <= 100) or PROFILE_GENERIC.match(name)
                or USV_INVESTMENT_LABEL.match(name)):
            unresolved += 1
            continue
        signature = tuple(' '.join(str(card.get(field, '')).split())
                          for field in ('description', 'partnered', 'category', 'founded'))
        key = name.casefold()
        if key in by_name and by_name[key][0] != signature:
            by_name[key] = None  # Conflicting observations: do not guess.
        elif key not in by_name:
            by_name[key] = (signature, name)
    rows = []
    for key, entry in by_name.items():
        if entry is None:
            unresolved += 1
            continue
        (description, partnered, category, founded), name = entry
        if len(rows) >= PROFILE_LEAD_LIMIT:
            continue
        rows.append({'partner': partner, 'kind': 'companies', 'name': name,
                     'candidate_url': source_url, 'source_url': source_url,
                     'checked_at': page['checked_at'], 'context': description[:400],
                     'name_evidence': 'portfolio-card-company-name',
                     'portfolio_card_text': partnered,
                     **({'description': description} if description else {}),
                     **({'partnered': partnered} if partnered else {}),
                     **({'category': category} if category else {}),
                     **({'founded': founded} if founded else {}),
                     'review_required': True})
    eligible = sum(1 for entry in by_name.values() if entry is not None)
    coverage = {'eligible_within_retained_links': eligible, 'returned': len(rows),
                'omitted_by_lead_limit': eligible - len(rows),
                'profile_links_at_limit': len(cards) >= AIRTREE_CARD_LIMIT,
                'unresolved_name_within_retained_links': unresolved}
    return rows, coverage


def startmate_demoday_batch(partner, page):
    """Build company leads from Startmate demo-day cohort cards.

    Cards have no per-company URL (the only anchor is a mailto intro
    request), so every candidate points at the demo-day page itself. The
    cohort named by the page eyebrow is carried as the staged
    relationship in the curated style ('Winter 2026 accelerator
    cohort'); a pitching slot is staged evidence for review, not a
    published relationship. Nameless cards and names with conflicting
    card observations are counted unresolved, never guessed.
    """
    cards = page.get('startmate_demoday_cards', [])[:STARTMATE_DEMODAY_CARD_LIMIT]
    source_url = page['final_url']
    relationship = startmate_cohort_relationship(page.get('startmate_demoday_cohort', ''))
    by_name = {}
    unresolved = 0
    for card in cards:
        if not isinstance(card, dict):
            unresolved += 1
            continue
        name = ' '.join(str(card.get('name', '')).split())
        description = ' '.join(str(card.get('description', '')).split())
        if (not (2 <= len(name) <= 100) or PROFILE_GENERIC.match(name)
                or USV_INVESTMENT_LABEL.match(name)):
            unresolved += 1
            continue
        key = name.casefold()
        if key in by_name and by_name[key][0] != description:
            by_name[key] = None  # Conflicting observations: do not guess.
        elif key not in by_name:
            by_name[key] = (description, name)
    rows = []
    for key, entry in by_name.items():
        if entry is None:
            unresolved += 1
            continue
        description, name = entry
        if len(rows) >= PROFILE_LEAD_LIMIT:
            continue
        rows.append({'partner': partner, 'kind': 'companies', 'name': name,
                     'candidate_url': source_url, 'source_url': source_url,
                     'checked_at': page['checked_at'], 'context': description[:400],
                     'name_evidence': 'demo-day-card-company-heading',
                     **({'description': description} if description else {}),
                     **({'cohort': relationship} if relationship else {}),
                     'review_required': True})
    eligible = sum(1 for entry in by_name.values() if entry is not None)
    coverage = {'eligible_within_retained_links': eligible, 'returned': len(rows),
                'omitted_by_lead_limit': eligible - len(rows),
                'profile_links_at_limit': len(cards) >= STARTMATE_DEMODAY_CARD_LIMIT,
                'unresolved_name_within_retained_links': unresolved}
    return rows, coverage


def profile_lead_batch(partner, page, kind):
    """Count eligible observations only within the bounded retained link set.

    Names come from link text or, on Startmate/USV portfolio cards, from
    the card's company-name evidence (never guessed: a USV link without
    evidence is counted unresolved, not named). Plain link text that is a
    generic CTA/badge (``( FULL PROFILE )``, ``link``, round badges like
    ``Seed, 2019``), a long card/theme label, or missing yields a
    slug-derived name (``name_source: url_slug``) instead of the badge
    text. Slug names are inferred and still require review; the original
    link text is kept on derived rows as ``link_text`` evidence (a round
    badge, for instance, still records the round and year). Card-evidence
    rows keep main's shape (``name_evidence``) and carry no name_source.
    """
    rows=[]; seen=set()
    links = page.get('profile_links', [])[:PROFILE_LINK_LIMIT]
    source = urlsplit(page['final_url'])
    if kind == 'companies' and airtree_portfolio_page(source):
        return airtree_card_batch(partner, page)
    if kind == 'companies' and startmate_demo_day_page(source):
        return startmate_demoday_batch(partner, page)
    startmate = kind == 'companies' and startmate_portfolio_page(source)
    usv = kind == 'companies' and usv_portfolio_path(source)
    unresolved_usv = set()
    for link in links:
        url=link.get('url',''); parts=urlsplit(url)
        card = startmate and startmate_portfolio_card(parts)
        if usv:
            if not usv_portfolio_card(parts): continue
            label_evidence = link.get('portfolio_company_name_evidence')
            usv_name = link.get('portfolio_company_name', '')
            if (not usv_portfolio_page(source) or label_evidence not in USV_NAME_EVIDENCE
                    or not isinstance(usv_name, str) or not 2 <= len(' '.join(usv_name.split())) <= 100
                    or USV_INVESTMENT_LABEL.match(' '.join(usv_name.split()))):
                unresolved_usv.add(url)
                continue
        raw_name = link.get('portfolio_company_name','') if card or usv else link.get('text','')
        raw_name = ' '.join(str(raw_name).split()).strip()
        status_tagged = kind == 'companies' and strip_status_tag(raw_name) != raw_name
        tagged_name = raw_name
        if status_tagged:
            raw_name = strip_status_tag(raw_name)
        if parts.scheme!='https' or not parts.hostname or parts.username or parts.password: continue
        # Press coverage is not a portfolio entry (#1385): never
        # emit a lead whose candidate link is a publication article.
        if is_news_publication_url(url): continue
        if not card and not PROFILE_PATH_RULES[kind].search(parts.path): continue
        if card or usv:
            name=raw_name; name_source=None
            if not (2<=len(name)<=100) or (not usv and PROFILE_GENERIC.match(name)): continue
        else:
            if PROFILE_GENERIC.match(raw_name): continue
            name=raw_name; name_source='link_text'
            if (not name or PROFILE_GENERIC_TEXT.match(name) or PROFILE_ROUND_BADGE.match(name)
                    or _is_category_label_text(name,url)):
                derived=slug_derived_name(url)
                if not derived: continue
                name=derived; name_source='url_slug'
            if not (2<=len(name)<=100): continue
        key=(name.casefold(),url)
        if key in seen: continue
        seen.add(key)
        if len(rows) >= PROFILE_LEAD_LIMIT: continue
        rows.append({'partner':partner,'kind':kind,'name':name,'candidate_url':url,
                     **({'name_source':name_source} if name_source else {}),
                     **({'link_text':tagged_name} if (name_source=='url_slug' or status_tagged) and tagged_name else {}),
                     'source_url':page['final_url'],'checked_at':page['checked_at'],
                     'context':link.get('context','')[:400],'review_required':True})
        if card: rows[-1]['name_evidence'] = 'portfolio-card-company-heading'
        if usv:
            rows[-1]['name_evidence'] = label_evidence
            rows[-1]['portfolio_card_text'] = link.get('text', '')[:140]
    coverage = {'eligible_within_retained_links':len(seen), 'returned':len(rows),
                'omitted_by_lead_limit':len(seen)-len(rows), 'profile_links_at_limit':len(links)==PROFILE_LINK_LIMIT}
    if usv: coverage['unresolved_name_within_retained_links'] = len(unresolved_usv)
    return rows, coverage


def extract_profile_leads(partner, page, kind):
    """Collect labelled links as unreviewed leads, never infer investment or employment."""
    return profile_lead_batch(partner, page, kind)[0]

def extract_profile_media_leads(partner, page, kind):
    """Keep labelled image and social URLs as unverified research, never as identity assertions."""
    rows=[]; seen_images=set()
    images=page.get('image_candidates',[])
    label_paths={}
    for image in images:
        label=evidence_text(image.get('alt'),160).casefold()
        if label:
            parts=urlsplit(image['url'])
            label_paths.setdefault(label,set()).add((parts.netloc.lower(),parts.path))
    for image in images:
        # This page already fixes the subject, source, time and kind. Keep
        # distinct labels and URLs (including query variants) as evidence.
        url=image['url']; label=image.get('alt','')
        key=(url,label)
        if key in seen_images: continue
        seen_images.add(key)
        row={'partner':partner,'kind':'image','page_kind':kind,'name':label,
             'candidate_url':url,'source_url':page['final_url'],
             'checked_at':page['checked_at'],'review_required':True}
        # The raw label is not a person match. Signal reuse across observed
        # image paths, not query/fragment variants or duplicate DOM nodes.
        paths=len(label_paths.get(evidence_text(label,160).casefold(),()))
        if paths>1: row['label_distinct_image_paths']=paths
        rows.append(row)
        if len(rows)>=100: break
    # Older saved pages have only the mixed link window. Never treat an
    # explicitly empty new anchor set as permission to reuse resource hints.
    links=page.get('profile_social_links')
    if links is None: links=profile_social_links(page.get('links',[]))
    for item in links:
        rows.append({'partner':partner,'kind':'social','page_kind':kind,'name':item['text'],
                     'candidate_url':item['url'],'source_url':page['final_url'],
                     'checked_at':page['checked_at'],'review_required':True})
    return rows[:150]

def evidence_text(value, limit=300):
    return ' '.join(value.split())[:limit] if isinstance(value,str) else ''


def evidence_url(value, source):
    """Validate the syntax of an HTTPS candidate without making a request."""
    if not isinstance(value,str) or not value or len(value)>2048 or value!=value.strip():
        return None
    if '\\' in value or any(ord(char)<32 or ord(char)==127 for char in value):
        return None
    try:
        reference=urlsplit(value)
        if ((reference.scheme and reference.scheme!='https')
            or ((reference.scheme or value.startswith('//')) and not reference.netloc)):
            return None
        resolved=urljoin(source,value)
        parts=urlsplit(resolved)
        host=parts.hostname or ''
        if (parts.query or host.endswith('.local')
            or not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,63}',host)):
            return None
        return scope_url(resolved,host)
    except (CrawlError,ValueError):
        return None


def structured_types(subject):
    names=subject.get('@type',[])
    if isinstance(names,str): names=[names]
    if not isinstance(names,list): return set()
    return {name.removeprefix('https://schema.org/').removeprefix('http://schema.org/')
            for name in names if isinstance(name,str)}


def matches_organization(subject, company, source):
    official=evidence_url(company['website'],source)
    return (official is not None and isinstance(subject,dict)
            and evidence_text(subject.get('name')).casefold()==company['name'].casefold()
            and evidence_url(subject.get('url'),source)==official)


def organization_social_claims(subjects, source):
    """Map social profile URLs declared by an already-matched organization.

    This is source attribution, not verification of the destination account.
    Never follow the resulting links or attach them to a person.
    """
    claims, seen = [], set()
    for subject in subjects:
        links = subject.get('sameAs')
        if isinstance(links, str):
            links = [links]
        if not isinstance(links, list):
            continue
        for raw in links[:40]:
            if not isinstance(raw, str) or not raw.startswith('https://') or any(ch in raw for ch in '%?#'):
                continue
            url = evidence_url(raw, source)
            if url is None:
                continue
            parts = urlsplit(url)
            host, path = parts.hostname, parts.path.rstrip('/')
            if (re.fullmatch(r'(?:(?:www|[a-z]{2})\.)?linkedin\.com', host)
                    and re.fullmatch(r'/company/[A-Za-z0-9_-]+', path)):
                platform, key = 'LinkedIn', path.casefold()
            elif (host in ('facebook.com', 'www.facebook.com')
                    and re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9.]{1,99}', path)
                    and not path.casefold().endswith('.php')
                    and path.casefold() not in ('/groups', '/share', '/watch', '/events', '/pages',
                        '/login', '/help', '/reel', '/reels', '/marketplace', '/people', '/gaming',
                        '/about', '/privacy', '/search', '/settings', '/notifications', '/feed')):
                platform, key = 'Facebook', path.casefold()
            elif (host in ('youtube.com', 'www.youtube.com')
                    and re.fullmatch(r'/(?:@[A-Za-z0-9_.-]+|channel/[A-Za-z0-9_-]+|c/[A-Za-z0-9_.-]+)', path)):
                platform, key = 'YouTube', path.casefold() if path.startswith('/@') else path
            else:
                continue
            if (platform, key) in seen:
                continue
            seen.add((platform, key))
            claims.append({'platform': platform, 'url': url, 'source_url': source,
                           'field': 'Organization.sameAs'})
            if len(claims) == 16:
                return claims
    return claims


def organization_founder_claims(matched, source):
    """Review leads from an already matched issuer; never join people by name."""
    by_name = {}
    for subject in matched:
        founders = subject.get('founder')
        if not isinstance(founders,list) or len(founders)>16: continue
        for item in founders:
            if not isinstance(item,dict): continue
            name = evidence_text(item.get('name'), 120)
            role = evidence_text(item.get('jobTitle'), 160)
            if not name or any(ch in name for ch in '<>@/'): continue
            entries = by_name.setdefault(name.casefold(), {})
            entries.setdefault(role.casefold(), (name, role))
    claims = []
    for entries in by_name.values():
        nonempty = [value for key,value in entries.items() if key]
        if len(nonempty) > 1: continue
        name, role = nonempty[0] if nonempty else entries['']
        claims.append({'name':name,'source_url':source,'field':'Organization.founder',
                       'review_required':True, **({'job_title':role} if role else {})})
    return claims[:16]


def reviewed_brand_profile_social_claims(company, page, subjects):
    """Recover declared links for one issuer-attested corporate profile."""
    source = page['final_url']
    if (company['name'] != 'Linktree' or company['website'] != 'https://linktr.ee/'
            or source != _REVIEWED_BRAND_PROFILE or page.get('status') != 'ok'
            or page.get('article_markup', {}).get('canonical_hint') != source):
        return []
    profiles = [s for s in subjects if s.get('@type') == 'ProfilePage' and s.get('@id') == source]
    if len(profiles) != 1:
        return []
    subject = profiles[0].get('mainEntity')
    if (not isinstance(subject, dict) or subject.get('@type') != 'Person'
            or subject.get('name') != company['name'] or subject.get('url') != source):
        return []
    links = subject.get('sameAs')
    if not isinstance(links, list) or len(links) > 40:
        return []
    return [
        {'platform': _REVIEWED_BRAND_SOCIALS[url], 'url': url, 'source_url': source,
         'field': 'ProfilePage.mainEntity.sameAs'}
        for url in dict.fromkeys(u for u in links if isinstance(u, str) and u in _REVIEWED_BRAND_SOCIALS)
    ]


def company_profile_observation(company, page):
    """A page-scoped evidence packet, never a verified company/person record."""
    metadata=page.get('metadata',{})
    source=page['final_url']
    subjects=page.get('structured_data',[])
    matched = [subject for subject in subjects
               if structured_types(subject)&{'Organization','Corporation'}
               and matches_organization(subject,company,source)]
    organizations=[{key:subject[key] for key in ('name','url','description','foundingDate','address','areaServed')
                    if key in subject} for subject in matched]
    socials = (organization_social_claims(matched, source)
               if page.get('status') == 'ok' and
               urlsplit(source).hostname == urlsplit(company['website']).hostname else [])
    known_urls = {row['url'] for row in socials}
    for row in reviewed_brand_profile_social_claims(company, page, subjects):
        if row['url'] not in known_urls and len(socials) < 16:
            socials.append(row)
    footer_socials = []
    site_name = evidence_text(metadata.get('og:site_name')).casefold()
    name = company['name'].casefold()
    if (page.get('status') == 'ok' and source == company['website'].rstrip('/') + '/'
            and page.get('url', source) in (source, source[:-1])
            and page.get('article_markup', {}).get('canonical_hint') == source
            and (site_name == name or (not site_name and matched))):
        known_profiles = {row['url'].rstrip('/') for row in socials}
        for row in page.get('labelled_company_footer_links', []):
            key = row['url'].rstrip('/')
            if key not in known_profiles:
                known_profiles.add(key)
                footer_socials.append({**row, 'source_url': source, 'field': 'footer.a[aria-label]',
                                       'review_required': True})
    founders = (organization_founder_claims(matched, source)
                if page.get('status') == 'ok'
                and urlsplit(source).hostname == urlsplit(company['website']).hostname
                and page.get('article_markup', {}).get('canonical_hint') == source else [])
    headcount = company_headcount_mentions(company['name'], page)
    locations = company_location_mentions(company['name'], page)
    return {'company':company['name'],'kind':'company-profile','source_url':source,
            'checked_at':page['checked_at'],'review_required':True,
            'title':page.get('title',''),
            'description':metadata.get('description') or metadata.get('og:description',''),
            'structured_subjects':subjects,'organization_claims':organizations,
            **({'organization_social_claims': socials} if socials else {}),
            **({'labelled_footer_social_leads': footer_socials} if footer_socials else {}),
            **({'organization_founder_claims': founders} if founders else {}),
            **({'headcount_mentions': headcount} if headcount else {}),
            **({'location_mentions': locations} if locations else {}),
            'logo_candidates':page.get('logo_candidates',[])[:40],
            'identity_note':'Page subjects may include other organisations or people. Image alt text and sameAs links are source claims, not verified identities or employment.'}


def structured_article_binding(article, source, documents):
    """Return True for an explicit document match, False for absent identity, None for disagreement."""
    refs=[(article[key],key=='@id') for key in ('url','@id') if key in article]
    if 'mainEntityOfPage' in article:
        page=article['mainEntityOfPage']
        if isinstance(page,dict):
            page_refs=[(page[key],key=='@id') for key in ('url','@id') if key in page]
            if not page_refs: return None
            refs.extend(page_refs)
        else:
            refs.append((page,True))

    bound=False
    for value,node_ref in refs:
        if node_ref and isinstance(value,str) and '#' in value:
            document,fragment=value.split('#',1)
            # An identifier for a node within a document never proves page identity by itself.
            if not fragment or (document and evidence_url(document,source) not in documents):
                return None
            continue
        if evidence_url(value,source) not in documents: return None
        bound=True
    return bound


def newsroom_observation(company, page):
    source=page['final_url']
    source_key=evidence_url(source,source)
    if source_key is None: return None
    metadata=page.get('metadata',{})
    company_site=evidence_text(metadata.get('og:site_name')).casefold()==company['name'].casefold()
    markup=page.get('article_markup',{})
    canonical=markup.get('canonical_hint')
    structured=[subject for subject in page['structured_data']
                if structured_types(subject)&ARTICLE_TYPES]
    equivalent={source_key,canonical} if canonical else {source_key}
    bound_articles,unbound_articles=[],[]
    for subject in structured:
        if not (subject.get('publisher') is None and company_site
                or matches_organization(subject.get('publisher'),company,source)):
            continue
        binding=structured_article_binding(subject,source,equivalent)
        if binding is True: bound_articles.append(subject)
        elif binding is False: unbound_articles.append(subject)
    if not (bound_articles or unbound_articles) and (structured or metadata.get('og:type')!='article' or not company_site):
        return None
    title=next((title for article in bound_articles if (title:=evidence_text(article.get('headline')))),'')
    title=title or evidence_text(metadata.get('og:title')) or evidence_text(page.get('title'))
    if not title:
        title=next((title for article in unbound_articles if (title:=evidence_text(article.get('headline')))),'')
    if not title: return None
    dates=[]
    for article in bound_articles:
        hint={'field':'structured.datePublished','value':evidence_text(article.get('datePublished'),100)}
        if hint['value'] and hint not in dates: dates.append(hint)
    dates.extend(markup.get('date_evidence',[]))
    return {'source_url':source,'requested_url':page.get('url',source),'source_key':source_key,
            'checked_at':page['checked_at'],'title':title,
            'canonical_hint':canonical,'date_evidence':dates[:MAX_DATE_ASSERTIONS],
            **({'date_evidence_truncated':True} if markup.get('truncated') or len(dates)>MAX_DATE_ASSERTIONS else {})}


def reported_article_day(value):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T.+)?',value): return None
    try:
        if len(value)>10: dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        return dt.date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        return None


def news_publication_hint(article, *, issuer_webpage=False, additional_days=()):
    """Surface bound publication evidence, including disagreement, for review."""
    markup = article.get('article_markup') or {}
    source = article.get('final_url')
    source_key = evidence_url(source, source) if source else None
    documents = {source_key, markup.get('canonical_hint')} - {None}
    hints = [hint['value'] for hint in markup.get('date_evidence', [])]
    for subject in article.get('structured_data', []):
        types = structured_types(subject)
        aidoc_webpage = (issuer_webpage and types == {'WebPage'}
                         and subject.get('url') == source)
        if (source_key and (types & ARTICLE_TYPES or aidoc_webpage)
                and structured_article_binding(subject, source, documents) is True):
            hints.append(evidence_text(subject.get('datePublished'), 100))
    dates = set(additional_days) | {day for hint in hints if (day := reported_article_day(hint))}
    if len(dates) > 1:
        return '', 'conflict'
    if markup.get('truncated'):
        return '', 'incomplete'
    return (next(iter(dates)), 'reported') if dates else ('', 'missing')


def stage_newsroom_articles(company, observations):
    by_url={item['source_key']:item for item in observations}
    groups={}
    for item in observations:
        key=item['canonical_hint']
        target=by_url.get(key)
        # Merge only when the other article was itself fetched in this batch and
        # either self-identifies as canonical or makes no competing assertion.
        if not target or target['canonical_hint'] not in (None,key): key=item['source_key']
        groups.setdefault(key,[]).append(item)
    for key,sources in groups.items():
        dates={day for item in sources for hint in item['date_evidence']
               if (day:=reported_article_day(hint['value']))}
        incomplete=any(item.get('date_evidence_truncated') for item in sources)
        if len(dates)>1: date_state='conflict'
        elif incomplete: date_state='incomplete'
        else: date_state='reported' if dates else 'missing'
        primary=by_url[key]
        yield {'company':company,'kind':'newsroom-article','candidate_url':key,
               'source_url':primary['source_url'],'checked_at':primary['checked_at'],'title':primary['title'],
               'observations':sources,'review_required':True,
               'date_state':date_state,
               **({'published_on':next(iter(dates))} if date_state=='reported' else {})}


def extract_press_portrait(events, source):
    # Only the observed section shape: section heading, one inline image,
    # named heading, and precise role. Never extract a download-link target.
    if events is None or len(events) > PRESS_PORTRAIT_EVENT_LIMIT:
        return None
    starts = [i for i, event in enumerate(events) if event[:2] == ('h3', 'CEO Bio and Headshot')]
    if len(starts) != 1:
        return None
    remaining = events[starts[0]+1:]
    if len(remaining) < 3:
        return None
    image, subject, role = remaining[:3]
    if (image[0] != 'img' or subject[:2] != ('h3', 'Chris Shaw')
            or role[:2] != ('h4', 'CEO and co-founder of Advanced Navigation')
            or (' '.join(image[2].split()).casefold() not in ('', 'chris shaw', 'photo of chris shaw'))):
        return None
    for event in remaining[3:]:
        if event[0] in ('h1', 'h2', 'h3'):
            break
        if event[0] == 'img':
            return None
    url = evidence_url(image[1], source)
    if not url or urlsplit(url).netloc != urlsplit(source).netloc:
        return None
    return {'name': subject[1], 'role': role[1], 'candidate_url': url}


def reviewed_press_portrait(company, page):
    source = page.get('final_url')
    observation = page.get('press_portrait_observation')
    if (page.get('status') != 'ok' or source != ADVANCED_NAV_PRESS or page.get('url') != source
            or page.get('article_markup', {}).get('canonical_hint') != source
            or company.get('name') != 'Advanced Navigation'
            or urlsplit(company.get('website', '')).netloc != urlsplit(source).netloc
            or not observation):
        return None
    roster = [row for row in company.get('founders', [])
              if row.get('name') == observation['name'] and row.get('source') == source]
    if len(roster) != 1:
        return None
    # Separate from the professional-bio staging contract and the preview
    # review queue. This is a link observation, not permission to fetch bytes.
    return {**observation, 'company': company['name'], 'kind': 'press-kit-portrait-lead',
            'source_url': source, 'checked_at': page['checked_at'], 'status': 'not_fetched',
            'binding_evidence': 'reviewed-press-heading-and-founder-role',
            'review_required': True, 'reason': 'Review image identity and reuse before capture'}


def professional_bio_observations(company, page, asset_hosts):
    """Require both the reviewed founder roster and a company-linked Person page."""
    source=page['final_url']
    source_key=evidence_url(source,source)
    if source_key is None: return
    names={row['name'].casefold():row['name'] for row in company.get('founders',[])}
    for person in page['structured_data']:
        name=names.get(evidence_text(person.get('name')).casefold())
        if (not name or 'Person' not in structured_types(person)
            or evidence_url(person.get('url'),source)!=source_key
            or not matches_organization(person.get('worksFor'),company,source)):
            continue
        role=evidence_text(person.get('jobTitle'),200)
        bio=evidence_text(person.get('description'),1000)
        if not (role or bio): continue
        same_as=person.get('sameAs',[])
        if isinstance(same_as,str): same_as=[same_as]
        social_urls=[]
        if isinstance(same_as,list):
            for value in same_as[:20]:
                url=evidence_url(value,source)
                if url and linkedin_profile_slug(url) and url not in social_urls:
                    social_urls.append(url)
        image=person.get('image')
        if isinstance(image,dict): image=image.get('contentUrl') or image.get('url')
        portrait=evidence_url(image,source)
        row={'company':company['name'],'kind':'professional-bio','name':name,
             'candidate_url':source_key,'source_url':source,'checked_at':page['checked_at'],
             'role':role,'bio':bio,'affiliation':person['worksFor'],'social_candidates':social_urls,
             'review_required':True}
        if portrait:
            host=urlsplit(portrait).hostname
            row['headshot_candidate']={'candidate_url':portrait,'source_url':source,
                                       'status':'not_fetched','review_required':True,
                                       'reason':('Rights and image review required'
                                                 if host in asset_hosts or host==urlsplit(source).hostname
                                                 else 'External asset host requires separate review')}
        yield row


def linkedin_profile_slug(url):
    # Use after the caller's URL checks. Locale hosts represent the same
    # professional route; arbitrary subdomains and company pages do not.
    parts = urlsplit(url)
    if (re.fullmatch(r'(?:(?:www|[a-z]{2})\.)?linkedin\.com', parts.hostname)
            and re.fullmatch(r'/in/[A-Za-z0-9-]+/?', parts.path)):
        return parts.path.rstrip('/').casefold()
    return None


def founder_card_profile(raw):
    # Absolute public professional profile URL, never a redirect, company page
    # or tracking variant. Keep the observed URL; compare normalised slug only.
    if not isinstance(raw, str) or not raw.startswith('https://') or any(ch in raw for ch in '%?#'):
        return None
    url = evidence_url(raw, raw)
    slug = linkedin_profile_slug(url) if url else None
    return (url, slug) if slug else None


def terria_author_profile(raw):
    # A known publisher uses an HTTP URL in the visible byline. Preserve it in
    # receipts; only offer the exact HTTPS counterpart for human review.
    if not isinstance(raw, str) or not re.fullmatch(
            r'http://www[.]linkedin[.]com/in/[A-Za-z0-9-]+/?', raw):
        return None
    return founder_card_profile('https://' + raw.removeprefix('http://'))


def observed_founder_social_cards(company, page):
    """Use exact reviewed names and issuer-labelled links as review-only leads."""
    source = page['final_url']
    site = evidence_url(company.get('website'), source)
    if (not site or urlsplit(source).hostname != urlsplit(site).hostname
            or evidence_url(source, source) != source
            or page.get('article_markup', {}).get('canonical_hint') != source):
        return
    cards = page.get('founder_card_links', ())
    if len(cards) > FOUNDER_CARD_LIMIT:
        return
    by_name, owners = {}, {}
    for card in cards:
        binding = card.get('binding')
        raw = card['url']
        evidence = {}
        if binding == 'terria-author-byline':
            if (company['name'] != 'Terria' or site != 'https://terria.com/'
                    or source != TERRIA_AUTHOR_ARTICLE or card['text'] != 'Ana Belgun Co-Founder'):
                continue
            profile = terria_author_profile(raw)
        elif binding == 'ambrook-press-card':
            role = card.get('observed_role')
            if (company['name'] != 'Ambrook' or site != 'https://ambrook.com/'
                    or source != AMBROOK_PRESS or not isinstance(role, str) or role not in AMBROOK_PRESS_ROLE):
                continue
            profile = ambrook_press_profile(raw)
            evidence['observed_role'] = role
        else:
            profile = founder_card_profile(raw)
        if binding in ('terria-author-byline', 'ambrook-press-card'):
            evidence.update(observed_url=raw, binding=binding)
        label = FOUNDER_CARD_LABEL.fullmatch(card['text'])
        if not profile or not label:
            continue
        url, slug = profile
        name = label['name'].casefold()
        by_name.setdefault(name, {}).setdefault(slug, (url, card['text'], evidence))
        owners.setdefault(slug, set()).add(name)
    for founder in company.get('founders', []):
        name = founder['name']
        matches = by_name.get(name.casefold(), {})
        if len(matches) != 1:
            continue
        slug, (url, label, evidence) = next(iter(matches.items()))
        if len(owners[slug]) == 1:
            yield {'company': company['name'], 'kind': 'founder-social-card',
                   'name': name, 'candidate_url': url, 'source_url': source,
                   'checked_at': page['checked_at'], 'platform': 'LinkedIn', 'link_text': label,
                   'status': 'not_fetched', 'review_required': True,
                   **evidence}


def observed_founder_profile_leads(company, pages):
    """Expose an observed reviewed profile link without following it."""
    home = company.get('website') or ''
    host = urlsplit(home).hostname
    reviewed = {}
    for row in company.get('founders', []):
        target = evidence_url(row.get('profile_url'), home)
        if target and urlsplit(target).hostname == host and row.get('name'):
            reviewed.setdefault(target, set()).add(row['name'])
    if not reviewed:
        return
    pages = [page for page in pages if page.get('status') == 'ok']
    fetched = {evidence_url(page.get('final_url'), home) for page in pages}
    emitted = set()
    for page in pages:
        source = evidence_url(page.get('final_url'), home)
        if not source or urlsplit(source).hostname != host:
            continue
        for link in page.get('profile_links', [])[:PROFILE_LINK_LIMIT]:
            target = evidence_url(link.get('url'), source)
            names = reviewed.get(target, set())
            if target in fetched or target in emitted or len(names) != 1:
                continue
            emitted.add(target)
            yield {'company': company['name'], 'kind': 'founder-bio-link',
                   'name': next(iter(names)), 'candidate_url': target,
                   'source_url': source, 'checked_at': page['checked_at'],
                   'link_text': evidence_text(link.get('text'), 200),
                   'review_required': True}


def observed_press_links(company, page):
    source = page.get('final_url')
    if (company['name'] != 'Merchmix' or company.get('website') != 'https://merchmix.co/'
            or source != MERCHMIX_PRESS
            or page.get('article_markup', {}).get('canonical_hint') != source):
        return
    for target, label in page.get('press_link_bindings', {}).items():
        yield {'company': company['name'], 'kind': 'newsroom-link',
               'candidate_url': target, 'link_text': label, 'source_url': source,
               'requested_url': page.get('url', source), 'checked_at': page['checked_at'],
               'status': 'not_fetched', 'review_required': True}


def crawl_company_profiles(startups, args, transport, progress=None):
    # A separate mode keeps startup names out of the partner identity importer.
    # The approved CSV is mandatory; only already researched companies qualify.
    known={row['name']:row for row in startups}
    approved=load_approved_csv(args.approved,set(known),require_qid=False)
    asset_hosts={seed['name']:seed['asset_hosts'] for seed in approved}
    for seed in approved:
        if urlsplit(seed['url']).hostname != urlsplit(known[seed['name']].get('website','')).hostname:
            raise CrawlError('Company seed must match its reviewed official website host')
    result=crawl_profiles({'partnerLeads':list(known)},args,transport,company=True,progress=progress,
                          reviewed_companies=known)
    result['mode']='company-profiles'
    for candidate in result['candidates']:
        candidate['company']=candidate.pop('partner')
    for row in result['results']:
        company=known[row['name']]
        articles=[]
        press_targets=set()
        for page in row['pages']:
            if page.get('status')=='ok':
                result['candidates'].append(company_profile_observation(company,page))
                article=newsroom_observation(company,page)
                if article:
                    articles.append(article)
                else:
                    for link in observed_press_links(company,page):
                        target=link['candidate_url']
                        if target not in press_targets:
                            press_targets.add(target)
                            result['candidates'].append(link)
                    result['candidates'].extend(professional_bio_observations(company,page,asset_hosts[row['name']]))
                if portrait := reviewed_press_portrait(company, page):
                    result['candidates'].append(portrait)
                result['candidates'].extend(observed_founder_social_cards(company, page))
        result['candidates'].extend(stage_newsroom_articles(row['name'],articles))
        result['candidates'].extend(observed_founder_profile_leads(company, row['pages']))
    result['coverage']=page_fetch_coverage(result['results'],result['candidates'])
    result['coverage']['organization_social_observations'] = sum(
        len(row.get('organization_social_claims', [])) for row in result['candidates']
        if row.get('kind') == 'company-profile')
    result['coverage']['labelled_footer_social_observations'] = sum(
        len(row.get('labelled_footer_social_leads', [])) for row in result['candidates']
        if row.get('kind') == 'company-profile')
    result['coverage']['founder_social_card_observations'] = sum(
        row.get('kind') == 'founder-social-card' for row in result['candidates'])
    result['coverage']['press_kit_portrait_leads'] = sum(
        row.get('kind') == 'press-kit-portrait-lead' for row in result['candidates'])
    bindings_by_kind = dict.fromkeys(('people', 'professional-bio'), 0)
    for row in result['candidates']:
        if row.get('headshot_candidate'):
            kind = row['kind']
            bindings_by_kind[kind] = bindings_by_kind.get(kind, 0) + 1
    result['coverage']['profile_headshot_bindings'] = sum(bindings_by_kind.values())
    result['coverage']['profile_headshot_bindings_by_kind'] = bindings_by_kind
    result['warning']='Research-only page observations, not verified company profiles or headshots. Review each subject, role, social link and asset provenance before publication. No image or social destination is fetched by default.'
    if getattr(args, 'stage_company_logos', False):
        logo_sources = [{**row, 'pages': row['pages'][:1], 'asset_hosts': asset_hosts[row['name']]}
                        for row in result['results']]
        staged = stage_logo_candidates(logo_sources, args, transport, subject='company')
        result['company_logo_candidates'] = staged
        result['coverage']['company_logos'] = logo_capture_coverage(logo_sources, staged)['logo_candidates']
    return result

NEWS_FUNDING = re.compile(r'\b(fund(?:ing|ed|raise)?|rais(?:e|es|ed|ing)|invest(?:ment|or|s|ed)?|series|seed|acqui(?:res|red|sition)|launch(?:es|ed)?)\b',re.I)
NEWS_PRIORITY = re.compile(r'\b(fund(?:ing|ed|raise)?|rais(?:e|es|ed|ing)|series|seed)\b',re.I)

NEWS_SERIES = re.compile(r'\bseries\s+[a-z](?:\d+)?\b', re.I)

NEWS_RD_AWARD = re.compile(r'\b(?:r\s*&\s*d|research and development)\s+award\b', re.I)
NEWS_CASH_AMOUNT = re.compile(r'[$€£]\s*\d(?:[\d,.]*\d)?\s*(?:[kmb]\b|mn\b|bn\b|million\b|billion\b|thousand\b)', re.I)


def _issuer_rd_award_link(label, name):
    """Recognize a narrow review lead, never an award fact or payable amount."""
    label = unescape(label).strip()
    return bool(re.match(re.escape(name) + r'\s+(?:finali[sz]es|secures|receives)\b', label, re.I)
                and NEWS_RD_AWARD.search(label) and NEWS_CASH_AMOUNT.search(label))


def _tracked_startup_index(startups):
    """Map casefolded tracked-startup name -> (canonical name, website host).

    News attribution may only ever name a startup Atlas already tracks;
    the registry is data/startup-research.json, the same list the
    company-profiles mode crawls.
    """
    index={}
    for row in startups or []:
        name=(row.get('name') or '').strip()
        if not name: continue
        host=urlsplit(row.get('website') or '').hostname or ''
        if host.startswith('www.'): host=host[4:]
        index.setdefault(name.casefold(),(name,host))
    return index

def _load_tracked_startups():
    try:
        return json.loads((ROOT/'data/startup-research.json').read_text(encoding='utf-8'))['startups']
    except (OSError,ValueError,KeyError):
        return []

def _is_numeric_only_name(name):
    """True for a tracked name made only of digits, e.g. "100" (#1254)."""
    return bool(name) and str(name).strip().isdigit()


# Closed-class English words that are also tracked startup names
# ("Around", "Again", "Away", "Beside", "Anything" today, #1441).
# In prose these words are grammar, not a company: Procore's own
# press release ("...valued at around $3 billion") was attributed
# to the startup Around because "around" was the only tracked name
# in its evidence excerpts. They may still attribute, but only on
# an exact-case match — the capitalised brand form — never on the
# lowercase function word.
COMMON_WORD_NAMES=frozenset({
    'about','above','across','after','again','against','all','along',
    'also','although','among','an','and','another','any','anyone',
    'anything','around','as','at','away','back','because','before',
    'below','beneath','beside','between','beyond','both','but','by',
    'down','during','each','either','enough','even','every','except',
    'few','for','from','further','here','however','if','in','inside',
    'into','just','like','more','most','much','near','neither','never',
    'nevertheless','no','none','nor','not','now','of','off','often',
    'on','once','only','onto','or','other','others','our','out','over',
    'own','per','rather','same','since','so','some','still','such',
    'than','that','the','their','them','then','there','therefore',
    'these','they','this','those','though','through','thus','to',
    'together','too','toward','towards','under','until','up','upon',
    'us','very','via','we','what','when','where','whether','which',
    'while','who','whom','whose','why','will','with','within',
    'without','would','yet','you','your','yours',
})

def _is_common_word_name(name):
    """True for a tracked name that is a closed-class English word."""
    return bool(name) and str(name).strip().casefold() in COMMON_WORD_NAMES


def _startup_name_patterns(index):
    """(canonical name, literal pattern) pairs for attribution matching.

    Matching is literal and case-insensitive with non-word boundaries,
    so a name counts only when it appears as itself, never as a
    substring of a longer word. Purely numeric names are excluded
    (#1254): a tracked startup literally named "100" would otherwise
    match every "$100M" / "100 companies" mention in trade press and
    steal the article's attribution. Such names stay in the index, so
    the source-newsroom basis in ``attribute_news_candidate`` (the
    company's own site) can still attribute its own articles.
    """
    return [(name,re.compile(r'(?<!\w)'+re.escape(name)+r'(?!\w)',
                             0 if _is_common_word_name(name) else re.I))
            for name,_ in index.values()
            if not _is_numeric_only_name(name)]

def _startups_named_in(text,patterns):
    """Distinct tracked startups named in text, in registry order."""
    return [name for name,pattern in patterns if pattern.search(text or '')]

def attribute_news_candidate(entry,index,patterns,title,evidence):
    """Decide which tracked startup a news article is about (F6).

    Returns (startup name or None, basis). The publication is never the
    subject. A source whose name is a tracked startup AND whose host is
    that startup's own site is the company's newsroom, so its articles
    are attributed to the company (basis 'source-newsroom'). Every
    other source is trade press: the article must name exactly one
    tracked startup in its title, or — failing that — exactly one
    across its evidence excerpts (basis 'article-title' /
    'article-evidence'). Zero or several matches stay unattributed:
    a wrong attribution is worse than none, and the candidate still
    queues with the publication recorded as its source. Purely
    numeric names never match via title/evidence text (#1254, see
    ``_startup_name_patterns``); they attribute only as a newsroom.
    Common-word names ("Around", #1441) match only in their exact
    capitalised brand form, and a source announcing itself in the
    title ("Procore Closes $75 Million...") is about that source —
    when Atlas does not track it, the article stays unattributed
    rather than being stamped onto a word in its body text.
    """
    source_host=urlsplit(entry['url']).hostname or ''
    if source_host.startswith('www.'): source_host=source_host[4:]
    own=index.get((entry.get('name') or '').casefold())
    if own and own[1] and own[1]==source_host:
        return own[0],'source-newsroom'
    source_name=(entry.get('name') or '').strip()
    if source_name and not own and re.match(
            r'(?<!\w)'+re.escape(source_name)+r'(?!\w)',title or '',re.I):
        return None,'unattributed'
    in_title=_startups_named_in(title,patterns)
    if len(in_title)==1: return in_title[0],'article-title'
    if len(in_title)>1: return None,'unattributed'
    evidence_text=' '.join(
        excerpt.get('text','')
        for excerpts in (evidence or {}).values()
        for excerpt in excerpts)
    in_evidence=_startups_named_in(evidence_text,patterns)
    if len(in_evidence)==1: return in_evidence[0],'article-evidence'
    return None,'unattributed'

def news_run_report(results,candidates,previous=None):
    """Compare a news run with the previous snapshot (issue #82).

    Classifies every source the run touched — and every source the
    previous run touched that this run did not — so a run reports the
    four states the acceptance criteria name: ``missing`` (in the
    previous run, not attempted this run, e.g. filtered out by
    --only/--limit), ``unreachable`` (attempted, no page fetched),
    ``unchanged`` (fetched and its candidate URL set is identical to
    the previous run) and ``newly_discovered`` (fetched and produced
    at least one candidate URL the previous run did not). Candidate
    URLs are compared per source by source_id. With no previous
    snapshot every source with candidates counts as newly discovered
    and ``previous_generated_at`` is None, so a first run never claims
    a comparison it did not make.
    """
    def urls_by_source(rows):
        grouped={}
        for row in rows or []:
            url=row.get('url')
            if url: grouped.setdefault(row.get('source_id'),set()).add(url)
        return grouped
    current_urls=urls_by_source(candidates)
    previous_urls=urls_by_source((previous or {}).get('candidates'))
    id_by_name={}
    for row in list(candidates or [])+list((previous or {}).get('candidates') or []):
        if row.get('source_name') and row.get('source_id'):
            id_by_name.setdefault(row['source_name'],row['source_id'])
    previous_names={row.get('name') for row in (previous or {}).get('results',[])}
    report={'previous_generated_at':(previous or {}).get('generated_at'),
            'missing':[],'unreachable':[],'unchanged':[],'newly_discovered':[],
            'new_candidate_urls':0}
    attempted=set()
    for row in results:
        name=row.get('name'); attempted.add(name)
        pages=row.get('pages',[])
        ok=any(page.get('status')=='ok' for page in pages)
        source_id=id_by_name.get(name)
        fresh=current_urls.get(source_id,set())-previous_urls.get(source_id,set())
        report['new_candidate_urls']+=len(fresh)
        if pages and not ok: report['unreachable'].append(name)
        elif fresh: report['newly_discovered'].append(name)
        elif ok and current_urls.get(source_id,set())==previous_urls.get(source_id,set()):
            report['unchanged'].append(name)
    report['missing']=sorted(n for n in previous_names-attempted if n)
    return report

def _canonical_recorded_url(url):
    """Canonical form for matching a candidate URL against recorded URLs.

    Recorded article/round URLs and freshly fetched final URLs spell the
    same page differently (www prefix, trailing slash, fragment, scheme
    or host case), so matching is done on a normalised form: lowercase
    scheme/host, no www prefix, no fragment, no trailing slash.
    """
    parts=urlsplit(url or '')
    host=(parts.hostname or '').lower()
    if host.startswith('www.'): host=host[4:]
    path=parts.path or '/'
    if len(path)>1: path=path.rstrip('/')
    return urlunsplit(((parts.scheme or 'https').lower(),host,path,parts.query,''))

def _recorded_news_urls(startups):
    """Map canonical URL -> {'startup': name, 'recorded_as': kind} for
    every URL already recorded in startup-research.json: each startup's
    `articles` entries and each funding round's `source`. A news
    candidate whose URL is in this map is already in the Atlas, so
    reviewing it again would duplicate an existing article or round
    (issue #82 acceptance: no duplicating an existing round)."""
    recorded={}
    for row in startups or []:
        name=(row.get('name') or '').strip()
        if not name: continue
        for article in row.get('articles') or []:
            url=(article or {}).get('url')
            if url: recorded.setdefault(_canonical_recorded_url(url),
                                        {'startup':name,'recorded_as':'article'})
        for round_ in row.get('funding_rounds') or []:
            url=(round_ or {}).get('source')
            if url: recorded.setdefault(_canonical_recorded_url(url),
                                        {'startup':name,'recorded_as':'funding-round-source'})
    return recorded

BARAJA_NEWS_ARCHIVE = 'https://www.baraja.com/en/blog'
BARAJA_ARCHIVE_POST = re.compile(r'/en/blog/[a-z0-9][a-z0-9-]{0,179}')
BARAJA_ARCHIVE_HTML_LIMIT = 256 * 1024
BARAJA_ARCHIVE_POST_LIMIT = 128
BARAJA_ARCHIVE_LEAD_LIMIT = 12


class _BarajaArchivePayload(HTMLParser):
    """Collect one inert Next.js data block, never execute runtime scripts."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.inert_depth = 0
        self.blocks = []
        self.collecting = False

    def handle_starttag(self, tag, attrs):
        if tag in ('template', 'noscript'):
            self.inert_depth += 1
        if tag != 'script' or self.inert_depth:
            return
        attrs = dict(attrs)
        if attrs.get('id') != '__NEXT_DATA__':
            return
        # An extra block or a script with the wrong type invalidates the signal.
        self.blocks.append([])
        self.collecting = attrs.get('type') == 'application/json' and 'src' not in attrs

    def handle_endtag(self, tag):
        if tag in ('template', 'noscript') and self.inert_depth:
            self.inert_depth -= 1
        elif tag == 'script':
            self.collecting = False

    def handle_data(self, text):
        if self.collecting:
            self.blocks[-1].append(text)


def _baraja_archive_links(body, page):
    """Return unvisited, exact-site article links as review leads only."""
    if len(body) > BARAJA_ARCHIVE_HTML_LIMIT:
        return []
    parser = _BarajaArchivePayload()
    parser.feed(body.decode('utf-8', 'replace'))
    parser.close()
    if len(parser.blocks) != 1 or not parser.blocks[0]:
        return []
    try:
        data = json.loads(''.join(parser.blocks[0]))
        if (data['page'] != '/[lang]/[...path]'
                or data['query'] != {'lang': 'en', 'path': ['blog']}):
            return []
        content = data['props']['pageProps']['content']
    except (ValueError, TypeError, KeyError, RecursionError):
        return []
    if not isinstance(content, list):
        return []
    sections = [part for part in content
                if isinstance(part, dict) and part.get('_type') == 'recentBlogPosts']
    if len(sections) != 1:
        return []
    posts = sections[0].get('posts')
    if not isinstance(posts, list) or len(posts) > BARAJA_ARCHIVE_POST_LIMIT:
        return []
    seen = {_canonical_recorded_url(link['url']) for link in page.get('profile_links', [])}
    links = []
    for row in posts:
        if not isinstance(row, dict):
            continue
        path, title = row.get('path'), row.get('title')
        if not isinstance(path, str) or not BARAJA_ARCHIVE_POST.fullmatch(path):
            continue
        if not isinstance(title, str) or not 0 < len(title) <= 300:
            continue
        title = ' '.join(title.split())
        if (not re.match(r'^(?:press release:\s*)?(?:lidar innovator\s+)?Baraja\b', title, re.I)
                or not NEWS_PRIORITY.search(title)
                or not (NEWS_SERIES.search(title) or re.search(r'\$\s*\d', title))):
            continue
        url = urljoin(BARAJA_NEWS_ARCHIVE, path)
        key = _canonical_recorded_url(url)
        if key in seen:
            continue
        seen.add(key)
        links.append({'url': url, 'title': title})
        if len(links) >= BARAJA_ARCHIVE_LEAD_LIMIT:
            break
    return links



ABRIDGE_NEWS_LISTING = 'https://www.abridge.com/blog?type=press'
ABRIDGE_NEWS_SITEMAP = 'https://www.abridge.com/sitemap.xml'
ABRIDGE_SITEMAP_LIMIT = 128 * 1024
ABRIDGE_SITEMAP_URL_LIMIT = 1500
ABRIDGE_SITEMAP_LEAD_LIMIT = 12
_SITEMAP_NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
_ABRIDGE_ARTICLE_URL = re.compile(
    r'https://www\.abridge\.com/(?:blog|press-release)/([a-z0-9][a-z0-9-]{0,179})')
_ABRIDGE_SERIES_SLUG = re.compile(r'series-[a-h](?:-\d{1,4})?')
_ABRIDGE_RAISE_PREFIX = re.compile(r'abridge-(?:raises|secures)-\d{1,4}(?:-\d{1,3})?m-')
_ABRIDGE_SERIES_B_SLUG = ('abridge-raises-30m-to-accelerate-adoption-of-'
                         'its-proven-generative-ai-solution-across-u-s-healthcare-systems')


def _abridge_funding_slug(slug):
    if slug == _ABRIDGE_SERIES_B_SLUG or _ABRIDGE_SERIES_SLUG.fullmatch(slug):
        return True
    return (_ABRIDGE_RAISE_PREFIX.match(slug) is not None
            and NEWS_PRIORITY.search(slug.replace('-', ' ')) is not None
            and bool({'funding','investment','round'} & set(slug.split('-'))))


def _abridge_sitemap_links(body):
    """Read bounded URL leads, not dates, article content or funding facts."""
    if len(body) > ABRIDGE_SITEMAP_LIMIT:
        raise CrawlError('Abridge sitemap exceeds archive size limit')
    xml = body.decode('utf-8-sig')
    if '<!' in xml or '\x00' in xml:
        raise CrawlError('Abridge sitemap contains unsupported XML markup')
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise CrawlError('Abridge sitemap is not valid XML') from exc
    if root.tag != _SITEMAP_NS+'urlset' or len(root) > ABRIDGE_SITEMAP_URL_LIMIT:
        raise CrawlError('Abridge sitemap is not a bounded URL set')
    seen = set()
    leads = []
    for row in root:
        if row.tag != _SITEMAP_NS+'url':
            continue
        locations = row.findall(_SITEMAP_NS+'loc')
        if len(locations) != 1 or len(locations[0]):
            continue
        url = (locations[0].text or '').strip()
        match = _ABRIDGE_ARTICLE_URL.fullmatch(url)
        if not match or url in seen or not _abridge_funding_slug(match[1]):
            continue
        seen.add(url)
        leads.append({'url':url, 'slug':match[1]})
        if len(leads) >= ABRIDGE_SITEMAP_LEAD_LIMIT:
            break
    return leads


def _abridge_sitemap_observation(transport, host):
    """Spend one otherwise-unused follow slot; never follow sitemap URLs."""
    def reject_redirect(url):
        raise CrawlError('Abridge sitemap redirects are not allowed')

    try:
        status, headers, body, final = transport.request(
            ABRIDGE_NEWS_SITEMAP, host, accept='application/xml,text/xml',
            redirect_guard=reject_redirect)
        if final != ABRIDGE_NEWS_SITEMAP or status != 200:
            raise CrawlError('Abridge sitemap did not return directly with status 200')
        ctype = headers.get('Content-Type','').split(';',1)[0].strip().lower()
        if ctype not in {'application/xml','text/xml'}:
            raise CrawlError('Abridge sitemap response is not XML')
        leads = _abridge_sitemap_links(body)
        return {'url':final,'status':'ok','checked_at':utc_now(),'lead_count':len(leads)}, leads
    except (CrawlError, ValueError) as exc:
        return {'url':ABRIDGE_NEWS_SITEMAP, 'status':'skipped','checked_at':utc_now(),
                'reason':str(exc)}, []


AIDOC_NEWS_LISTING = 'https://www.aidoc.com/about/news/'


AIVEN_NEWS_LISTING = 'https://aiven.io/press'
_AIVEN_DISPLAY_DATE = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ([0-9]{1,2}), ([0-9]{4})'
_DISPLAY_MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()


def _aiven_display_day(match):
    try:
        month, day, year = match.groups()
        return dt.date(int(year), _DISPLAY_MONTHS.index(month) + 1, int(day)).isoformat()
    except ValueError:
        return None


def _aiven_news_days(entry, startup_index, listing, article):
    """Corroborate the issuer's visible page date, not the date of the round."""
    url = article.get('final_url') or ''
    markup = article.get('article_markup') or {}
    if not (
        entry['id'] == 'aiven-news' and entry['name'] == 'Aiven'
        and startup_index.get('aiven') == ('Aiven', 'aiven.io')
        and entry['url'] == listing.get('url') == listing.get('final_url') == AIVEN_NEWS_LISTING
        and listing.get('status') == article.get('status') == 'ok'
        and listing.get('http_status') == article.get('http_status') == 200
        and article.get('url') == markup.get('canonical_hint') == url
        and not markup.get('truncated')
        and re.fullmatch(re.escape(AIVEN_NEWS_LISTING) + r'/[a-z0-9]+(?:-[a-z0-9]+)*', url)
    ):
        return set()
    headings = [h['text'] for h in article.get('headings', []) if h.get('level') == 'h1']
    if len(headings) != 1 or not headings[0]:
        return set()
    heading = headings[0]
    page_days = set()
    for observation in article.get('evidence', {}).get('funding_stage', []):
        if observation.get('source') != url:
            continue
        match = re.fullmatch(_AIVEN_DISPLAY_DATE + ' — ' + re.escape(heading), observation['text'])
        if match:
            page_days.add(_aiven_display_day(match))
    listing_days = set()
    for link in listing.get('links', []):
        label = link.get('text', '')
        if link.get('url') != url or not (label == heading or label.startswith(heading + ' ')):
            continue
        match = re.fullmatch(_AIVEN_DISPLAY_DATE + ' ' + re.escape(label), link.get('context', ''))
        if match:
            listing_days.add(_aiven_display_day(match))
    if not page_days or not listing_days or None in page_days | listing_days:
        return set()
    # Retain disagreements when both sides have evidence, including with
    # standard structured/markup dates. Never silently choose a winner.
    return page_days | listing_days


AUGUST_NEWS_LISTING = 'https://augustrobotics.com/news'
_AUGUST_DAY = r'([0-9]{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) ([0-9]{4})'
_AUGUST_STAGE = r'Series [A-Z][0-9]?'
_AUGUST_CARD = re.compile(
    _AUGUST_DAY + r' August Robotics has raised .+? (' + _AUGUST_STAGE + r') (?:equity financing )?round(?=[ ,.:]|$)')


def _august_display_day(match):
    try:
        day, month, year = match.groups()[:3]
        return dt.date(int(year), _DISPLAY_MONTHS.index(month) + 1, int(day)).isoformat()
    except ValueError:
        return None


def _august_news_observation(entry, startup_index, listing, article):
    """Bind a generic browser title and visible date to the same issuer card."""
    url = article.get('final_url') or ''
    markup = article.get('article_markup') or {}
    if not (
        entry['id'] == 'august-robotics-news' and entry['name'] == 'August Robotics'
        and startup_index.get('august robotics') == ('August Robotics', 'augustrobotics.com')
        and entry['url'] == listing.get('url') == listing.get('final_url') == AUGUST_NEWS_LISTING
        and listing.get('status') == article.get('status') == 'ok'
        and not listing.get('not_modified') and not article.get('not_modified')
        and listing.get('http_status', 200) == article.get('http_status', 200) == 200
        and article.get('url') == url and markup.get('canonical_hint') in (None, url)
        and not markup.get('truncated')
        and re.fullmatch(re.escape(AUGUST_NEWS_LISTING) + r'/august-robotics-raises-[a-z0-9]+(?:-[a-z0-9]+)*', url)
    ):
        return '', set()
    # The archived page also has generic CMS headings below its article.
    # Use only the leading H1/H3 pair and require the extracted evidence
    # that binds that same heading and day to the requested document.
    headings = article.get('headings', [])
    if [h.get('level') for h in headings[:2]] != ['h1', 'h3']:
        return '', set()
    heading, displayed = (h.get('text', '') for h in headings[:2])
    headline = re.fullmatch(r'August Robotics raises .+? (' + _AUGUST_STAGE + r') (?:to .+)', heading)
    date_match = re.fullmatch(_AUGUST_DAY, displayed)
    if not headline or not date_match:
        return '', set()
    paragraph = f'{heading} — {displayed}'
    if not any(item.get('source') == url and item.get('text') == paragraph
               for item in article.get('evidence', {}).get('funding_stage', [])):
        return '', set()
    cards = [match for link in listing.get('profile_links', []) if link.get('url') == url
             if (match := _AUGUST_CARD.match(link.get('text', '')))]
    day = _august_display_day(date_match)
    if not day or not cards or any(match[4] != headline[1] for match in cards):
        return '', set()
    listing_days = {_august_display_day(match) for match in cards}
    if None in listing_days:
        return '', set()
    return heading, {day} | listing_days


CARDLESS_NEWS_LISTING = 'https://www.cardless.com/blog'


def _cardless_news_days(entry, startup_index, listing, article):
    """Use the visible date of a same-issuer, self-canonical round announcement."""
    url = article.get('final_url') or ''
    markup = article.get('article_markup') or {}
    listing_markup = listing.get('article_markup') or {}
    if not (
        entry['id'] == 'cardless-news' and entry['name'] == 'Cardless'
        and startup_index.get('cardless') == ('Cardless', 'cardless.com')
        and entry['url'] == listing.get('url') == listing.get('final_url')
            == listing_markup.get('canonical_hint') == CARDLESS_NEWS_LISTING
        and listing.get('status') == article.get('status') == 'ok'
        and not listing.get('not_modified') and not article.get('not_modified')
        and listing.get('http_status', 200) == article.get('http_status', 200) == 200
        and article.get('url') == markup.get('canonical_hint') == url
        and not (markup.get('truncated') or listing_markup.get('truncated'))
        and (stage := re.fullmatch(re.escape(CARDLESS_NEWS_LISTING) + r'/series-([a-z])', url))
    ):
        return set()
    heading = f'Announcing our Series {stage[1].upper()}'
    h1s = [h.get('text') for h in article.get('headings', []) if h.get('level') == 'h1']
    if h1s != [heading] or article.get('title') != f'Cardless Blog - {heading}':
        return set()
    days = set()
    for link in listing.get('profile_links', []):
        if link.get('url') != url:
            continue
        card = re.fullmatch(re.escape(heading) + r' Announcement · ' + _AIVEN_DISPLAY_DATE,
                            link.get('text', ''))
        if card:
            day = _aiven_display_day(card)
            if day is None:
                return set()
            days.add(day)
    return days


SIXSENSE_NEWS_LISTING = 'https://6sense.com/news'
_SIXSENSE_SERIES_C = (SIXSENSE_NEWS_LISTING
                      + '/account-based-sales-and-marketing-software-leader-6sense-closes-40-million-funding-round')
_SIXSENSE_SERIES_C_OPENING = re.compile(
    r'^(?:Book a demo — )?SAN FRANCISCO [–—-] January 15, 2020 [–—-] 6sense'
    r'(?:, [^.]{1,90},)? today announced \$40 million in Series C funding from Insight Partners[.]')


def _sixsense_series_c_date_disagrees(entry, startup_index, listing, article, reported_day):
    # An opening wire dateline can challenge a wrapper date but is not itself
    # proof of when the issuer's migrated page was published or the deal closed.
    markup = article.get('article_markup') or {}
    return bool(
        reported_day != '2020-01-15'
        and entry['id'] == '6sense-news' and entry['name'] == '6sense'
        and startup_index.get('6sense') == ('6sense', '6sense.com')
        and entry['url'] == listing.get('url') == listing.get('final_url') == SIXSENSE_NEWS_LISTING
        and listing.get('status') == article.get('status') == 'ok'
        and listing.get('http_status') == article.get('http_status') == 200
        and not listing.get('not_modified') and not article.get('not_modified')
        and article.get('url') == article.get('final_url') == markup.get('canonical_hint') == _SIXSENSE_SERIES_C
        and any(item.get('source') == _SIXSENSE_SERIES_C
                and _SIXSENSE_SERIES_C_OPENING.match(item.get('text', ''))
                for item in article.get('evidence', {}).get('funding_stage', []))
    )


def issuer_news_publication_hint(entry, startup_index, listing, article, *, additional_days=()):
    # Two saved Aidoc crawls have no NewsArticle or article:published_time,
    # but the self-canonical WordPress WebPage asserts datePublished. Keep
    # this exception at the exact tracked issuer and its direct news pages.
    url = article.get('final_url') or ''
    metadata = article.get('metadata', {})
    aidoc_webpage = (
        entry['id'] == 'aidoc-news' and entry['name'] == 'Aidoc'
        and startup_index.get('aidoc') == ('Aidoc', 'aidoc.com')
        and entry['url'] == listing.get('final_url') == AIDOC_NEWS_LISTING
        and article.get('url') == url
        and re.fullmatch(re.escape(AIDOC_NEWS_LISTING) + r'[a-z0-9-]+/', url)
        and article.get('article_markup', {}).get('canonical_hint') == url
        and metadata.get('og:type') == 'article' and metadata.get('og:url') == url
    )
    day, state = news_publication_hint(
        article, issuer_webpage=bool(aidoc_webpage),
        additional_days=(set(additional_days) | _aiven_news_days(entry, startup_index, listing, article)
                         | _cardless_news_days(entry, startup_index, listing, article)),
    )

    if state == 'reported' and _sixsense_series_c_date_disagrees(entry, startup_index, listing, article, day):
        return '', 'conflict'
    return day, state


def issuer_news_fields(entry, startup_index, listing, article, link_title=''):
    title = article.get('title') or link_title
    august_heading, august_days = _august_news_observation(entry, startup_index, listing, article)
    if title == 'August Robotics | News' and august_heading:
        title = august_heading
    day, state = issuer_news_publication_hint(
        entry, startup_index, listing, article, additional_days=august_days)
    return title, day, state


def crawl_startup_news(registry,args,transport,progress=None,startups=None,previous=None,source_state=None):
    """Discover dated, source-attributed candidates; never publish extracted claims.

    When ``source_state`` carries the listing's stored HTTP validators
    (issue #77) the listing is revalidated conditionally: a 304 means
    the listing is unchanged since the run that recorded the
    validators, so the source yields no candidates this run — that run
    already extracted and queued everything the listing names, and the
    review-queue build is additive, so nothing is lost by skipping the
    re-download and the article fetches it would have selected.
    """
    sources=registry['sources']
    if args.only: sources=[s for s in sources if s['id'] in set(args.only)]
    if args.limit: sources=sources[:args.limit]
    if not sources: raise CrawlError('No startup news sources matched')
    if startups is None: startups=_load_tracked_startups()
    startup_index=_tracked_startup_index(startups)
    name_patterns=_startup_name_patterns(startup_index)
    recorded_urls=_recorded_news_urls(startups)
    if progress: progress.set_total(args.mode,len(sources))
    results=[]; candidates=[]; archive_review_leads=[]
    def fetch(url,host,*,archive=False,validators=None):
        try:
            extra={'validators':validators} if validators else {}
            status,headers,body,final=transport.request(url,host,**extra)
            if status==304 and validators:
                # Revalidation hit: report a successful not-modified
                # fetch (no body exists to extract) so the sampler
                # records a zero-change success and keeps the stored
                # validators fresh for the next run.
                page={'url':url,'final_url':final,'checked_at':utc_now(),
                      'status':'ok','http_status':304,'not_modified':True}
                etag,last_modified=_response_validators(headers)
                if etag: page['etag']=etag
                if last_modified: page['last_modified']=last_modified
                return page
            if status!=200: raise CrawlError(f'HTTP {status}')
            ctype=headers.get('Content-Type','').lower()
            if ctype and 'html' not in ctype: raise CrawlError(f'not HTML: {ctype[:100]}')
            page = {'url':url,'final_url':final,'checked_at':utc_now(),'status':'ok','http_status':status,**extract_page(body,final)}
            etag,last_modified=_response_validators(headers)
            if etag: page['etag']=etag
            if last_modified: page['last_modified']=last_modified
            if archive and url == final == BARAJA_NEWS_ARCHIVE:
                page['archive_review_links'] = _baraja_archive_links(body, page)
            return page
        except (CrawlError,ValueError) as exc:
            return {'url':url,'checked_at':utc_now(),'status':'skipped','reason':str(exc)}
    for entry in sources:
        host=urlsplit(entry['url']).hostname
        page=fetch(entry['url'],host,archive=entry['id']=='baraja-news',
                   validators=_stored_validators(source_state,entry['url'])); pages=[page]; selected=[]
        sitemap = None
        for lead in page.pop('archive_review_links', []):
            recorded = recorded_urls.get(_canonical_recorded_url(lead['url']))
            archive_review_leads.append({**lead, 'source_id': entry['id'],
                'discovered_from': page['final_url'], 'checked_at': page['checked_at'],
                'acquisition': 'issuer-embedded-archive-link', 'review_required': True,
                'already_recorded': recorded is not None})
        if page['status']=='ok' and not page.get('not_modified'):
            ranked=[];seen_links=set()
            source_identity = startup_index.get(entry['name'].casefold())
            own_newsroom = (source_identity is not None
                and source_identity[1] == host.removeprefix('www.')
                and urlsplit(page['final_url']).hostname == host)
            for position,link in enumerate(page.get('profile_links',[])):
                url=link.get('url',''); parts=urlsplit(url); label=link.get('text','')
                if parts.hostname != host: continue
                existing_funding_lead = NEWS_FUNDING.search(label+' '+parts.path)
                award_lead = (not existing_funding_lead and own_newsroom
                    and parts.scheme == 'https' and parts.path != urlsplit(entry['url']).path
                    and not parts.query and _issuer_rd_award_link(label, entry['name']))
                if not existing_funding_lead and not award_lead: continue
                clean=urlunsplit((parts.scheme,parts.netloc,parts.path,parts.query,''))
                if clean==entry['url'] or clean in seen_links: continue
                seen_links.add(clean)
                text=label+' '+parts.path.replace('-',' ')
                # A stage in the slug can be the only signal (ULUU's
                # headline says "attracts"). Break funding ties ahead of
                # generic awards without adding requests or classifying facts.
                score=(4 if NEWS_PRIORITY.search(text) else 0)+(2 if entry['name'].casefold() in label.casefold() else 0)+(1 if NEWS_SERIES.search(text) else 0)
                ranked.append((-1 if award_lead else score, position, {'url':clean,'title':label[:200]}))
            selected=[item for _,_,item in sorted(ranked,key=lambda row:(-row[0],row[1]))[:args.follow]]
            # The exact approved Abridge listing dropped all historical round
            # links; its own sitemap lists them. Never displace a normal follow.
            if (not selected and args.follow > 0 and entry['id']=='abridge-news'
                    and entry['name']=='Abridge' and entry['url']==page['final_url']==ABRIDGE_NEWS_LISTING
                    and startup_index.get('abridge')==('Abridge','abridge.com')):
                sitemap, leads = _abridge_sitemap_observation(transport,host)
                for lead in leads:
                    recorded = recorded_urls.get(_canonical_recorded_url(lead['url']))
                    archive_review_leads.append({**lead, 'source_id': entry['id'],
                        'discovered_from': sitemap['url'], 'checked_at': sitemap['checked_at'],
                        'acquisition': 'issuer-sitemap-funding-slug', 'review_required': True,
                        'already_recorded': recorded is not None})
            for target in selected:
                article=fetch(target['url'],host); pages.append(article)
                if article['status']!='ok': continue
                title, published_hint, date_state = issuer_news_fields(
                    entry, startup_index, page, article, target['title'])
                startup,basis=attribute_news_candidate(
                    entry,startup_index,name_patterns,title,
                    article.get('evidence',{}))
                recorded=recorded_urls.get(
                    _canonical_recorded_url(article.get('final_url')))
                candidate={'startup':startup,'attribution':basis,
                    'source_id':entry['id'],'source_name':entry['name'],
                    'title':title,
                    'url':article.get('final_url'), 'discovered_from':page['final_url'],
                    'checked_at':article['checked_at'], 'published_hint':published_hint,
                    'publication_date_state':date_state,
                    'amount_mentions':article.get('amount_mentions',[]), 'evidence':article.get('evidence',{}),
                    'review_required':True,
                    'already_recorded':recorded is not None}
                if recorded is not None:
                    candidate['already_recorded_as']=recorded['recorded_as']
                    candidate['already_recorded_for']=recorded['startup']
                candidates.append(candidate)
        result = {'name':entry['name'],'url':entry['url'],'pages':pages}
        if sitemap is not None:
            result['archive_sitemap'] = sitemap
        results.append(result)
        if progress: progress.source_done(args.mode,entry['name'],failed=page['status']!='ok',candidates=len(candidates),error=page.get('reason'))
        print(f"[{len(results)}/{len(sources)}] {entry['name']}: {page['status']}; {len(selected)} articles",file=sys.stderr)
    return {'version':1,'mode':'news','generated_at':utc_now(),'results':results,'candidates':candidates,
            'already_recorded_candidates':sum(1 for c in candidates if c.get('already_recorded')),
            'archive_review_leads':archive_review_leads,
            'run_report':news_run_report(results,candidates,previous),
            'coverage':page_fetch_coverage(results,candidates),
            'warning':'Unreviewed article and amount candidates; verify the startup, transaction, currency, date and source before publication.'}

def _candidate_source_name(candidate):
    return (candidate.get('partner') or candidate.get('source_name')
            or candidate.get('startup') or '')

def page_fetch_coverage(results, candidates=None):
    """Describe attempted page fetches, not completeness of the source universe.

    ``sources`` records per-source status (R12): ok when at least one page
    fetched, failed when pages were attempted but none succeeded (annotated
    with a note, never silently green), not_attempted when no pages were
    tried. ``rows`` is the number of candidates attributed to the source;
    it is only reported when ``candidates`` is supplied (sites mode has no
    separately attributed candidate list, so it omits the field rather
    than reporting a misleading zero).
    """
    pages=[page for row in results for page in row.get('pages', [])]
    succeeded=sum(page.get('status')=='ok' for page in pages)
    failed=len(pages)-succeeded
    status=('not_attempted' if not pages else 'none_succeeded' if not succeeded
            else 'partial' if failed else 'all_succeeded')
    sources=[]
    for row in results:
        row_pages=row.get('pages', [])
        ok=sum(page.get('status')=='ok' for page in row_pages)
        source_status='ok' if ok else ('failed' if row_pages else 'not_attempted')
        entry={'source':row.get('name'), 'source_url':row.get('url'),
               'status':source_status, 'pages_ok':ok, 'pages_attempted':len(row_pages)}
        if candidates is not None:
            entry['rows']=sum(1 for candidate in candidates
                              if _candidate_source_name(candidate)==row.get('name'))
        if source_status=='failed':
            entry['note']='No pages fetched successfully for this source'
        sources.append(entry)
    coverage={'fetch_status':status, 'sources_attempted':len(results),
              'pages_attempted':len(pages), 'pages_succeeded':succeeded,
              'pages_skipped_or_failed':failed,
              'sources':sources,
              'note':'Counts cover attempted pages only; they do not establish complete source coverage or verified facts.'}
    if candidates is not None:
        coverage['unreviewed_candidates']=len(candidates)
    return coverage

def _normalise_profile_name(name):
    return ' '.join(str(name or '').split()).casefold()

def dedupe_profile_candidates(rows, seen=None):
    """Drop rows repeating a (normalised name, candidate URL) pair already seen.

    ``seen`` is shared across the pages of one partner (R6), so a company,
    person or image row found on the homepage and again on a portfolio
    page is kept once. The first occurrence wins, retaining the earliest
    source page. Returns ``(kept_rows, dropped_count)``.
    """
    if seen is None: seen=set()
    kept=[]; dropped=0
    for row in rows:
        key=(_normalise_profile_name(row.get('name')), row.get('candidate_url') or '')
        if key in seen: dropped+=1; continue
        seen.add(key); kept.append(row)
    return kept, dropped

def profile_run_audit(results, candidates=None):
    """Audited per-source run report for profile crawls (issue #78).

    Reports every source page and keeps the record classes the
    acceptance criteria name separate, per source: ``discovered``
    (eligible profile leads within the retained observations),
    ``already_known`` (rows dropped as duplicates of a row already
    staged in this run), ``ambiguous`` (observations whose name could
    not be resolved without guessing — unresolved card/link names),
    ``accepted`` (candidates staged for review from this source; all
    staged rows stay ``review_required``, so accepted means staged,
    never published or verified) and ``failed`` (source pages that
    could not be fetched). Leads omitted only by the lead limit are
    reported as ``omitted_by_lead_limit``, never folded into another
    class. Sources with no measured lead pages report discovered as
    the staged-candidate count fallback is NOT applied: unmeasured
    stays zero with ``pages_measured`` 0 so the gap is visible.
    """
    candidates = candidates or []
    sources = []
    for result in results:
        pages = result.get('pages', [])
        discovered = 0; ambiguous = 0; omitted = 0; measured = 0
        for page in pages:
            batch = page.get('profile_lead_coverage')
            if batch is None: continue
            measured += 1
            discovered += batch.get('eligible_within_retained_links', 0)
            ambiguous += batch.get('unresolved_name_within_retained_links', 0)
            omitted += batch.get('omitted_by_lead_limit', 0)
        name = result.get('name')
        sources.append({
            'source': name, 'source_url': result.get('url'),
            'source_pages': len(pages),
            'pages_ok': sum(1 for page in pages if page.get('status') == 'ok'),
            'failed': sum(1 for page in pages if page.get('status') != 'ok'),
            'pages_measured': measured,
            'discovered': discovered,
            'already_known': result.get('duplicates_dropped', 0),
            'ambiguous': ambiguous,
            'accepted': sum(1 for row in candidates
                            if _candidate_source_name(row) == name),
            'omitted_by_lead_limit': omitted,
        })
    totals = {key: sum(source[key] for source in sources)
              for key in ('source_pages', 'pages_ok', 'failed', 'pages_measured',
                          'discovered', 'already_known', 'ambiguous', 'accepted',
                          'omitted_by_lead_limit')}
    return {'sources': sources, 'totals': totals,
            'note': ('Accepted counts candidates staged for review in this run, '
                     'not published facts. Already-known counts duplicates dropped '
                     'within this run, not matches against the reviewed graph.')}


def profile_batch_coverage(results):
    """Summarize measured team or portfolio pages without treating unmeasured kinds as zero."""
    by_kind = {}
    for result in results:
        for page in result['pages']:
            batch = page.get('profile_lead_coverage')
            if batch is None: continue
            report = by_kind.setdefault(page.get('profile_lead_kind') or page['profile_kind'], {
                'pages_measured':0, 'eligible_within_retained_links':0,
                'returned':0, 'omitted_by_lead_limit':0, 'pages_at_profile_link_limit':0,
            })
            for key in ('eligible_within_retained_links', 'returned', 'omitted_by_lead_limit'):
                report[key] += batch[key]
            if 'unresolved_name_within_retained_links' in batch:
                key = 'unresolved_name_within_retained_links'
                report[key] = report.get(key, 0) + batch[key]
                measured = 'pages_measured_for_unresolved_names'
                report[measured] = report.get(measured, 0) + 1
            report['pages_measured'] += 1
            report['pages_at_profile_link_limit'] += int(batch['profile_links_at_limit'])
    return by_kind


def crawl_profiles(catalogue,args,transport,company=False,source_state=None,progress=None,
                   *, reviewed_companies=None):
    seeds=load_approved_csv(args.approved,set(catalogue['partnerLeads']),require_qid=False)
    if args.partner: seeds=[s for s in seeds if args.partner.casefold() in s['name'].casefold()]
    seeds,sampling_skipped=_apply_sampling(seeds,source_state)
    if args.limit: seeds=seeds[:args.limit]
    if not seeds: raise CrawlError('No approved partner websites matched')
    if progress: progress.set_total(args.mode,len(seeds))
    results=[]; candidates=[]
    def fetch(url,host,scope,company_name):
        try:
            status,headers,body,final=scoped_request(transport,url,host,scope)
            ctype=headers.get('Content-Type','').lower()
            if status!=200: raise CrawlError(f'HTTP {status}')
            if ctype and 'html' not in ctype: raise CrawlError(f'not HTML: {ctype[:100]}')
            return {'url':url,'final_url':final,'checked_at':utc_now(),'status':'ok','http_status':status,
                    **extract_page(body,final,company_name=company_name)}
        except (CrawlError,ValueError) as exc:
            return {'url':url,'checked_at':utc_now(),'status':'skipped','reason':str(exc)}
    for seed in seeds:
        host=urlsplit(seed['url']).hostname
        scope=seed.get('crawl_scope'); follow=min(args.follow,scope['max_follow']) if scope else args.follow
        seen=set(); duplicates=0
        company_name=seed['name'] if company else None
        homepage=fetch(seed['url'],host,scope,company_name); pages=[homepage]; discovered=[]
        homepage_leads=[]
        if homepage['status']=='ok':
            if not company and is_sidestage_profile_home(homepage,seed['url']):
                homepage_leads, homepage['profile_lead_coverage']=sidestage_home_team_batch(homepage)
                for lead in homepage_leads: lead['partner']=seed['name']
                homepage['profile_lead_kind']='people'
            media=extract_profile_media_leads(seed['name'],homepage,'homepage')
            kept,dropped=dedupe_profile_candidates(homepage_leads+media,seen)
            candidates.extend(kept); duplicates+=dropped
            # Explicit document scopes override this default profile
            # selection and never acquire permissions from the roster.
            founder_sources = ()
            if company and scope is None:
                reviewed = (reviewed_companies or {}).get(seed['name'], {})
                founder_sources = {
                    source for founder in reviewed.get('founders', [])
                    if (source := evidence_url(founder.get('source'), seed['url']))
                }
            discovered=profile_landing_links(homepage,seed['url'],follow,include_about=company,
                                             founder_sources=founder_sources)
            if company and scope is not None:
                kinds={item['url']:item['kind'] for item in discovered}
                visited={scope_url(homepage['final_url'],host),scope_url(seed['url'],host)}
                approved=[{'url':url,'kind':kinds.get(url,'approved-document')}
                          for url in scope['allowed_urls']
                          if url not in scope['denied_urls'] and url not in visited]
                # Retain skipped-link evidence for unused follow slots. The
                # existing request guard rejects out-of-scope links before I/O.
                approved_urls={item['url'] for item in approved}
                discovered=(approved+[item for item in discovered
                                      if item['url'] not in approved_urls | visited])[:follow]
            for target in discovered:
                page=fetch(target['url'],host,scope,company_name); page['profile_kind']=target['kind']; pages.append(page)
                if page['status']=='ok':
                    new_rows=[]
                    if target['kind'] in PROFILE_PATH_RULES:
                        leads, page['profile_lead_coverage'] = profile_lead_batch(seed['name'],page,target['kind'])
                        new_rows.extend(leads)
                    new_rows.extend(extract_profile_media_leads(seed['name'],page,target['kind']))
                    if target['kind'] == 'people':
                        # Bind using this page's observations, before a
                        # duplicate image from the homepage can hide them.
                        bind_profile_headshot_candidates(
                            new_rows, {seed['name']: seed['asset_hosts']})
                    kept,dropped=dedupe_profile_candidates(new_rows,seen)
                    candidates.extend(kept); duplicates+=dropped
        row={'name':seed['name'],'url':seed['url'],'pages':pages,**({'crawl_scope':scope} if scope is not None else {}),
                        'duplicates_dropped':duplicates,
                        'note':('Team leads staged from the homepage' if homepage_leads
                                else 'No matching team or portfolio links found')
                               if homepage['status']=='ok' and not discovered else ''}
        if source_state is not None: row['sampling_priority']=seed.get('sampling_priority')
        results.append(row)
        if progress: progress.source_done(args.mode,seed['name'],failed=homepage['status']!='ok',candidates=len(candidates),error=homepage.get('reason'))
        print(f"[{len(results)}/{len(seeds)}] {seed['name']}: {homepage['status']}; {len(discovered)} profile pages",file=sys.stderr)
    bindings = sum(bool(row.get('headshot_candidate')) for row in candidates)
    coverage = page_fetch_coverage(results,candidates)
    coverage['profile_headshot_bindings'] = bindings
    coverage['profile_leads_by_kind'] = profile_batch_coverage(results)
    output={'version':1,'mode':'profiles','generated_at':utc_now(),'results':results,'candidates':candidates,
            'run_audit':profile_run_audit(results,candidates),
            'coverage':coverage,
            'warning':'Links are unreviewed leads, not verified people, roles, investments or current relationships. Verify each against its source before publishing.'}
    if source_state is not None: output['sampling_skipped']=sampling_skipped
    return output

def logo_resolution(body, kind):
    """Report encoded raster dimensions without decoding untrusted images."""
    width=height=None
    if kind=='png' and len(body)>=24 and body[12:16]==b'IHDR':
        width=int.from_bytes(body[16:20],'big'); height=int.from_bytes(body[20:24],'big')
    elif kind=='gif' and len(body)>=10:
        width=int.from_bytes(body[6:8],'little'); height=int.from_bytes(body[8:10],'little')
    if width and height:
        return {'width':width,'height':height,'quality':'small raster' if max(width,height)<128 else 'raster'}
    return {'quality':'vector' if kind=='svg' else 'unknown'}

def logo_candidate_priority(item):
    """Rank logo candidates so the real logo is fetched before favicons.

    Structured and metadata logos first, then header/home-link page logos,
    then other page logos, then site icons. The previous sort only demoted
    .ico site-icons, so under --logo-limit the first candidates fetched were
    usually favicons and the structured logo stayed not_fetched.
    """
    kind = item.get('kind')
    if kind in ('structured-logo', 'metadata-logo'):
        return (0, 0)
    if kind == 'page-logo-image':
        evidence = item.get('evidence') or {}
        return (1, 0) if evidence.get('home_link') or evidence.get('in_header_or_nav') else (2, 0)
    if kind == 'site-icon':
        return (3, 1) if urlsplit(item['url']).path.lower().endswith('.ico') else (3, 0)
    return (3, 0)


def fetch_image_bytes(transport, url):
    """Fetch one image through the transport guards and identify its format.

    Returns (body, kind, final_url). Raises CrawlError on any failure. The
    caller owns the host decision: only call with a URL whose host is the
    page's own host or an explicitly approved asset host.
    """
    status, headers, body, final = transport.request(
        url, urlsplit(url).hostname,
        accept='image/svg+xml,image/png,image/webp,image/jpeg,image/gif')
    if status != 200:
        raise CrawlError(f'HTTP {status}')
    head = body[:2048].lstrip().lower()
    kind = ('ico' if len(body) >= 6 and body[:4] == b'\x00\x00\x01\x00' and body[4:6] != b'\x00\x00'
            else 'png' if body.startswith(b'\x89PNG\r\n\x1a\n')
            else 'jpeg' if body.startswith(b'\xff\xd8\xff')
            else 'gif' if body.startswith((b'GIF87a', b'GIF89a'))
            else 'webp' if body[:4] == b'RIFF' and body[8:12] == b'WEBP'
            else 'svg' if b'<svg' in head and not head.startswith(b'<!doctype html') else '')
    if not kind:
        raise CrawlError('Response is not a recognised image')
    return body, kind, final


def logo_capture_coverage(results, candidates):
    """Summarise staged observations without treating capture as review or publication."""
    coverage=page_fetch_coverage(results,candidates)
    counts={status:0 for status in ('captured','duplicate','skipped','not_fetched')}
    digests=set()
    for row in candidates:
        status=row['status']
        counts[status]+=1
        if status=='captured':
            digests.add(row['sha256'])
    for old, new in (
        ('sources_attempted','source_entries'),('pages_attempted','page_observations'),
        ('pages_succeeded','successful_page_observations'),
        ('pages_skipped_or_failed','failed_page_observations'),
    ):
        coverage[new]=coverage.pop(old)
    coverage['logo_candidates']={
        'observed':len(candidates),
        'capture_attempted':counts['captured']+counts['duplicate']+counts['skipped'],
        **counts,
        'distinct_captured_files':len(digests),
    }
    coverage['note']=('Page observations may reuse a fetch result and do not count requests. '
        'Capture attempts count candidate processing, not HTTP exchanges. Candidate rows '
        'may repeat across pages; file counts are distinct by SHA-256. No bytes are reviewed or published here.')
    return coverage


def logo_depicted_in_artwork(evidence):
    """Recognize labels that describe a scene or object containing the mark."""
    before_logo = re.split(r'\blogo\b', evidence.get('alt', ''), maxsplit=1, flags=re.I)
    if len(before_logo) != 2:
        return False
    return bool(re.search(
        r'\b(?:artwork|booth|cards?|cover|crowd|landscape|people|photo|screen|sign|stadium|text)\b'
        r'.*\b(?:with|featuring|features|showing|shows|displaying|displays|bearing)\b',
        before_logo[0], re.I,
    ))


def stage_logo_candidates(results,args,transport,progress=None,*,subject='partner'):
    """Capture candidate bytes from the reviewed site or its explicitly approved asset hosts.

    Files are opaque .bin research artefacts and are never served by the site.
    """
    rows=[]; folder=args.out/'logo-files'; folder.mkdir(parents=True,exist_ok=True)
    if progress: progress.set_total(args.mode,len(results))
    for entry in results:
        for page in entry.get('pages',[]):
            if page.get('status')!='ok': continue
            accepted=0; attempts=0; seen_digests=set()
            # Bound retries even if a site supplies many duplicate or broken images.
            max_attempts=min(args.logo_limit*3,15)
            # Prefer higher-resolution alternatives before legacy favicons under the capture limit.
            candidates=sorted(page.get('logo_candidates',[]),key=logo_candidate_priority)
            for item in candidates:
                row={subject:entry['name'],'page':page['final_url'],**item,'status':'not_fetched'}
                if entry.get('crawl_scope') is not None: row['reason']='Scoped document approval does not authorize asset downloads'
                elif item['kind']=='social-image': row['reason']='Social images are not automatically treated as logos'
                elif (subject=='company' and item['kind']=='page-logo-image'
                      and not any((item.get('evidence') or {}).get(key)
                                  for key in ('home_link', 'in_header_or_nav', 'in_footer'))):
                    row['reason']='Logo outside site branding requires separate review'
                elif (subject=='company' and item['kind']=='page-logo-image'
                      and logo_depicted_in_artwork(item.get('evidence') or {})):
                    row['reason']='Image label describes artwork containing a logo'
                elif not item['same_host'] and (urlsplit(item['url']).hostname or '').lower() not in entry.get('asset_hosts',[]): row['reason']='External asset host requires separate review'
                elif accepted>=args.logo_limit: row['reason']='Per-site candidate limit reached'
                elif attempts>=max_attempts: row['reason']='Per-site attempt limit reached'
                else:
                    attempts+=1
                    try:
                        body, kind, final = fetch_image_bytes(transport, item['url'])
                        # Store as opaque bytes: never execute, inline, or publish without review.
                        digest=hashlib.sha256(body).hexdigest()
                        if digest in seen_digests:
                            row.update(status='duplicate',final_url=final,format=kind,sha256=digest,reason='Identical bytes already captured for this page')
                        else:
                            seen_digests.add(digest); (folder/(digest+'.bin')).write_bytes(body)
                            row.update(status='captured',final_url=final,format=kind,sha256=digest,bytes=len(body),file=str(folder/(digest+'.bin')),resolution=logo_resolution(body,kind))
                            accepted+=1
                    except (CrawlError,ValueError,OSError) as exc: row.update(status='skipped',reason=str(exc))
                rows.append(row)
        if progress: progress.source_done(args.mode,entry['name'],failed=not any(p.get('status')=='ok' for p in entry.get('pages',[])),candidates=len(rows),error=_first_page_error(entry.get('pages',[])))
    return rows


def stage_partner_logos(snapshot,args,transport,progress=None):
    rows=stage_logo_candidates(snapshot['results'],args,transport,progress)
    return {'version':1,'mode':'logos','generated_at':utc_now(),'results':snapshot['results'],'candidates':rows,
            'coverage':logo_capture_coverage(snapshot['results'],rows),
            'warning':'Untrusted candidate files require identity, license and safety review before publishing. A favicon or social image may not be the partner logo.'}


HEADSHOT_ALT_PATTERN = re.compile(r'^Photo of\s+(?P<name>.+?)\s*$', re.I)
# Lowercase particles that legitimately appear inside a person's name.
_HEADSHOT_NAME_PARTICLES = frozenset({
    'van', 'von', 'de', 'der', 'den', 'del', 'della', 'di', 'da', 'do',
    'dos', 'das', 'le', 'bin', 'ibn', 'al', 'ter', 'ten'})
# Words that mark a caption as page imagery, never a person.
_HEADSHOT_NON_PERSON_WORDS = frozenset({
    'site', 'sites', 'headquarters', 'hq', 'facility', 'facilities',
    'building', 'buildings', 'campus', 'office', 'offices', 'lab', 'labs',
    'laboratory', 'logo', 'placeholder', 'team', 'group', 'staff', 'aerial'})


def headshot_person_name(label):
    """Return the person's name when an image label is a 'Photo of <name>' alt.

    Only an explicit photographer-style caption counts: the text after
    'Photo of' must read as a person's name — capitalised name tokens,
    allowing honorifics ('Prof.', 'Dr.'), initials ('E.') and lowercase
    particles ('van') — and must not name a place, facility or other page
    imagery. Anything else returns None.
    """
    if not isinstance(label, str):
        return None
    match = HEADSHOT_ALT_PATTERN.match(' '.join(label.split()))
    if not match:
        return None
    name = match.group('name')
    tokens = name.split()
    if not 1 <= len(tokens) <= 6:
        return None
    capitalised = 0
    for token in tokens:
        word = token.strip('.,')
        if not word or word.casefold() in _HEADSHOT_NON_PERSON_WORDS:
            return None
        if word == word.casefold() and word.casefold() in _HEADSHOT_NAME_PARTICLES:
            continue
        if not (word[0].isupper()
                and all(char.isalpha() or char in "'’.-" for char in word)):
            return None
        if len(word) >= 2:
            capitalised += 1
    return name if capitalised else None


def filter_portrait_headshots(candidates):
    """Keep only 'Photo of <name>' image rows as portraits-mode headshots.

    Portraits mode inherits every page image observed by the company-profile
    crawl; counting all of them as portrait candidates buried the real
    headshot leads (crawl #46: 42 candidates, only 20 matching alt labels).
    Non-image rows (social, company-profile, professional-bio, staged
    portrait bytes) pass through unchanged; image rows survive only when
    their alt text names a person, and gain that name as person_name.
    Returns (kept, excluded_image_count).
    """
    kept = []
    excluded = 0
    for row in candidates:
        if row.get('kind') != 'image':
            kept.append(row)
            continue
        person = headshot_person_name(row.get('name'))
        if person is None:
            excluded += 1
            continue
        kept.append({**row, 'headshot': True, 'person_name': person})
    return kept, excluded


def bind_profile_headshot_candidates(candidates, asset_hosts=None):
    """Bind 'Photo of <name>' image rows to same-page people rows (#354).

    Profiles mode emits people rows (``kind == 'people'``) from labelled
    links and image rows from page media, but never connected them: a team
    page image whose alt text is 'Photo of <name>' and whose name matches
    a people row observed on the same page is that person's headshot lead.
    The match reuses ``headshot_person_name`` (the #393 portraits filter),
    so page imagery and logos never bind. A bound image becomes a
    review-gated ``headshot_candidate`` on the people row — nothing is
    fetched or published here — and its fetch eligibility follows the same
    rule as professional-bio candidates: the page's own host or one of the
    seed's per-seed ``asset_hosts`` is reviewable, any other external host
    requires separate review. Explicit captions keep their existing priority.
    A plain full-name alt can also be a lead on a team page when it agrees
    with one same-page person and their same-host profile URL slug, and one
    unambiguous image URL. Neither form verifies identity or grants access.
    Returns the number of bindings made.
    """
    asset_hosts = asset_hosts or {}
    people = {}
    for row in candidates:
        if row.get('kind') == 'people':
            key = (row.get('partner'), row.get('source_url'),
                   _normalise_profile_name(row.get('name')))
            people.setdefault(key, row)
    people_urls = {}
    plain_images = {}
    labels_by_url = {}
    for row in candidates:
        partner, source = row.get('partner'), row.get('source_url')
        name = _normalise_profile_name(row.get('name'))
        url = row.get('candidate_url')
        key = (partner, source, name)
        if row.get('kind') == 'people':
            people_urls.setdefault(key, set()).add(url)
        elif row.get('kind') == 'image' and url and name:
            labels_by_url.setdefault((partner, source, url), set()).add(
                _normalise_profile_name(headshot_person_name(row.get('name')) or name))
            if row.get('page_kind') == 'people':
                plain_images.setdefault(key, []).append(row)
    bindings = 0

    def bind(row, target, person, evidence):
        nonlocal bindings
        url = row.get('candidate_url')
        host = (urlsplit(url).hostname or '').lower() if url else ''
        source_host = (urlsplit(row.get('source_url') or '').hostname or '').lower()
        approved = asset_hosts.get(row.get('partner')) or []
        target['headshot_candidate'] = {
            'candidate_url': url, 'source_url': row.get('source_url'),
            'status': 'not_fetched', 'review_required': True,
            'binding_evidence': evidence,
            'reason': ('Rights and image review required'
                       if host == source_host or host in approved
                       else 'External asset host requires separate review')}
        row.update(headshot=True, person_name=person, bound_person=target.get('name'))
        bindings += 1

    for row in candidates:
        if row.get('kind') != 'image':
            continue
        person = headshot_person_name(row.get('name'))
        if person is None:
            continue
        target = people.get((row.get('partner'), row.get('source_url'),
                             _normalise_profile_name(person)))
        if target is not None and 'headshot_candidate' not in target:
            bind(row, target, person, 'explicit-photo-alt')
    for key, rows in plain_images.items():
        partner, source, name = key
        if not source or len(name.split()) < 2 or len(people_urls.get(key, ())) != 1:
            continue
        target = people[key]
        profile = target.get('candidate_url')
        if not profile or 'headshot_candidate' in target:
            continue
        parts = urlsplit(profile)
        if (parts.scheme != 'https' or parts.netloc != urlsplit(source).netloc
                or not PROFILE_PATH_RULES['people'].search(parts.path)
                or _normalise_profile_name(slug_derived_name(profile)) != name):
            continue
        urls = {row['candidate_url'] for row in rows}
        if len(urls) != 1 or any(row.get('label_distinct_image_paths', 0) > 1
                                 for row in rows):
            continue
        row = rows[0]
        if labels_by_url[(partner, source, row['candidate_url'])] != {name}:
            continue
        bind(row, target, target['name'], 'team-alt-and-profile-slug')
    return bindings


def stage_headshots(result, scopes, args, transport):
    """Fetch portrait bytes for professional-bio headshot candidates.

    Runs after crawl_company_profiles: each professional-bio candidate with a
    headshot_candidate is fetched through the same transport guards as logos
    (approved host, public address, throttle, 429 stop). Files are opaque
    .bin research artefacts, never served or published without review.
    LinkedIn and other social hosts are never fetched, and scoped document
    approval never authorizes an asset download.
    """
    rows = []
    folder = args.out / 'portrait-files'
    folder.mkdir(parents=True, exist_ok=True)
    for candidate in list(result.get('candidates', [])):
        headshot = candidate.get('headshot_candidate')
        if not headshot:
            continue
        company = candidate.get('company')
        url = headshot.get('candidate_url')
        row = {'company': company, 'name': candidate.get('name'), 'role': candidate.get('role'),
               'kind': 'portrait', 'candidate_url': url, 'source_url': headshot.get('source_url'),
               'checked_at': candidate.get('checked_at'), 'status': 'not_fetched',
               'review_required': True}
        host = (urlsplit(url).hostname or '').lower() if url else ''
        if scopes.get(company) is not None:
            row['reason'] = 'Scoped document approval does not authorize asset downloads'
        elif host in ('linkedin.com', 'www.linkedin.com'):
            row['reason'] = 'Social hosts are never fetched as headshots'
        elif headshot.get('reason') == 'External asset host requires separate review':
            row['reason'] = 'External asset host requires separate review'
        elif not url:
            row['reason'] = 'No portrait URL was recorded for this person'
        else:
            try:
                body, kind, final = fetch_image_bytes(transport, url)
                digest = hashlib.sha256(body).hexdigest()
                (folder / (digest + '.bin')).write_bytes(body)
                row.update(status='captured', final_url=final, format=kind, sha256=digest,
                           bytes=len(body), file=str(folder / (digest + '.bin')),
                           resolution=logo_resolution(body, kind))
            except (CrawlError, ValueError, OSError) as exc:
                row.update(status='skipped', reason=str(exc))
        rows.append(row)
    return rows


COMPANY_PROFILES_SNAPSHOT = 'latest-company-profiles.json'
# The workflow runs company-profiles immediately before portraits in the
# same job, minutes apart. This window only stops a standalone portraits
# run in a long-lived --out directory from resurrecting an earlier run's
# snapshot instead of crawling.
PORTRAITS_REUSE_MAX_AGE_S = 6 * 60 * 60


def _company_profile_seed_names(args):
    """Seed names a company-profiles crawl with these args would fetch.

    Mirrors the seed selection of crawl_company_profiles/crawl_profiles
    (approved CSV, then the --partner and --limit narrowing) so a
    snapshot can be checked against exactly this invocation's seeds.
    """
    startups = json.loads((ROOT / 'data/startup-research.json').read_text(encoding='utf-8'))['startups']
    seeds = load_approved_csv(args.approved, {row['name'] for row in startups}, require_qid=False)
    if getattr(args, 'partner', None):
        seeds = [seed for seed in seeds if args.partner.casefold() in seed['name'].casefold()]
    if getattr(args, 'limit', 0):
        seeds = seeds[:args.limit]
    return [seed['name'] for seed in seeds]


def load_reusable_company_profiles(args):
    """Return this run's company-profiles snapshot for portraits, or None.

    Portraits is company-profiles plus portrait staging (F4): when the
    deep mode already fetched every company page earlier in the same
    run, re-crawling them doubles the load on source hosts and reports
    every shared page failure a second time. Reuse therefore requires
    the snapshot the workflow just wrote into --out: right mode, fresh,
    and covering exactly the seeds this invocation would crawl.
    Anything else returns None and portraits crawls as before.
    """
    out = getattr(args, 'out', None)
    if out is None or getattr(args, 'approved', None) is None:
        return None
    try:
        snapshot = json.loads((Path(out) / COMPANY_PROFILES_SNAPSHOT).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(snapshot, dict) or snapshot.get('mode') != 'company-profiles':
        return None
    results, candidates = snapshot.get('results'), snapshot.get('candidates')
    if not isinstance(results, list) or not isinstance(candidates, list):
        return None
    if not all(isinstance(row, dict) for row in results):
        return None
    try:
        generated = dt.datetime.fromisoformat(
            str(snapshot.get('generated_at') or '').replace('Z', '+00:00'))
    except ValueError:
        return None
    if generated.tzinfo is None:
        return None
    age = time.time() - generated.timestamp()
    if age < -300 or age > PORTRAITS_REUSE_MAX_AGE_S:
        return None
    try:
        expected = _company_profile_seed_names(args)
    except (OSError, ValueError, KeyError, CrawlError):
        return None
    if [row.get('name') for row in results] != expected:
        return None
    return snapshot


def portrait_alt_roster_coverage(candidates, startups):
    """Count caption leads against a company's roster, not confirmed portraits.

    Caption and roster only: no image binding, source permission, or I/O.
    Preserve other named people as review evidence without counting them as
    founders. A known photo reference is not proof that its bytes are current.
    """
    def key(name):
        name = _normalise_profile_name(name).replace('’', "'")
        return re.sub(r'^(?:(?:prof|dr)\.?\s+)+', '', name)

    companies = {row['name']: row for row in startups}
    names = {name: {} for name in companies}
    for name, company in companies.items():
        for founder in company.get('founders', []):
            if match := key(founder.get('name')):
                names[name].setdefault(match, []).append(founder)
    counts = dict.fromkeys(('founder_caption_matches', 'founder_caption_without_photo_reference',
                            'other_or_unresolved_person_captions'), 0)
    for row in candidates:
        if row.get('kind') != 'image' or not row.get('headshot'):
            continue
        company = companies.get(row.get('company'))
        source = evidence_url(row.get('source_url'), row.get('source_url') or '')
        roster = names.get(row.get('company'), {}).get(key(row.get('person_name')), [])
        if (not company or not source or
                urlsplit(source).netloc != urlsplit(company.get('website') or '').netloc or
                len(roster) != 1 or row.get('label_distinct_image_paths', 0) > 1):
            counts['other_or_unresolved_person_captions'] += 1
            continue
        counts['founder_caption_matches'] += 1
        if not roster[0].get('photo_url') and not roster[0].get('photo'):
            counts['founder_caption_without_photo_reference'] += 1
    return counts


def crawl_portraits(args, transport, progress=None):
    """Company-profile crawl plus portrait-byte staging for its bio candidates."""
    startups = json.loads((ROOT / 'data/startup-research.json').read_text(encoding='utf-8'))['startups']
    result = load_reusable_company_profiles(args)
    if result is not None:
        # F4: consume the pages company-profiles already fetched in this
        # run instead of crawling them again. The marker tells the
        # progress reporter that the shared fetch counts belong to
        # company-profiles alone, so shared failures are reported once.
        result['reused_company_profiles'] = {
            'snapshot': COMPANY_PROFILES_SNAPSHOT,
            'generated_at': result.get('generated_at'),
        }
    else:
        result = crawl_company_profiles(startups, args, transport, progress=progress)
    result['mode'] = 'portraits'
    result.pop('company_logo_candidates', None)  # Remain in the company-profiles artifact.
    kept, excluded = filter_portrait_headshots(result['candidates'])
    result['candidates'] = kept
    scopes = {row['name']: row.get('crawl_scope') for row in result['results']}
    headshots = sum(1 for row in kept if row.get('kind') == 'image' and row.get('headshot'))
    bios = [row for row in kept if row.get('kind') == 'professional-bio']
    staged = stage_headshots(result, scopes, args, transport)
    result['candidates'].extend(staged)
    result['coverage'] = page_fetch_coverage(result['results'], result['candidates'])
    staging = {status: sum(row['status'] == status for row in staged)
               for status in ('captured', 'not_fetched', 'skipped')}
    result['coverage']['portraits'] = {
        'alt_label_leads': headshots,
        **portrait_alt_roster_coverage(kept, startups),
        'excluded_image_observations': excluded,
        'professional_bio_rows': len(bios),
        'press_kit_portrait_leads': sum(row.get('kind') == 'press-kit-portrait-lead' for row in kept),
        'bio_headshot_candidates': sum(bool(row.get('headshot_candidate')) for row in bios),
        'staging_rows': len(staged),
        # A guard inside staged retrieval may stop an attempt before HTTP.
        'staging_attempted': staging['captured'] + staging['skipped'],
        **staging,
        'staged_bytes': sum(row['bytes'] for row in staged if row['status'] == 'captured'),
    }
    result['notes'] = [
        f"{headshots} headshot candidates matched the 'Photo of <name>' "
        f"alt-text rule; {excluded} other page images were excluded from "
        'portrait candidates.']
    result['warning'] = ('Research-only page observations and unreviewed portrait bytes, '
                         'not verified headshots. Review each subject, role and asset '
                         'provenance before publication. No image is published by this mode.')
    return result

WA_CARBON_LANDING = '/service/community-services/grants-and-subsidies/carbon-innovation-grants-program'
WA_CARBON_IDENTITY = re.compile(r'\bcarbon[\s-]+innovation[\s-]+grants?[\s-]+program(?:me)?\b', re.I)


QLD_FEMALE_FOUNDERS_LANDING = '/grants-and-programs/female-founders-coinvestment-fund-qld'
QLD_FEMALE_FOUNDERS_APPLICATION = '/grants-and-programs/female-founders-co-investment-fund'
GOOGLE_APAC_LANDING = '/intl/cloud/programs/accelerator/asia-pacific'
GOOGLE_ACCELERATOR_DETAIL = re.compile(r'/(?:intl/cloud/)?programs/accelerator/([a-z]+(?:-[a-z]+)*)/?')



INDIA_SCHEMES_LANDING = '/content/sih/en/startup-scheme.html'
# Observed chrome and lookup pages, not an allowlist of valid grant routes.
INDIA_SCHEMES_NAVIGATION = frozenset({
    '/content/sih/en/logo-form.html',
    '/content/sih/en/newsletters.html',
    '/content/sih/en/about_us/faqs.html',
    '/content/sih/en/about_us/contact-us.html',
    '/content/sih/en/bloglist.html',
    '/content/sih/en/startupgov/validate-startup-recognition.html',
    '/content/sih/en/recognition-page.html',
    '/content/sih/en/verify-dpiit-recognition-mapping.html',
    '/content/sih/en/edit-your-expired-application.html',
    '/content/sih/en/search.html',
    '/digital-map/maps',
})
INDIA_SCHEMES_SECTION_JUMPS = frozenset({
    'startup patent application & ipr application', 'b. benefits', 'c. eligibility',
    'e. process after applying',
})


STARTMATE_OFFERINGS_NETLOCS = ('www.startmate.com', 'www.startmate.com:443')
STARTMATE_OFFERINGS_NAVIGATION = frozenset({'/audience/founders', '/refer'})


def in_program_source_scope(source_id, source_url, label, target):
    source = urlsplit(source_url)
    # These links choose an audience or refer a founder, not an offering.
    # Keep all raw observations and leave new offering paths eligible.
    if (source_id == 'startmate-offerings' and source.scheme == 'https'
            and source.netloc.lower() in STARTMATE_OFFERINGS_NETLOCS
            and source.path.rstrip('/') == '/offerings'
            and target.netloc.lower() in STARTMATE_OFFERINGS_NETLOCS
            and target.path.rstrip('/') in STARTMATE_OFFERINGS_NAVIGATION):
        return False
    # These saved same-site links navigate the portal or the current page.
    # Preserve linked scheme documents, application leads and raw provenance.
    if (source_id == 'india-schemes' and source.hostname == 'www.startupindia.gov.in'
            and source.path.rstrip('/') == INDIA_SCHEMES_LANDING
            and target.hostname == source.hostname):
        path = target.path.rstrip('/')
        section_jump = (path == INDIA_SCHEMES_LANDING and target.fragment
                        and label.casefold() in INDIA_SCHEMES_SECTION_JUMPS)
        if path in INDIA_SCHEMES_NAVIGATION or section_jump:
            return False
    # Keep same-site regional accelerator details, not the navigation back to
    # the global index, cross-product tabs or translated copies of this list.
    if (source_id == 'google-apac' and source.hostname == 'startup.google.com'
            and source.path.rstrip('/') == GOOGLE_APAC_LANDING):
        detail = GOOGLE_ACCELERATOR_DETAIL.fullmatch(target.path)
        return (target.netloc.lower() in ('startup.google.com', 'startup.google.com:443')
                and detail is not None and detail[1] != 'asia-pacific')
    # Preserve the saved application handoff to the named QLD fund, not
    # unrelated portal and registration navigation on its federal listing.
    if (source_id == 'qld-female-founders' and source.hostname == 'business.gov.au'
            and source.path.rstrip('/') == QLD_FEMALE_FOUNDERS_LANDING):
        return (target.netloc.lower() in ('innovation.qld.gov.au', 'innovation.qld.gov.au:443')
                and target.path.rstrip('/') == QLD_FEMALE_FOUNDERS_APPLICATION)
    # This WA landing page is one grant, not a registry. Its rotating site
    # recommendations and breadcrumb context are saved as raw observations,
    # but should not be listed as discoveries for the named grant.
    if source_id != 'wa-carbon-innovation-grants-r3':
        return True
    if source.hostname != 'www.wa.gov.au' or source.path.rstrip('/') != WA_CARBON_LANDING:
        return True
    return target.hostname == source.hostname and bool(
        WA_CARBON_IDENTITY.search(label) or WA_CARBON_IDENTITY.search(target.path.rsplit('/', 1)[-1])
    )


def crawl_program_directories(registry,args,transport,progress=None):
    sources=registry['sources']
    seed_catalogue={'opportunities':[{'id':s['id'],'name':s['name'],'url':s['url'],'extra':[]} for s in sources], 'partnerLeads':[]}
    result=crawl_sites(seed_catalogue,args,transport,progress=progress); result['mode']='programs'; candidates=[]; seen=set()
    scopes={s['id']:s['scope'] for s in sources}
    for row in result['results']:
        for page in row['pages']:
            if page['status']!='ok': continue
            for link in page.get('links',[]):
                label=link.get('text','').strip(); context=link.get('context','').strip(); url=link.get('url','')
                parsed=urlsplit(url)
                if not label or not parsed.hostname or parsed.scheme!='https' or parsed.username or parsed.password: continue
                if not in_program_source_scope(row['id'],page['final_url'],label,parsed): continue
                if not PROGRAM_WORDS.search(' '.join((label,context,parsed.path))): continue
                if label.casefold() in ('learn more','apply now','apply','read more','find out more','programs','programmes','home'): continue
                # One programme can be listed by several directories or pages.
                # Deduplicate repeated links, not their distinct source evidence.
                key=(row['id'],page['final_url'],url.split('#',1)[0],label.casefold())
                if key in seen: continue
                seen.add(key)
                candidates.append({'label':label[:200],'program_url':url,'context':context[:500],
                                   'source_id':row['id'],'source_name':row['name'],'source_url':page['final_url'],
                                   'source_scope':scopes.get(row['id'],''),'checked_at':page['checked_at'],
                                   'review_required':True})
    result['candidates']=candidates[:1000]
    result['coverage']=program_candidate_coverage(result['results'],candidates,1000)
    result['warning']='Links are unreviewed source observations, not unique programmes. Source scope is directory context, not applicant eligibility. Programme identity, intake and relationships require review.'
    return result

def program_candidate_coverage(results, candidates, cap):
    """Keep fetch failures and bounded source observations visible in review output."""
    returned=candidates[:cap]
    def counts(observed, retained):
        return {'observed_candidates':len(observed), 'returned_candidates':len(retained),
                'omitted_candidates':len(observed)-len(retained), 'truncated':len(observed)>len(retained)}
    sources=[]; fetched_pages={}; page_observations=0
    for row in results:
        observed=[c for c in candidates if c['source_id']==row['id']]
        retained=[c for c in returned if c['source_id']==row['id']]
        fetched=page_fetch_coverage([row],retained)
        pages=row.get('pages',[]); new_fetches=0; page_observations+=len(pages)
        for page in pages:
            # crawl_sites caches by the original request URL, including failures.
            if page['url'] not in fetched_pages:
                fetched_pages[page['url']]=page; new_fetches+=1
        sources.append({'source_id':row['id'], 'source_name':row['name'], 'source_url':row['url'],
                        'fetch_status':fetched['fetch_status'], 'page_observations':len(pages),
                        'successful_page_observations':fetched['pages_succeeded'],
                        'failed_page_observations':fetched['pages_skipped_or_failed'],
                        'new_fetch_attempts':new_fetches, 'reused_page_observations':len(pages)-new_fetches,
                        **counts(observed,retained)})
    coverage=page_fetch_coverage([{'pages':list(fetched_pages.values())}],returned)
    return {**coverage, 'sources_attempted':len(results), 'page_observations':page_observations,
            'reused_page_observations':page_observations-len(fetched_pages),
            **counts(candidates,returned), 'candidate_limit':cap, 'sources':sources,
            'note':'Fetch counts cover unique requested URLs, not HTTP exchanges across redirects. Source page observations can reuse cached successes or failures. Candidate counts are source observations, not unique programmes or verified facts. Successful pages without matches may need parser review; failed pages remain unknown. Unattempted pages are excluded.'}

def directory_coverage(results, candidates, notes, cap):
    """Describe observed source coverage; counts are not estimates of the full ecosystem."""
    rows=[]
    for result in results:
        pages=result.get('pages',[])
        selected=[c for c in candidates if c.get('source_name') == result.get('name')]
        source_urls={p.get('final_url') for p in pages}
        issues=[n.get('message','') for n in notes if n.get('source_url') in source_urls]
        pages_ok=sum(p.get('status')=='ok' for p in pages)
        rows.append({'source':result.get('name'),
                     'status':'ok' if pages_ok else ('failed' if pages else 'not_attempted'),
                     'pages_ok':pages_ok,
                     'pages_skipped_or_failed':sum(p.get('status')!='ok' for p in pages),
                     'observed_candidates':len(selected),
                     'exact_existing_names':sum(bool(c.get('existing_lead_exact')) for c in selected),
                     'unmatched_names':sum(not c.get('existing_lead_exact') for c in selected),
                     'notes':issues})
    return {'sources':rows, 'observed_candidates':len(candidates),
            'returned_candidates':min(len(candidates),cap), 'truncated':len(candidates)>cap,
            'warning':'Counts cover extracted rows only; exact names are not verified identities and missed or inaccessible pages are unknown.'}

def crawl_partner_directories(registry,catalogue,args,transport,progress=None):
    """Extract unverified organisations from a curated provider directory table."""
    sources=registry['sources']
    seed_catalogue={'opportunities':[{'id':s['id'],'name':s['name'],'url':s['url'],'extra':[]} for s in sources], 'partnerLeads':[]}
    result=crawl_sites(seed_catalogue,args,transport,progress=progress); result['mode']='partners'
    sources_by_id={s['id']:s for s in sources}; existing={name.casefold() for name in catalogue['partnerLeads']}
    candidates=[]; seen=set(); notes=[]
    for row in result['results']:
        source=sources_by_id[row['id']]
        accepted={value.casefold() for value in source.get('accepted_types',[])}
        for page in row['pages']:
            if page['status']!='ok': continue
            matched=False
            source_format=source.get('format','table')
            if source_format in ('heading_section','context_links','self_report'):
                found=[]
                if source_format=='heading_section':
                    active=False
                    for heading in page.get('headings',[]):
                        level=heading.get('level','')
                        if level==source['section_level']:
                            active=heading.get('text','').strip().casefold()==source['section_title'].casefold()
                            if active: matched=True
                        elif active and level==source['entry_level']:
                            found.append((heading.get('text','').strip(),''))
                elif source_format=='context_links':
                    for link in page.get('links',[]):
                        if source['context_phrase'].casefold() in link.get('context','').casefold():
                            matched=True; found.append((link.get('text','').strip(),link.get('url','')))
                else:
                    observed=' '.join([page.get('title','')]+[h.get('text','') for h in page.get('headings',[])]+page.get('signals',[]))
                    if source['claim_phrase'].casefold() in observed.casefold():
                        matched=True; found.append((source['claim_name'],''))
                for name,website in found:
                    key=(page['final_url'],name.casefold())
                    if not name or key in seen: continue
                    parts=urlsplit(website)
                    if website and (parts.scheme!='https' or not parts.hostname or parts.username or parts.password): website=''
                    seen.add(key)
                    candidates.append({'name':name,'reported_type':source['reported_type'],'provider':source['provider'],
                                       'source_name':row['name'],'source_url':page['final_url'],
                                       'source_scope':source['scope'],'checked_at':page['checked_at'],
                                       'website_candidate':website,'existing_lead_exact':name.casefold() in existing,
                                       'review_required':True})
                if not matched: notes.append({'source_url':page['final_url'],'message':'No matching source section or claim found; review the page structure or status.'})
                continue
            for table in page.get('tables',[]):
                rows=table['rows']
                if not rows: continue
                headers=[cell['text'].casefold() for cell in rows[0]]
                try:
                    name_index=headers.index(source['name_column'].casefold())
                    type_index=headers.index(source['type_column'].casefold()) if source.get('type_column') else None
                except ValueError: continue
                matched=True
                for cells in rows[1:]:
                    if name_index>=len(cells) or (type_index is not None and type_index>=len(cells)): continue
                    name=cells[name_index]['text'].strip(); reported_type=cells[type_index]['text'].strip() if type_index is not None else source.get('default_type','')
                    if not name or not any(part.strip().casefold() in accepted for part in reported_type.split(',')): continue
                    key=(page['final_url'],name.casefold())
                    if key in seen: continue
                    seen.add(key)
                    website=''
                    for link in cells[name_index]['links']:
                        parts=urlsplit(link)
                        if parts.scheme=='https' and parts.hostname and not parts.username and not parts.password:
                            website=link; break
                    candidates.append({'name':name,'reported_type':reported_type,'provider':source['provider'],
                                       'source_name':row['name'],'source_url':page['final_url'],
                                       'source_scope':source['scope'],'checked_at':page['checked_at'],
                                       'website_candidate':website,'existing_lead_exact':name.casefold() in existing,
                                       'review_required':True})
            if not matched: notes.append({'source_url':page['final_url'],'message':'No matching partner table found; the page structure may have changed or require JavaScript.'})
    result['coverage'] = directory_coverage(result['results'], candidates, notes, 2000)
    result['candidates']=candidates[:2000]; result['notes']=notes
    result['warning']='Directory rows and website links are unverified leads. Confirm identity and the provider relationship before publishing; a name match is not identity verification.'
    return result

def process_text_captures(captures):
    """Extract candidate evidence from user-provided text excerpts, without fetching."""
    if not isinstance(captures,dict) or not isinstance(captures.get('documents'),list):
        raise CrawlError('Capture file must contain a documents array')
    rows=[]
    for doc in captures['documents'][:100]:
        if not isinstance(doc,dict): raise CrawlError('Capture document must be an object')
        url=str(doc.get('url','')); parsed=urlsplit(url); body=doc.get('text','')
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or not isinstance(body,str):
            raise CrawlError('Capture requires an HTTPS URL and text')
        if len(body)>250_000: raise CrawlError('Capture text exceeds size limit')
        raw_lines=body.splitlines()
        labelled=[line for line in raw_lines if re.match(r'^L\d+:',line)]
        parts=labelled or raw_lines
        headcount = extract_headcount_mentions(parts, url)
        rows.append({'name':str(doc.get('name',''))[:200],'url':url,'status':'provided_text',
                     'acquisition':str(doc.get('acquisition','provided excerpt'))[:120],
                     'captured_at':str(doc.get('captured_at',''))[:80],
                     'coverage':'partial excerpt','evidence':extract_evidence(parts,url),'amount_mentions':extract_amount_mentions(parts,url),
                     **({'headcount_mentions': headcount} if headcount else {})})
    return {'version':1,'mode':'captures','generated_at':utc_now(),'results':rows,
            'warning':'Provided text excerpts were processed locally; they are not direct crawler fetches or complete page snapshots.'}

def write_program_review_csv(path,data):
    fields=['label','program_url','context','source_name','source_url','source_scope','source_id','checked_at','approved']
    with path.open('w',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader()
        for candidate in data['candidates']:
            writer.writerow({key:csv_safe(candidate.get(key,'')) for key in fields})

def write_partner_directory_review_csv(path,data):
    fields=['name','reported_type','provider','source_name','source_url','source_scope','checked_at','website_candidate','existing_lead_exact','approved']
    with path.open('w',newline='',encoding='utf-8') as handle:
        writer=csv.DictWriter(handle,fieldnames=fields); writer.writeheader()
        for candidate in data['candidates']:
            writer.writerow({key:csv_safe(candidate.get(key,'')) for key in fields})

def wikidata_api_url(params):
    return API+'?'+urlencode({**params,'format':'json','maxlag':'5'})

def api_json(transport,params):
    url=wikidata_api_url(params)
    status,_,body,_=transport.request(url,'www.wikidata.org',accept='application/json')
    if status!=200: raise CrawlError(f'Wikidata HTTP {status}')
    try: data=json.loads(body)
    except ValueError as exc: raise CrawlError('invalid Wikidata JSON') from exc
    if not isinstance(data,dict): raise CrawlError('invalid Wikidata response object')
    if 'error' in data:
        error=data['error']; code=error.get('code','unknown') if isinstance(error,dict) else 'unknown'
        raise CrawlError('Wikidata API: '+str(code)[:200])
    if data.get('success')==0: raise CrawlError('Wikidata API reported success=0')
    return data

def claim_values(entity,prop):
    claims=entity.get('claims')
    # The legacy Action API can serialize an empty map as an empty array.
    if claims==[]: claims={}
    if not isinstance(claims,dict): raise CrawlError('Wikidata claims are absent or invalid')
    statements=claims.get(prop,[])
    if not isinstance(statements,list): raise CrawlError(f'Invalid Wikidata statements for {prop}')
    output=[]
    for item in statements[:8]:
        if not isinstance(item,dict): raise CrawlError(f'Invalid Wikidata statement for {prop}')
        if item.get('rank')=='deprecated': continue
        snak=item.get('mainsnak')
        if not isinstance(snak,dict): raise CrawlError(f'Invalid Wikidata mainsnak for {prop}')
        if snak.get('snaktype') in ('somevalue','novalue'): continue
        datavalue=snak.get('datavalue')
        if not isinstance(datavalue,dict) or 'value' not in datavalue or datavalue['value'] is None:
            raise CrawlError(f'Invalid Wikidata datavalue for {prop}')
        value=datavalue['value']
        if isinstance(value,dict): value=value.get('id') or value.get('time') or value.get('text') or value.get('amount')
        if isinstance(value,bool) or not isinstance(value,(str,int,float)):
            raise CrawlError(f'Invalid Wikidata selected value for {prop}')
        if value not in output: output.append(value)
    return output

def load_directory_leads(path):
    """Read discovery candidates, retaining their supplied directory provenance."""
    required={'name','reported_type','provider','source_url','source_scope','checked_at'}
    with path.open(newline='',encoding='utf-8-sig') as handle:
        reader=csv.DictReader(handle)
        if not required.issubset(set(reader.fieldnames or [])): raise CrawlError('Directory lead CSV is missing required columns')
        leads=[]
        for row in reader:
            if len(leads)>=2000: raise CrawlError('Directory lead CSV exceeds 2000 rows')
            def value(key):
                raw=(row.get(key) or '').strip()
                if raw.startswith("'") and csv_safe(raw[1:])==raw: raw=raw[1:]
                return raw[:500]
            name=value('name'); source=value('source_url'); parts=urlsplit(source)
            if not name or parts.scheme!='https' or not parts.hostname or parts.username or parts.password:
                raise CrawlError('Directory lead requires a name and HTTPS source URL')
            leads.append({'name':name,'directory_source':{'provider':value('provider'),'reported_type':value('reported_type'),
                          'url':source,'scope':value('source_scope'),'checked_at':value('checked_at')}})
    return leads

def discover(catalogue,args,transport):
    leads=load_directory_leads(args.leads) if getattr(args,'leads',None) else [{'name':name} for name in catalogue['partnerLeads']]
    if args.partner: leads=[lead for lead in leads if args.partner.lower() in lead['name'].lower()]
    if args.limit: leads=leads[:args.limit]
    rows=[]; qids=[]
    for lead in leads:
        name=lead['name']; provenance={'directory_source':lead['directory_source']} if 'directory_source' in lead else {}
        try:
            data=api_json(transport,{'action':'wbsearchentities','search':name,'language':'en','limit':str(args.candidates)})
            candidates=[]
            for item in data.get('search',[]):
                qid=item.get('id','')
                if not re.fullmatch(r'Q[1-9]\d*',qid): continue
                label=item.get('label',''); score=round(difflib.SequenceMatcher(None,name.casefold(),label.casefold()).ratio(),3)
                candidates.append({'qid':qid,'label':label,'description':item.get('description',''),'name_similarity':score,'source':f'https://www.wikidata.org/wiki/{qid}'})
                if qid not in qids: qids.append(qid)
            rows.append({'partner':name,'status':'candidates' if candidates else 'no_matches','candidates':candidates,**provenance})
        except CrawlError as exc: rows.append({'partner':name,'status':'failed','reason':str(exc),'candidates':[],**provenance})
        print(f'[{len(rows)}/{len(leads)}] {name}: {rows[-1]["status"]}',file=sys.stderr)
    metadata={}; operations={'attempted':0,'succeeded':0,'failed':0}
    def collect_batch(ids):
        params={'action':'wbgetentities','ids':'|'.join(ids),'props':'claims','languages':'en'}
        provenance={'source':wikidata_api_url(params),'checked_at':utc_now()}
        operations['attempted']+=1
        try:
            entities=api_json(transport,params).get('entities')
            if entities==[]: entities={}
            if not isinstance(entities,dict): raise CrawlError('invalid Wikidata entities response')
        except CrawlError as exc:
            operations['failed']+=1
            if len(ids)>1 and 'response exceeds size limit' in str(exc):
                mid=len(ids)//2; collect_batch(ids[:mid]); collect_batch(ids[mid:])
            else:
                for qid in ids:
                    metadata[qid]={'metadata_fetch':{'status':'failed','reason':str(exc),**provenance}}
                print(f'Entity batch unavailable: {exc}',file=sys.stderr)
            return
        operations['succeeded']+=1
        for qid in ids:
            try:
                if qid not in entities: raise CrawlError('Requested Wikidata entity was omitted from the response')
                entity=entities[qid]
                if not isinstance(entity,dict): raise CrawlError('Invalid Wikidata entity object')
                if 'missing' in entity: raise CrawlError('Wikidata entity is missing')
                if entity.get('id',qid)!=qid: raise CrawlError('Wikidata entity ID does not match the requested QID')
                properties={name:values for prop,name in PROPERTIES.items() if (values:=claim_values(entity,prop))}
            except CrawlError as exc:
                metadata[qid]={'metadata_fetch':{'status':'unavailable','reason':str(exc),**provenance}}
            else:
                metadata[qid]={'metadata_fetch':{'status':'ok',**provenance},'properties':properties}
    for start in range(0,len(qids),20): collect_batch(qids[start:start+20])
    for row in rows:
        for candidate in row['candidates']:
            candidate.update(metadata[candidate['qid']])
    succeeded=sum(value['metadata_fetch']['status']=='ok' for value in metadata.values())
    failed=sum(value['metadata_fetch']['status']=='failed' for value in metadata.values())
    references=sum(len(row['candidates']) for row in rows)
    coverage={'fetch_status':('not_attempted' if not qids else 'all_succeeded' if succeeded==len(qids) else 'partial' if succeeded else 'none_succeeded'),
              'entities_requested':len(qids),'entities_succeeded':succeeded,'entities_failed':failed,
              'entities_unavailable':len(qids)-succeeded-failed,'candidate_references':references,
              'reused_candidate_references':references-len(qids),'api_operations':operations,
              'note':'Metadata coverage counts unique QIDs, including valid empty claims. Repeated candidate references reuse the same outcome and provenance. API operations count wbgetentities client calls, including size-limit splits and calls rejected by the transport; they are not HTTP exchange counts. Search outcomes remain in each row status.'}
    return {'version':1,'mode':'discover','generated_at':utc_now(),'warning':'Candidates are unverified; name similarity is not identity or partnership verification. Missing properties after a failed or unavailable metadata fetch are unknown, not evidence of absence.','metadata_coverage':coverage,'results':rows}

def csv_safe(value):
    value=str(value)
    return "'"+value if re.match(r'^\s*[=+\-@]',value) or value.startswith(('\t','\r')) else value

def write_review_csv(path,data):
    with path.open('w',newline='',encoding='utf-8') as handle:
        fields=['partner','qid','label','description','official_website','country_ids','headquarters_ids','inception','founder_ids','industry_ids','logo_file','linkedin_id','name_similarity','source','metadata_status','metadata_checked_at','metadata_source','metadata_reason','directory_provider','directory_type','directory_source','directory_scope','directory_checked_at','approved']
        writer=csv.DictWriter(handle,fieldnames=fields)
        writer.writeheader()
        for row in data['results']:
            for c in row['candidates']:
                sites=c.get('properties',{}).get('official_website',[])
                properties=c.get('properties',{})
                metadata=c.get('metadata_fetch',{})
                directory=row.get('directory_source',{})
                values={'partner':row['partner'],'qid':c['qid'],'label':c['label'],'description':c['description'],
                                 'official_website':sites[0] if sites else '', 'country_ids':' | '.join(map(str,properties.get('country',[]))),
                                 'headquarters_ids':' | '.join(map(str,properties.get('headquarters',[]))),
                                 'inception':' | '.join(map(str,properties.get('inception',[]))),
                                 'founder_ids':' | '.join(map(str,properties.get('founder',[]))),
                                 'industry_ids':' | '.join(map(str,properties.get('industry',[]))),
                                 'logo_file':' | '.join(map(str,properties.get('logo_file',[]))),
                                 'linkedin_id':' | '.join(map(str,properties.get('linkedin_id',[]))),
                                 'name_similarity':c['name_similarity'],'source':c['source'],
                                 'metadata_status':metadata.get('status',''),'metadata_checked_at':metadata.get('checked_at',''),
                                 'metadata_source':metadata.get('source',''),'metadata_reason':metadata.get('reason',''),
                                 'directory_provider':directory.get('provider',''),'directory_type':directory.get('reported_type',''),
                                 'directory_source':directory.get('url',''),'directory_scope':directory.get('scope',''),
                                 'directory_checked_at':directory.get('checked_at',''),'approved':''}
                writer.writerow({key:csv_safe(value) for key,value in values.items()})

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['sites','discover','programs','partners','captures','apply-reviewed','logos','partner-candidates','profiles','company-profiles','portraits','news'])
    p.add_argument('--limit',type=int,default=0,help='Maximum records (0 = all)')
    p.add_argument('--delay',type=float,default=1.0,help='Minimum seconds between requests to one host (at least 1)')
    p.add_argument('--follow',type=int,default=2,help='Same-host related pages per starting page, 0–5')
    p.add_argument('--only',action='append',default=[],help='Only this catalogue or source id; repeatable')
    p.add_argument('--partner',help='Case-insensitive partner-name filter for discovery or profile crawling')
    p.add_argument('--leads',type=Path,help='With discover, search names from a partner-directory review CSV')
    p.add_argument('--candidates',type=int,default=5,help='Wikidata candidates per partner, 1–10')
    p.add_argument('--approved',type=Path,help='Reviewed CSV: include rows with approved=yes as site seeds')
    p.add_argument('--partners-only',action='store_true',help='With --approved, crawl only approved partner websites')
    p.add_argument('--logo-limit',type=int,default=2,help='Maximum same-host image candidates to capture per page (0–5)')
    p.add_argument('--stage-company-logos',action='store_true',help='Stage company homepage logo bytes in company-profiles (research only)')
    p.add_argument('--snapshot',type=Path,help='Optional sites snapshot to import website descriptions for approved partners')
    p.add_argument('--captures',type=Path,help='JSON file containing provided, attributable text excerpts')
    p.add_argument('--out',type=Path,default=ROOT/'research/crawl',help='Directory for generated snapshots')
    p.add_argument('--coverage-ledger',type=Path,help='Write a per-run collection-coverage ledger (SQLite) to this path for fetch modes; opt-in and offline, a ledger failure never fails the crawl')
    args=p.parse_args(argv)
    require_scoped_launcher(args.approved)
    if args.limit<0 or not 0<=args.follow<=5 or not 1<=args.candidates<=10 or args.delay<0 or not 0<=args.logo_limit<=5: p.error('Invalid limits or delay')
    if args.mode=='apply-reviewed' and not args.approved: p.error('apply-reviewed requires --approved PATH')
    if args.mode=='partner-candidates' and (not args.approved or not args.snapshot): p.error('partner-candidates requires --approved and --snapshot')
    if args.mode=='captures' and not args.captures: p.error('captures requires --captures PATH')
    if args.mode in ('logos','profiles','company-profiles','portraits') and not args.approved: p.error(f'{args.mode} requires --approved PATH')
    if args.leads and args.mode!='discover': p.error('--leads is only valid with discover')
    if args.mode=='partners' and args.approved: p.error('partners uses curated directory seeds, not --approved')
    if args.partners_only and (args.mode not in ('sites','logos') or not args.approved): p.error('--partners-only requires sites or logos --approved PATH')
    if args.stage_company_logos and args.mode!='company-profiles': p.error('--stage-company-logos requires company-profiles')
    if args.mode=='logos': args.partners_only=True
    catalogue=json.loads(CATALOGUE.read_text(encoding='utf-8')); args.out.mkdir(parents=True,exist_ok=True)
    if args.mode=='partner-candidates':
        approved=load_approved_csv(args.approved,set(catalogue['partnerLeads']),require_qid=False)
        reviewed_path=ROOT/'data/partners-reviewed.json'
        reviewed=json.loads(reviewed_path.read_text(encoding='utf-8')) if reviewed_path.exists() else {}
        reporter=_progress.reporter_from_env() if _progress else None
        if reporter is not None: reporter.begin_run(); reporter.mode_started(args.mode)
        data=partner_update_candidates(json.loads(args.snapshot.read_text(encoding='utf-8')),approved,reviewed)
        if reporter is not None: reporter.mode_finished(args.mode,data)
        output=args.out/'partner-update-candidates.json'
        write_json(output,data)
        print(f"Prepared {len(data['candidates'])} unreviewed partner update candidates ({data.get('skipped_unchanged',0)} unchanged since last import): {output}")
        return 0
    if args.mode=='apply-reviewed':
        records=load_approved_csv(args.approved,set(catalogue['partnerLeads']))
        reviewed_path=ROOT/'data/partners-reviewed.json'
        reviewed=json.loads(reviewed_path.read_text(encoding='utf-8')) if reviewed_path.exists() else {}
        site_rows=json.loads(args.snapshot.read_text(encoding='utf-8')).get('results',[]) if args.snapshot else []
        for x in records:
            record={'website':x['url'],'description':x['description'],'source':f'https://www.wikidata.org/wiki/{x["qid"]}','reviewed_at':utc_now()}
            match=next((row for row in site_rows if row.get('id')=='partner:'+x['qid'] and row.get('name')==x['name'] and row.get('url')==x['url']),None)
            page=next((page for page in match.get('pages',[]) if page.get('status')=='ok' and page.get('url')==x['url']),None) if match else None
            if page:
                meta=page.get('metadata',{})
                record['site_description']=(meta.get('description') or meta.get('og:description') or '')[:400]
                record['site_checked_at']=page.get('checked_at','')
                record['site_source']=page.get('final_url',x['url'])
            reviewed[x['name']]=record
        write_json(ROOT/'data/partners-reviewed.json',reviewed)
        print(f'Imported {len(records)} identities ({len(reviewed)} total) into data/partners-reviewed.json. Review the diff before committing.')
        return 0
    if args.mode=='captures':
        data=process_text_captures(json.loads(args.captures.read_text(encoding='utf-8')))
    else:
        transport=Transport(args.delay)
        sampler=_sampler(); source_state=None; state_path=None
        # Issue #538: record per-source outcomes for every fetch mode, not
        # only sites/logos/profiles, so data/crawl-source-state.json holds
        # real state for the whole crawl. 'discover' is excluded: its
        # results are Wikidata lookups with no fetched pages, so recording
        # them would fabricate fetch failures.
        if sampler is not None and args.mode in ('sites','logos','profiles','partners','programs','news','company-profiles','portraits'):
            # Bind both operations to this run's catalogue root, not to
            # the sampler module's import-time checkout.
            state_path=ROOT / sampler.STATE_RELATIVE_PATH
            source_state=sampler.load_state(state_path)
        # Live crawl progress (design 24 Nov 2026): only for the seven
        # workflow modes and only when ATLAS_CRAWL_PROGRESS=1; the reporter
        # never raises, so a reporting failure cannot affect the crawl.
        reporter=_progress.reporter_from_env() if (_progress and args.mode in _progress.WORKFLOW_MODES) else None
        if reporter is not None: reporter.begin_run(); reporter.mode_started(args.mode)
        try:
            if args.mode=='news':
                # Issue #82: compare this run against the previous news
                # snapshot in the out dir before it is overwritten below.
                previous=None
                previous_path=args.out/'latest-news.json'
                if previous_path.exists():
                    try: previous=json.loads(previous_path.read_text(encoding='utf-8'))
                    except (OSError,ValueError): previous=None
                data=crawl_startup_news(json.loads(STARTUP_NEWS_SOURCES.read_text(encoding='utf-8')),args,transport,progress=reporter,startups=json.loads((ROOT/'data/startup-research.json').read_text(encoding='utf-8'))['startups'],previous=previous,source_state=source_state)
            elif args.mode=='profiles': data=crawl_profiles(catalogue,args,transport,source_state=source_state,progress=reporter)
            elif args.mode=='company-profiles': data=crawl_company_profiles(json.loads((ROOT/'data/startup-research.json').read_text(encoding='utf-8'))['startups'],args,transport)
            elif args.mode=='portraits': data=crawl_portraits(args,transport,progress=reporter)
            elif args.mode=='sites': data=crawl_sites(catalogue,args,transport,source_state=source_state)
            elif args.mode=='logos': data=stage_partner_logos(crawl_sites(catalogue,args,transport,source_state=source_state,progress=reporter),args,transport,progress=reporter)
            elif args.mode=='discover': data=discover(catalogue,args,transport)
            elif args.mode=='partners': data=crawl_partner_directories(json.loads(PARTNER_SOURCES.read_text(encoding='utf-8')),catalogue,args,transport,progress=reporter)
            else: data=crawl_program_directories(json.loads(PROGRAM_SOURCES.read_text(encoding='utf-8')),args,transport,progress=reporter)
        except Exception:
            if reporter is not None: reporter.mode_finished(args.mode,status='failed')
            raise
        if reporter is not None: reporter.mode_finished(args.mode,data)
        if sampler is not None and source_state is not None:
            sampler.record_run_outcomes(source_state,data['results'],data.get('candidates',[]))
            sampler.save_state(source_state, state_path)
    if globals().get('__implementation__'): data['implementation']=__implementation__
    path=args.out/f'{args.mode}-{stamp()}.json'; write_json(path,data); write_json(args.out/f'latest-{args.mode}.json',data)
    # Issue #89: opt-in per-run coverage ledger, for exactly the fetch
    # modes whose source_state is recorded above. The catalogue revision
    # is the SHA-1 (40 lowercase hex, as the ledger contract requires)
    # of the canonical JSON of the loaded catalogue — the catalogue the
    # run actually crawled from, whether or not its file bytes were
    # canonical. Advisory only, mirroring the crawl-progress reporter:
    # any failure is a stderr warning, never a failed crawl.
    if getattr(args,'coverage_ledger',None) and args.mode in ('sites','logos','profiles','partners','programs','news','company-profiles','portraits'):
        try:
            ledger_module=_coverage_ledger()
            if ledger_module is None: raise ImportError('crawl_coverage_ledger module unavailable')
            catalogue_revision=hashlib.sha1(json.dumps(catalogue,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')).hexdigest()
            report=ledger_module.record_run_ledger(args.coverage_ledger,mode=args.mode,run_id=f'{args.mode}-{stamp()}',catalogue_revision=catalogue_revision,created_at=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),results=data.get('results',[]))
            print(f"Coverage ledger: {args.coverage_ledger} ({len(report.get('scopes',[]))} scopes)")
        except Exception as exc:
            print(f'Warning: coverage ledger not written to {args.coverage_ledger}: {exc}',file=sys.stderr)
    if args.mode=='profiles': print(f"Prepared {len(data['candidates'])} unreviewed profile leads")
    if args.mode=='profiles' and data.get('run_audit'):
        audit=data['run_audit']['totals']
        print(f"Profile run audit: {audit['source_pages']} source pages ({audit['failed']} failed); "
              f"{audit['discovered']} discovered; {audit['already_known']} already known; "
              f"{audit['ambiguous']} ambiguous; {audit['accepted']} accepted for review; "
              f"{audit['omitted_by_lead_limit']} omitted by lead limit")
    if args.stage_company_logos: print(f"Company homepage logos: {data['coverage']['company_logos']} (research only)")
    if args.mode=='portraits': print(f"Prepared {sum(1 for row in data['candidates'] if row.get('kind')=='portrait')} unreviewed portrait leads")
    if args.mode=='news': print(f"Prepared {len(data['candidates'])} unreviewed news leads")
    if args.mode=='news' and data.get('run_report'):
        report=data['run_report']
        print(f"News run report (vs {report['previous_generated_at'] or 'no previous run'}): "
              f"{report['new_candidate_urls']} new candidate URLs; "
              f"newly discovered: {', '.join(report['newly_discovered']) or 'none'}; "
              f"unchanged: {len(report['unchanged'])}; "
              f"unreachable: {', '.join(report['unreachable']) or 'none'}; "
              f"missing: {', '.join(report['missing']) or 'none'}")
    if args.mode=='discover':
        review=args.out/f'partner-review-{stamp()}.csv'; write_review_csv(review,data); print(f'Review candidates: {review}')
        coverage=data['metadata_coverage']
        print(f"Wikidata metadata coverage: {coverage['fetch_status']}; {coverage['entities_succeeded']}/{coverage['entities_requested']} unique entities retrieved; {coverage['entities_failed']} failed; {coverage['entities_unavailable']} unavailable. {coverage['candidate_references']} candidate references; {coverage['reused_candidate_references']} reused entity outcomes.")
    if args.mode=='programs':
        review=args.out/f'program-review-{stamp()}.csv'; write_program_review_csv(review,data); print(f"Review {len(data['candidates'])} unreviewed programme source observations: {review}")
        coverage=data['coverage']
        print(f"Programme observations: {coverage['observed_candidates']} observed; {coverage['returned_candidates']} returned; {coverage['omitted_candidates']} omitted by the candidate limit.")
    if args.mode=='partners':
        review=args.out/f'partner-directory-review-{stamp()}.csv'; write_partner_directory_review_csv(review,data); print(f"Review {len(data['candidates'])} directory leads: {review}")
        for note in data['notes']: print(f"{note['source_url']}: {note['message']}",file=sys.stderr)
        failed_sources=[row.get('source') or '?' for row in data['coverage'].get('sources',[])
                        if row.get('status')=='failed']
        if failed_sources:
            print('Sources with no successful pages: '+', '.join(failed_sources),file=sys.stderr)
    if args.mode in ('profiles','company-profiles','portraits','news','programs','sites'):
        coverage=data['coverage']
        print(f"Page fetch coverage: {coverage['fetch_status']}; {coverage['pages_succeeded']}/{coverage['pages_attempted']} attempted pages fetched; {coverage['pages_skipped_or_failed']} skipped or failed.")
        # Programmes report per-source observations separately from unique
        # requests. Keep both snapshot schemas intact and adapt only this log.
        status_key, failed_status, name_key = (
            ('fetch_status', 'none_succeeded', 'source_name') if args.mode=='programs'
            else ('status', 'failed', 'source')
        )
        failed_sources=[row.get(name_key) or '?' for row in coverage.get('sources',[])
                        if row.get(status_key)==failed_status]
        if failed_sources:
            print('Sources with no successful pages: '+', '.join(failed_sources),file=sys.stderr)
    print(f'Snapshot: {path}')
    if args.mode=='discover':
        if data['metadata_coverage']['entities_requested'] and not data['metadata_coverage']['entities_succeeded']:
            print('Candidate leads staged; no entity metadata could be retrieved. Inspect the snapshot for reasons.',file=sys.stderr)
            return 1
        success=sum(row['status'] in ('candidates','no_matches') for row in data['results'])
    elif args.mode=='captures': success=len(data['results'])
    else: success=sum(any(p['status']=='ok' for p in row['pages']) for row in data['results'])
    if data['results'] and not success: print('No records could be fetched; inspect the snapshot for reasons.',file=sys.stderr); return 1
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,CrawlError,ValueError) as exc: print(f'Error: {exc}',file=sys.stderr); sys.exit(2)
