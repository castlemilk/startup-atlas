"""Prioritize early financing leads in saved evidence for offline review."""

from collections import defaultdict
from decimal import Decimal
import json
import re
from urllib.parse import urlsplit

try:
    from .company_metadata_evidence import site_url, source_url
    from .plan_company_profiles import digest, read_input, website_host
    from .stage_early_investments import date_observation, fields, load_json, name_key, read_bytes, text
except ImportError:
    from company_metadata_evidence import site_url, source_url
    from plan_company_profiles import digest, read_input, website_host
    from stage_early_investments import date_observation, fields, load_json, name_key, read_bytes, text


EARLY_TERMS = ('pre-seed', 'seed funding', 'seed round', 'early investment')
EARLY = re.compile(r'\b(?:pre[- ]?seed|seed)[ -]+(?:funding|financing|investment|round)\b', re.I)
SERIES = re.compile(r'\bseries\s+[a-h]\b(?![\s—–:-]+(?:products?|models?|editions?)\b)', re.I)
FINANCING_ROUND = re.compile(r'\b(?:financing|funding|investment)\s+round\b', re.I)
NAMED_FUND = r'(?:the\s+)?(?:[\w-]+\s+){1,8}fund'
FUND_AWARD = rf'award(?:ed)?\s+(?:by|from|through)\s+{NAMED_FUND}'
CONTEXT = {
    'grant_or_public_support': re.compile(rf'\b(?:grants?|public support|government awards?|{FUND_AWARD})\b', re.I),
    'commercial_contract': re.compile(r'\bcontracts?\b', re.I),
    'valuation': re.compile(r'\bvaluations?\b', re.I),
    'debt_or_secondary': re.compile(
        r'\b(?:venture debt|secondary (?:share )?(?:sales?|transactions?|transfers?)|tender offer)\b', re.I,
    ),
}
CLAUSE_BREAK = re.compile(
    r'(?<=[.!?;])\s+|\s+(?:and|but)\s+'
    r'(?=(?:(?:also|separately)\s+)*(?:received|won|secured|was awarded)\b)'
    r'|\s+alongside\s+(?=(?:(?![.!?;](?:\s|$)).)*\bgrants?\b)',
    re.I,
)
PROSPECTIVE = re.compile(
    r'\b(?:seeking|(?:plans|expects) to (?:raise|close)|did not raise|no seed funding'
    r'|not yet|yet to (?:raise|close)|only if)\b', re.I,
)
# These words connect an actor or its statement to a round label. Amount and
# currency tokens are used only for proximity and stay in the original excerpt.
CURRENCY = r'(?:aud|usd|eur|gbp|cad|au|us)'
SCALED_TL_AMOUNT = r'[0-9]+ (?:thousand|million|billion) tl'
ROUND_MODIFIERS = (
    r'(?: (?:a|an|the|its|another|new|additional|planned|oversubscribed|at least'
    rf'|about|over|more than|up to|in|of|{CURRENCY}|{SCALED_TL_AMOUNT}'
    rf'|million|billion|thousand|{CURRENCY}?\d+[kmb]?))*'
)
ROUND_ACTION = r'(?:raised|raises|received|receives|secured|secures|closed|closes|completed|completes)'
REPORT_ACTION = r'(?:announced|announces|reported|reports)'
ISSUER_ACTION = re.compile(
    r'(?:launched in [0-9]{4} with|s|(?:(?:has|had|today|recently) )*'
    rf'(?:{ROUND_ACTION}|{REPORT_ACTION}(?: (?:that )?it (?:has |had )?{ROUND_ACTION})?))'
    + ROUND_MODIFIERS
)
ISSUER_APPOSITION = re.compile(
    r',\s+(?:an?|the)\s+(?:[\w-]+\s+){0,6}'
    r'(?:company|start[- ]?up|provider|developer|manufacturer|supplier|firm|spin[- ]?out|leader|platform)'
    r'(?:\s+(?:of|in|for|developing)\s+(?:[\w-]+\s+){0,24}[\w-]+)?\s*,',
    re.I,
)
ISSUER_BOUNDARY = re.compile(
    rf'[,)]\s*(?=(?:(?:has|had|today|recently)\s+)*(?:{ROUND_ACTION}|{REPORT_ACTION})\b)',
    re.I,
)
ISSUER_RELEASE = re.compile(
    r'(?:news )?release (?:says|said|reports|reported)(?: that)?' + ROUND_MODIFIERS
)
# Keep common company suffixes with any condition or question that follows them.
ISSUER_FINANCIAL_BREAK = re.compile(r'(?<=[.!?;])(?<!\b(?:Inc|Ltd)\.)(?<!\bCo\.)\s+', re.I)
ISSUER_FINANCIAL_DATELINE = re.compile(
    r'^(?:[A-Z][A-Z -]{1,40}, ){1,2}[A-Z][a-z]{2,8} [0-9]{1,2}, (?:19|20)[0-9]{2} [—–-] '
)
ISSUER_ROUND_DATELINE = re.compile(
    r'^(?:\[[A-Z][a-z]{2,8} [0-9]{1,2}, (?:19|20)[0-9]{2} [—–-] [A-Z][A-Za-z -]{1,40}\]'
    r'|[A-Z][A-Z -]{1,40}--\(BUSINESS WIRE\)--) '
)
ISSUER_NAME = r"\w[\w &'’.-]{0,119}?"
RAW_ROUND_TERMS = r'(?P<terms>(?: [\w$-]+(?:[.,][\w$-]+)*){1,24})'
NAMED_SERIES_TERMS = ROUND_MODIFIERS + rf' (?P<series>{SERIES.pattern})'
# The coordinated platform descriptor is attested for this issuer in both release versions.
ISSUER_TODAY_REPORT = re.compile(
    rf'(?:(?P<described_issuer>Culture Amp), the People & Culture Platform,|(?P<issuer>{ISSUER_NAME}))'
    rf' announced today (?:that )?it has raised{RAW_ROUND_TERMS}[.!]',
    re.I,
)
ISSUER_ROUND_TERMS = re.compile(
    NAMED_SERIES_TERMS + r'(?: (?:funding round|round(?: of funding)?))?'
)
PRNEWSWIRE_DATELINE = r'(?-i:[A-Z][A-Z -]{1,40}, [A-Z][a-z]{2,8} [0-9]{1,2}, (?:19|20)[0-9]{2}) /PRNewswire/ -- '
RAISE_REPORT = r'announced (?:yesterday )?(?:that )?it has raised'
STATED_AMOUNT_NUMBER = r'[0-9]{1,9}(?:,[0-9]{3}){0,3}(?:\.[0-9]{1,3})?'
RAISE_AMOUNT_NUMBER = rf'{STATED_AMOUNT_NUMBER} (?:million|billion)'
STATED_RAISE_AMOUNT = rf'(?:(?:US|USD|AU|AUD|CA|CAD)?\${RAISE_AMOUNT_NUMBER}|{RAISE_AMOUNT_NUMBER} dollars)'
TRAILING_RAISE_TERMS = rf'(?:a|its|the) (?P<series>{SERIES.pattern}) round of (?P<amount>{STATED_RAISE_AMOUNT})'
NORMALIZED_RAISE_PREFIX = re.compile(rf'{RAISE_REPORT} (?:a|its|the)')
ISSUER_RAISE_REPORT = re.compile(
    rf'(?:{PRNEWSWIRE_DATELINE}HR Tech World: )?(?P<issuer>{ISSUER_NAME}) '
    rf'{RAISE_REPORT} {TRAILING_RAISE_TERMS}'
    r'(?: led by (?![^.!?]*\b(?:if|unless|pending|subject to)\b)'
    r'[A-Z][\w&-]{0,39}(?: [A-Z][\w&-]{0,39}){0,5}| to expand its (?:business|operations))?[.!]',
    re.I,
)
# These attestations bind an issuer article's saved prose to one existing round.
# They apply only to offline review of saved excerpts.
REVIEWED_ISSUER_ARTICLES = {
    'Culture Amp': {
        'url': 'https://www.cultureamp.com/blog/culture-amp-raises-20-million-in-series-c-funding',
        'round_id': 'culture-amp-2017-series-c',
        'stage': 'Series C',
        'round_source': (
            'https://www.prnewswire.com/news-releases/'
            'culture-amp-announces-new-funding-to-empower-companies-everywhere-to-put-culture-first-300474440.html'
        ),
        'opening_sha256': '090c3d4fdaad6b4934d5ebbb1795f72641012dee34a41ff47f1b56d99f97f2da',
        'continuation_sha256': (
            '36ddd0cfff154cbd9d5a886cf356a50436cb9f73a2a811db8fee6adc9cb45ce6',
            '359d1086a19baa50aaad618f55a241afab200e48abeb6b4831409934e55d1e44',
            '3d923a2bd33a7bb96032146950a26a2d4ed5ec8172521d01443c683b747a3d1f',
        ),
    },
    'Diraq': {
        'url': 'https://www.diraq.com/newsdesk/diraq-secures-usd-15-million-in-series-a-2-funding',
        'round_id': 'diraq-2024-series-a-2',
        'stage': 'Series A-2',
        'round_source': (
            'https://www.quantonation.com/news/'
            'diraq-secures-usd-15-million-in-series-a-2-funding-to-advance-fault-tolerant-quantum-computing-development'
        ),
        # #368 moved the same A-2 event to the distributed issuer release. Its
        # company newsroom copy separately supports the earlier, undated Series A.
        'replacement_round_source': (
            'https://www.einpresswire.com/article/688069410/'
            'diraq-secures-usd-15-million-in-series-a-2-funding-to-advance-fault-tolerant-quantum-computing-development'
        ),
        'preceding_round': {
            'id': 'diraq-initial-series-a', 'stage': 'Series A', 'amount': 20000000,
            'currency': 'USD', 'announced_on': None,
        },
        'round_terms': {'amount': 15000000, 'currency': 'USD'},
        'opening_sha256': '6f1a986f99802631840d22ea22340283bdea99c88d3e57a52fe3cf861583f9de',
        'completion_amount': 'USD $15 million',
    },
}
ISSUER_LINKED_FIRST_PERSON = re.compile(
    rf'Yesterday at [\w -]{{1,100}}, (?P<issuer>{ISSUER_NAME}) shared the news that we have raised '
    rf'{TRAILING_RAISE_TERMS} led by [\w& -]{{1,100}}\.',
    re.I,
)
NUMBERED_SERIES = r'series [a-h]-[1-9][0-9]?'
NUMBERED_SERIES_AMOUNT = rf'(?:{STATED_RAISE_AMOUNT}|(?:US|USD|AU|AUD|CA|CAD) \${RAISE_AMOUNT_NUMBER})'
ISSUER_LINKED_COMPLETION = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:{ISSUER_APPOSITION.pattern})? today announced the successful completion of '
    rf'(?:a|its|the) (?P<series>{NUMBERED_SERIES}) capital raise of (?P<amount>{NUMBERED_SERIES_AMOUNT})[.!]',
    re.I,
)
ANNOUNCED_CLOSING = r'(?:announced today|today announced) (?:that )?it has closed'
NORMALIZED_CLOSING_PREFIX = re.compile(rf'(?:(?:has|had|today|recently) )*{ANNOUNCED_CLOSING}\b')
ISSUER_CLOSING_REPORT = re.compile(
    rf'(?:{PRNEWSWIRE_DATELINE})?(?:People Analytics company )?'
    rf'(?P<issuer>{ISSUER_NAME})(?:{ISSUER_APPOSITION.pattern})?'
    rf' {ANNOUNCED_CLOSING}{RAW_ROUND_TERMS}[.!]',
    re.I,
)
QUOTATION_MARK = re.compile(r"""["“”„‟«»‹›‘‛\x60]|(?<!\w)['’]|['’](?!\w)""")
QUOTATION_PAIRS = {('"', '"'), ('“', '”'), ("'", "'"), ('‘', '’'), ('«', '»'), ('‹', '›')}
CLOSING_STATEMENT_BREAK = re.compile(
    rf'(?:{ISSUER_FINANCIAL_BREAK.pattern}|(?<=[.!?]["”\'’»›])\s+)', re.I,
)
CLOSING_DECLARATIVE_END = re.compile(r'[.!]["”\'’»›]?$')
CLOSING_PREFACE_BOUNDARY = re.compile(r'[:?？]|\b(?:asked|quoted|wondered|hypothetical)\b', re.I)
CAPITALIZED_NAME = r'(?-i:[A-Z][\w&-]{0,39}(?: [A-Z][\w&-]{0,39}){0,3})'
BUSINESS_WIRE_RELEASE = re.compile(r'/news/home/([0-9]{14})/en(?:/[^/]+)?/?')
BUSINESS_WIRE_DATELINE = r'(?-i:[A-Z][A-Z -]{1,40}(?:, [A-Z][A-Za-z -]{1,40})?--\(BUSINESS WIRE\)--) ?'
SEED_STAGE = r'(?:pre[- ]?seed|seed)'
SEED_INSTRUMENT = r'(?:(?:funding|financing|investment)(?: round)?|round)'
LATER_SEED_CLOSE = re.compile(rf'(?P<issuer>{ISSUER_NAME}) later closed its (?P<series>seed) round\.', re.I)
SEED_WIRE_LEADER = rf"{CAPITALIZED_NAME}(?: founders['’])?(?: investment consortium)?"
SEED_WIRE_CLOSE = re.compile(
    rf'{BUSINESS_WIRE_DATELINE}(?P<issuer>{ISSUER_NAME})'
    r'(?P<description>, (?:an?|the) (?:[\w-]+ ){0,8}(?:company|start[- ]?up),)?'
    rf' (?:today announced|announced(?: today)?) closing (?:a|its|the) (?P<amount>{STATED_RAISE_AMOUNT}) '
    rf'(?P<series>{SEED_STAGE}) {SEED_INSTRUMENT}'
    rf'(?: (?:co-)?led by (?:the )?{SEED_WIRE_LEADER}(?: and {SEED_WIRE_LEADER})?)?[.!]',
    re.I,
)
SEED_WIRE_CONDITION = re.compile(r'\b(?:if|unless|pending|subject to|provided that|conditional(?:ly)?|assuming)\b', re.I)
SEED_WIRE_INDIRECT_SUBJECT = re.compile(r'\b(?:subsidiar(?:y|ies)|affiliates?|portfolio|parent)\b', re.I)
NOMINAL_CLOSING_REPORT = re.compile(
    rf'(?:(?-i:[A-Z][a-z-]{{1,30}}) employee engagement startup )?(?P<issuer>{ISSUER_NAME}) '
    rf'(?:has )?announced the closing of (?:a|its|the) (?P<amount>{STATED_RAISE_AMOUNT}) '
    rf'(?P<series>{SERIES.pattern}) (?:funding )?round'
    rf'(?:, led by (?![^.!?]*\b(?:if|unless|pending|subject to)\b)(?:existing investors? )?{CAPITALIZED_NAME}'
    rf'(?: with participation from {CAPITALIZED_NAME}(?:, {CAPITALIZED_NAME}){{0,4}}'
    rf'(?:,? and {CAPITALIZED_NAME})?)?)?[.!]',
    re.I,
)
WIRE_SERIES_FUNDING = rf'(?P<terms>(?: [\w$-]+(?:[.,][\w$-]+)*){{0,24}} {SERIES.pattern} funding(?: round)?)'
WIRE_ACTIONS = r'close|raise|secure'
# Keep the customer list inside the named issuer's relative clause.
ISSUER_CUSTOMER_REPORT = re.compile(
    rf'(?:{PRNEWSWIRE_DATELINE})?'
    rf'(?:People Analytics company )?(?P<issuer>{ISSUER_NAME}), which counts {CAPITALIZED_NAME}'
    rf'(?:, {CAPITALIZED_NAME}){{0,6}}(?:,? and {CAPITALIZED_NAME})? among (?:its customers|the companies using its platform),'
    rf' (?:today )?announced (?:that )?it has (?P<action>{WIRE_ACTIONS})d{WIRE_SERIES_FUNDING}[.!]',
    re.I,
)
# The headline already qualifies through legacy matching. Use this form only to bind a correction.
ISSUER_FUNDING_HEADLINE = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) secures{WIRE_SERIES_FUNDING}(?: to grow culture-first companies)?[.!]',
    re.I,
)
ISSUER_WIRE_TERMS = re.compile(
    r'(?!.*\bplanned\b)' + NAMED_SERIES_TERMS + r' funding(?: round)?'
)
ISSUER_FIRST_PERSON_REPORT = re.compile(
    r'(?:It is with this success that )?I am proud to announce our(?: latest)?'
    rf'(?P<terms>(?: [\w$-]+(?:[.,][\w$-]+)*){{0,24}} {SERIES.pattern} funding round)[.!]',
    re.I,
)
CORRECTION_DETERMINERS = r'a|an|any|the|that'
CORRECTION_SERIES = rf'(?P<series>{SERIES.pattern})(?: (?:funding(?: round)?|round(?: of funding)?))?'
NOMINAL_CORRECTION_TERMS = (
    rf'(?:(?P<leading_amount>{STATED_RAISE_AMOUNT}) )?{CORRECTION_SERIES}'
    rf'(?: of (?P<trailing_amount>{STATED_RAISE_AMOUNT}))?'
)
NOMINAL_CLOSING_CORRECTION = re.compile(
    rf'(?:Correction: )?(?P<issuer>{ISSUER_NAME}) '
    r"(?:(?:actually )?(?:did not|didn['’]t) (?:(?:actually|in fact) )?(?:close|announce the closing of)"
    r"|(?:ha[sd] not|ha[sd]n['’]t|never) (?:(?:actually|yet) )?(?:closed|announced the closing of)) "
    rf'(?:the funding|(?:(?:{CORRECTION_DETERMINERS}|its) )?{NOMINAL_CORRECTION_TERMS})[.!]',
    re.I,
)
NOMINAL_POSSESSIVE_CLOSING_CORRECTION = re.compile(
    rf"(?:Correction: )?(?P<issuer>{ISSUER_NAME})['’]s {NOMINAL_CORRECTION_TERMS} "
    r"(?:did not|didn['’]t) close[.!]",
    re.I,
)
SEED_CORRECTION_TERMS = (
    rf'(?:(?P<leading_amount>{STATED_RAISE_AMOUNT}) )?(?P<series>{SEED_STAGE})(?: {SEED_INSTRUMENT})?'
    rf'(?: of (?P<trailing_amount>{STATED_RAISE_AMOUNT}))?'
)
SEED_CLOSE_DENIAL = (
    r"(?:(?:did not|didn['’]t) (?:later )?close|(?:has not|hasn['’]t) (?:yet )?closed"
    r"|(?:was (?:not(?: yet)?|never)|wasn['’]t) closed)(?: yet)?"
)
SEED_POSSESSIVE_CLOSE_CORRECTION = re.compile(
    rf"(?:Correction: )?(?P<issuer>{ISSUER_NAME})['’]s {SEED_CORRECTION_TERMS} "
    rf'{SEED_CLOSE_DENIAL}[.!]',
    re.I,
)
SEED_CLOSE_CORRECTIONS = (
    re.compile(
        rf'(?:Correction: )?(?P<issuer>{ISSUER_NAME}) '
        r"(?:(?:actually )?(?:did not|didn['’]t) (?:(?:actually|in fact) )?"
        r"(?:close|raise|announce (?:the closing of|closing))"
        r"|(?:ha[sd] not|ha[sd]n['’]t|never) (?:(?:actually|yet) )?"
        r"(?:closed|raised|announced (?:the closing of|closing))) "
        rf'(?:the funding|(?:(?:{CORRECTION_DETERMINERS}|its) )?{SEED_CORRECTION_TERMS})(?: yet)?[.!]',
        re.I,
    ),
    SEED_POSSESSIVE_CLOSE_CORRECTION,
)
LATER_SEED_CLOSE_CORRECTIONS = (
    re.compile(
        rf'(?:Correction: )?(?P<issuer>{ISSUER_NAME}) '
        r"(?:(?:did not|didn['’]t) (?:(?:actually|in fact) )?(?:later )?close"
        r"|(?:ha[sd] not|ha[sd]n['’]t|never) (?:(?:actually|yet) )?closed) "
        rf'(?:(?:{CORRECTION_DETERMINERS}|its) )?{SEED_CORRECTION_TERMS}(?: yet)?[.!]',
        re.I,
    ),
    SEED_POSSESSIVE_CLOSE_CORRECTION,
)
SEED_DEFINITE_CORRECTION = re.compile(
    rf'Correction: the (?P<amount>{STATED_RAISE_AMOUNT}) (?P<series>{SEED_STAGE}) {SEED_INSTRUMENT} '
    rf'{SEED_CLOSE_DENIAL}[.!]',
    re.I,
)
NUMBERED_CORRECTION_TERMS = (
    rf'(?:(?P<leading_amount>{NUMBERED_SERIES_AMOUNT}) )?(?P<series>{NUMBERED_SERIES})'
    rf'(?: (?:capital raise|funding(?: round)?|round))?(?: of (?P<trailing_amount>{NUMBERED_SERIES_AMOUNT}))?'
)
NUMBERED_COMPLETION_CORRECTIONS = (
    re.compile(
        rf'(?:Correction: )?(?P<issuer>{ISSUER_NAME}) '
        r"(?:(?:actually )?(?:did not|didn['’]t) (?:(?:actually|in fact) )?"
        r"(?:(?:successfully )?complete|close|announce the successful completion of)"
        r"|(?:ha[sd] not|ha[sd]n['’]t|never) (?:(?:actually|yet) )?"
        r"(?:completed|closed|announced the successful completion of)) "
        rf'(?:the funding|(?:(?:{CORRECTION_DETERMINERS}|its) )?{NUMBERED_CORRECTION_TERMS})[.!]',
        re.I,
    ),
    re.compile(
        rf"(?:Correction: )?(?P<issuer>{ISSUER_NAME})['’]s {NUMBERED_CORRECTION_TERMS} "
        r"(?:(?:did not|didn['’]t) (?:complete|close)|(?:has not|hasn['’]t) (?:yet )?closed)[.!]",
        re.I,
    ),
)
ISSUER_ROUND_CORRECTION = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) '
    rf'(?:did not (?P<simple_action>{WIRE_ACTIONS})|didn[\'’]t (?P<contracted_close>close)'
    rf'|has not (?:actually )?(?P<perfect_action>{WIRE_ACTIONS})d) '
    rf'(?:(?:(?:{CORRECTION_DETERMINERS}|its) )?{CORRECTION_SERIES}|the funding)[.!]',
    re.I,
)
ISSUER_REPEATED_CLOSE_DENIAL = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) (?:did not close|didn[\'’]t close|has not (?:actually )?closed)'
    rf'{RAW_ROUND_TERMS}[.!]',
    re.I,
)
QUANTIFIED_RAISE_DENIAL_TERMS = (
    rf'(?:{TRAILING_RAISE_TERMS}|(?:(?:a|its|the) )?(?P<leading_amount>{STATED_RAISE_AMOUNT}) '
    rf'(?:in )?(?:(?:a|its|the) )?(?P<leading_series>{SERIES.pattern}) (?:funding(?: round)?|round))[.!]'
)
ISSUER_QUANTIFIED_RAISE_DENIAL = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) (?:(?:did not|didn[\'’]t) raise|has not (?:actually )?raised) '
    + QUANTIFIED_RAISE_DENIAL_TERMS,
    re.I,
)
ISSUER_QUANTIFIED_FIRST_PERSON_DENIAL = re.compile(
    r"(?:I misspoke: )?we (?:(?:did not|didn['’]t) (?:actually )?raise"
    r"|(?:have not|haven['’]t) (?:actually )?raised) " + QUANTIFIED_RAISE_DENIAL_TERMS,
    re.I,
)
ISSUER_CONTRACTED_RAISE_DENIAL = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) didn[\'’]t (?:actually )?raise '
    rf'(?:(?:(?:{CORRECTION_DETERMINERS}|its) )?{CORRECTION_SERIES}|the funding)[.!]',
    re.I,
)
ISSUER_FIRST_PERSON_CORRECTION = re.compile(
    r"(?:I misspoke: )?we (?:(?:did not|didn['’]t) (?:actually )?raise"
    r"|(?:have not|haven['’]t) (?:actually )?raised) "
    rf'(?:(?:(?:{CORRECTION_DETERMINERS}|our) )?{CORRECTION_SERIES}|the funding)[.!]',
    re.I,
)
ADJACENT_RAISE_DENIAL = re.compile(
    rf"^(?P<subject>(?:I misspoke: )?{ISSUER_NAME}) "
    r"(?:(?P<before>did not|didn['’]t) actually|actually (?P<after>did not|didn['’]t)) (?=raise )",
    re.I,
)
ISSUER_ARR = (
    r'(?:reach(?:es|ed)|surpass(?:es|ed)) (?:over |more than )?'
    r'(?:US)?\$[0-9]+(?:\.[0-9]+)?(?: ?(?:million|billion|[mb]))? in '
    r'(?:annual recurring revenue(?: \(ARR\))?|ARR)'
)
ISSUER_STRATEGIC_INVESTMENT = (
    r'(?:receiv(?:es|ed)|secur(?:es|ed)) (?:a )?strategic investment from '
    r'(?!\b(?:a|an|another|its|our|their) )'
    r'(?!.*\b(?:for|to|into|on behalf of|if|unless|pending|subject to|provided that)\b)'
    r'(?-i:[A-Z][\w&-]*(?: [A-Z][\w&-]*){0,7})'
)
ISSUER_FINANCIAL_CONTEXT = re.compile(
    r"(?P<issuer>[\w &'’.-]{1,120}?) (?:(?:(?-i:today) )?announced (?:that )?it has )?"
    rf'(?:(?P<arr>{ISSUER_ARR})(?: and (?P<paired>{ISSUER_STRATEGIC_INVESTMENT}))?'
    rf'|(?P<investment>{ISSUER_STRATEGIC_INVESTMENT}))[.!]?',
    re.I,
)
AMOUNT = rf'(?:(?:{CURRENCY}|a) ?)?\d+(?: \d+){{0,3}}(?: ?(?:[kmb]|thousand|million|billion))?'
NORMALIZED_TRAILING_AMOUNT = re.compile(rf'round of {AMOUNT}\b')
COMMERCE = r'(?:washington d c )?(?:the )?(?:u s )?(?:department of )?commerce'
CHIPS_INTENT_FRAME = re.compile(
    rf'{COMMERCE} (?:today )?(?:signed|announced (?:today )?the signing of) '
    rf'(?:\d{{1,2}} )?letters? of intent(?: to provide {AMOUNT} in federal incentives)? under the chips and science act'
)
CHIPS_PLANNED_RECIPIENT = re.compile(
    rf'(?P<recipient>[\w ]{{1,120}}) will receive (?:up to )?{AMOUNT} in planned funding(?: to [\w ]+)?'
)
CHIPS_SIGNED_RECIPIENT = re.compile(
    rf'{COMMERCE} (?:signed|announced (?:today )?the signing of) a final award of up to {AMOUNT} '
    r'to (?P<recipient>[\w ]{1,120}) under the chips and science act'
)
# Keep these dotted US references attached until the question check.
CHIPS_STATEMENT_BREAK = re.compile(
    r'(?<=[.!?;])(?!(?<=\bU\.S\.)\s+(?:department\s+of\s+commerce|production\s+of\s+its)\b)\s+',
    re.I,
)
CHIPS_ISSUER_APPOSITION = re.compile(
    r'^(?P<subject>[^,]{1,140}),\s+(?:an?|the)\s+(?:[\w-]+\s+){0,6}pioneer\s*,\s*', re.I,
)
CHIPS_AGENCY = r'(?:the )?(?:(?:u s|us) )?department of commerce'
CHIPS_ACT = r'(?:the )?chips (?:and science )?act'
CHIPS_ISSUER_INTENT = re.compile(
    rf'(?P<recipient>[\w ]{{1,120}}) (?:'
    rf'sign(?:s|ed) {AMOUNT} letter of intent with {CHIPS_AGENCY} under {CHIPS_ACT}'
    rf'|today announced (?:that )?it has signed a letter of intent(?: loi)? with {CHIPS_AGENCY}'
    rf' for up to {AMOUNT} in proposed federal funding from (?:the )?chips research and development office'
    rf'|has (?:also )?secured a letter of intent for {AMOUNT} from {CHIPS_AGENCY} under {CHIPS_ACT}'
    r'(?: to support (?:u s|us) production of its (?:\w+ ){0,6}(?:computers|processors))?)'
)
ROUND_SUFFIX = r'(?:(?:(?:funding|financing|investment) )?round )?'
SCOPED_CONTEXT_SUFFIX = re.compile(
    ROUND_SUFFIX
    + rf'(?:at (?:(?:an?|its) )?(?:{AMOUNT} (?:post money |pre money )?valuation'
    rf'|(?:post money |pre money )?valuation of {AMOUNT})'
    rf'|plus (?:(?:an?|the) )?(?:(?:separate|additional|further) )?(?:{AMOUNT} )?'
    rf'(?:{FUND_AWARD}|(?:public |government )?grant(?: (?:by|from) {NAMED_FUND})?))'
)
SERIES_EXTENSION_TAIL = re.compile(
    r"(?:-[1-9][0-9]?)?[\"”'’]?(?:\s+(?:funding|financing|investment))?(?:\s+round)?\s+"
    r'(?:extension|expanded|extended'
    r'|(?:has|had)(?:\s+not(?:\s+yet)?)?(?:\s+(?:now|later))?\s+(?:expanded|been\s+(?:expanded|extended))'
    r'|(?:was|were)(?:\s+not)?(?:\s+(?:now|later))?\s+(?:expanded|extended)'
    r'|(?:will|would)(?:\s+(?:now|later))?\s+(?:expand|be\s+(?:expanded|extended))'
    r'|did not expand)\b',
    re.I,
)
EXTENSION_AMOUNT = rf'(?:{NUMBERED_SERIES_AMOUNT}|A\${RAISE_AMOUNT_NUMBER})'
ROUND_EXTENSION_REPORT = re.compile(
    rf'(?:[\w-]{{1,40}}-based )?(?P<issuer>{ISSUER_NAME})'
    r'(?:, (?:an?|the)(?: [\w-]+){1,24},)? '
    r'(?:(?:has|had|today) )?'
    rf'(?:(?:{REPORT_ACTION}|{ROUND_ACTION}) (?:that )?(?:(?:a|its|the) )?'
    rf'{SERIES.pattern}{SERIES_EXTENSION_TAIL.pattern}'
    rf'|(?:closed|completed|secured) (?:a )?{EXTENSION_AMOUNT}'
    rf'(?:(?: \(approximately {EXTENSION_AMOUNT}\))? from {NAMED_FUND} as part of a {EXTENSION_AMOUNT})?'
    rf' extension to (?:its|the) {SERIES.pattern}(?:-[1-9][0-9]?)? (?:financing|funding|investment round|round)\b)',
    re.I,
)
EXTENSION_DATELINE = re.compile(
    r'^[A-Z][A-Za-z -]{1,40}, [A-Z][A-Za-z -]{1,40} [—–-] '
    r'[A-Z][a-z]{2,8} [0-9]{1,2}, (?:19|20)[0-9]{2} [—–-] '
)
EXTENSION_MILLIONS = rf'{STATED_AMOUNT_NUMBER}(?:M| million)'
EXTENSION_CODE_AMOUNT = rf'{CURRENCY} ?\${EXTENSION_MILLIONS}'
EXTENSION_LITERAL = rf'(?:{EXTENSION_CODE_AMOUNT}|\${EXTENSION_MILLIONS}(?: {CURRENCY})?)'
EXTENSION_CURRENCY = re.compile(rf'^{CURRENCY}(?= ?\$)|(?<= ){CURRENCY}$', re.I)
EXTENSION_SUBJECT = rf'(?P<issuer>{ISSUER_NAME})(?:{ISSUER_APPOSITION.pattern})? (?:today )?announced '
MIXED_TRANSACTION_OPENING = re.compile(
    EXTENSION_SUBJECT + r'the (?:successful )?completion of a primary and secondary transaction\b',
    re.I,
)
MIXED_TRANSACTION_EXTENSION = re.compile(
    rf'the transaction(?:, which)? was an extension of its {SERIES.pattern} (?:funding|financing|investment)(?: round)?\b',
    re.I,
)
EXPLICIT_EXPANSION = re.compile(
    EXTENSION_SUBJECT
    + rf'the (?:successful )?expansion of its (?P<series>{SERIES.pattern}) (?:funding|financing) round'
    + rf' to (?P<expanded_total>{EXTENSION_LITERAL})(?: \((?P<alternate_total>{EXTENSION_CODE_AMOUNT})\))?'
    + rf', with (?P<new_capital>{EXTENSION_LITERAL}) of new capital\.',
    re.I,
)
NUMBERED_EXPANSION = re.compile(
    EXTENSION_SUBJECT
    + rf'its (?P<series>{SERIES.pattern})-[1-9][0-9]? fundraise of (?P<new_capital>{EXTENSION_LITERAL})'
    + rf"(?:, with participation from {CAPITALIZED_NAME})?\. This (?P=series) extension brings "
    + rf"(?P=issuer)['’]s total (?P=series) raise to (?P<expanded_total>(?:over |more than )?{EXTENSION_LITERAL})"
    + rf'(?:, the largest among (?:[\w-]+ ){{1,8}}companies, according to {CAPITALIZED_NAME} data)?\.',
    re.I,
)
ISSUER_INVESTOR_UPDATE = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:, (?:a|the) (?:global )?leader in developing'
    r'(?-i:(?: (?!for\b|with\b)[a-z][a-z-]*){1,24}),)? (?:today )?announced the addition of '
    rf'(?P<investor>{CAPITALIZED_NAME}) as a new investor in (?:its|their) '
    rf'(?:(?P<existing>existing) |record-setting )?{SERIES.pattern} funding round'
    rf'(?:, which has raised (?P<raised_amount>{EXTENSION_LITERAL}))?\.',
    re.I,
)
UNCLEAR_INVESTOR_LABEL = re.compile(
    r'^(?:no|not|none)\b|\b(?:and|or|nor|undisclosed|unidentified|unknown|unnamed)\b'
    r'|^(?:(?:a|an|named|new) )*investors?$'
)
ISSUER_CLOSING_TERMS = re.compile(
    r'(?!.*\bplanned\b)' + NAMED_SERIES_TERMS
    + rf'(?: (?:funding(?: round)?|round(?: of funding)?|{SCOPED_CONTEXT_SUFFIX.pattern}))?'
)
REPORTED_COMPLETION = re.compile(r'(?:(?:was|has been|had been) )?(?:completed|closed|announced)\b')
ROUND_COMPLETION = re.compile(r'(?:(?:was|has been|had been) )?(?:completed|closed)\b')
EXTERNAL_ROUND_PURPOSE = re.compile(
    r'^(?:for\b|on behalf of\b|(?:investment|funding|financing) in\b|to (?:finance|fund|support|back)\b)'
)
SEED_CLOSE_ADVERB = r'(?:(?:jointly|soon|later|likely|successfully) )?'
POSSESSIVE_SEED_PLAN = re.compile(
    r'^.*\b(?:(?:(?:plan(?:s|ned|ning)?|intend(?:s|ed|ing)?|expect(?:s|ed|ing)?'
    r'|aim(?:s|ed|ing)?|hop(?:e|es|ed|ing)|prepar(?:e|es|ed|ing)|agree(?:s|d|ing)?'
    r'|intentions?|due|scheduled|set) to'
    r'|will|would|may|might|could|can|should) '
    rf'{SEED_CLOSE_ADVERB}(?:close|complete|be (?:closing|completing))'
    rf'|anticipat(?:e|es|ed|ing) {SEED_CLOSE_ADVERB}(?:closing|completing)) '
    rf"(?P<issuer>{ISSUER_NAME})['’]s{RAW_ROUND_TERMS}?$",
    re.I,
)
CONTRIBUTION_AMOUNT = rf'(?:{NUMBERED_SERIES_AMOUNT}|(?:{CURRENCY}|a)?\${STATED_AMOUNT_NUMBER}[kmb]?)'
SEED_CONTRIBUTION_TERMS = (
    rf"contributed(?: (?:a combined |a total of |a further |an additional )?{CONTRIBUTION_AMOUNT})? "
    rf"(?:to|towards?|as part of) (?P<issuer>{ISSUER_NAME})['’]s(?: {CONTRIBUTION_AMOUNT})?"
)
SEED_CONTRIBUTION = re.compile(rf'\b{SEED_CONTRIBUTION_TERMS}$', re.I)
RELATIVE_SEED_CLOSE = re.compile(
    rf"(?!\b(?:assume|imagine|suppose)\b){CAPITALIZED_NAME} {SEED_CONTRIBUTION_TERMS} "
    rf"(?P<series>{SEED_STAGE}) round, which (?P<closer>{ISSUER_NAME}) (?:closed(?: later)?|later closed)\.",
    re.I,
)
INVESTMENT_MONTH_QUALIFIER = re.compile(
    r'\s+in\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)'
    r'\s+(?:19|20)[0-9]{2}[.;]?\s*',
    re.I,
)
RECEIPT_ACTION = re.compile(r'\breceiv(?:ed|es)\b')
LEAD_ACTION = re.compile(r'\bled' + ROUND_MODIFIERS + r'$')
BACKING = re.compile(r'\b(?:portfolio|back(?:ed|ing|ers?)|invest(?:ors?|ments?)|participat\w*|led by)\b', re.I)
BUCKETS = ('early_round_lead', 'mixed_financing_lead', 'round_lead', 'context', 'unmatched')

# Exact retrospective in Loam Bio's issuer release reproduced by CEFC.
# This is a saved-evidence lead, not a seed authorization, alias or round.
ARCHIVED_SEED_RETROSPECTIVES = {
    'https://www.cefc.com.au/media/media-release/'
    'using-microbes-to-accelerate-carbon-removal-loam-bio-raises-aud-40m-series-a/': (
        'loam bio', 'www.loambio.com',
        'a99d6054b05abdfba3d668e1c383b8c198602f637f91f4dba54d9adc393d4d68',
    ),
}


# The issuer's original completed raise and its valuation share a paragraph.
# Recover a lead for this exact saved disclosure, not a parsed financing amount.
ISSUER_ROUND_WITH_VALUATION = {
    'https://deepgram.com/blog/press-release-deepgram-raises-series-c': (
        'deepgram', '1012e2aa2464d04f2517b6b60031c1e60eb6f5699325d1580165987e91657848',
    ),
}


# Exact issuer disclosures of a completed unlettered strategic round.
# Neither the standalone sentence nor the paragraph assigns a series or amount.
ISSUER_UNNAMED_CLOSE_WITH_VALUATION = {
    'https://www.databricks.com/company/newsroom/press-releases/'
    'databricks-grows-80-yoy-surpasses-7b-revenue-run-rate-scales': ('databricks', {
        '8084da672724eeba60507c38c81bd1806a9374fbeebc508eefea22f179a88fba',
        '339d1046c596ecd199f78c99f1feb10736f85fa7c725581911d3831572c89501',
    }),
}


# Signed agreements are evidence for review, not proof of close or proceeds.
# Bind the release's full opening paragraph and shorter captured spans.
ISSUER_SIGNED_ROUND_AGREEMENTS = {
    'https://stripe.com/newsroom/news/stripe-series-i-employee-liquidity': ('stripe', {
        '618188210ec0681a141d2f52259faa22c943c952892b20706e696b3850224d68',
        'db0421cdb41cc22b8082bad8f444e1835d98d4cd42565ee9b6a3183295a12b5e',
        'ef0df963d382aaa6ed08bccdd3745b0a9bc7128608bc650ba997468194206ab3',
    }),
}


# A standalone first-person sentence on the already-cited round page can
# describe a company valuation, not a new funding event. Preserve the
# qualifier for review without extracting a numeric amount or date.
ISSUER_CITED_VALUATION_CONTEXT = {
    'https://employmenthero.com/blog/series-f-raises-263-million/': (
        ('employment hero', 'series f'), '2023-10-23',
        '3e8279f6edde830ecadb0e283a94bea0e309e3caf58eac00284f6a9c2a92d89e',
        'valuation_approximate',
    ),
    'https://dovetail.com/blog/series-a/': (
        ('dovetail', 'series a'), '2022-01-20',
        '1d4d5ae51bd77fd6472dc59fc033399be6f1074c16accd79ed694d06e42498f7',
        'valuation_lower_bound',
    ),
}


# UiPath announced the first closing and the extension separately. The latter
# gives a cumulative total and does not disclose incremental proceeds.
UIPATH_SERIES_C_DISCLOSURES = {
    'https://ir.uipath.com/news/detail/118/correcting-and-replacing-uipath-raises-225-million-series-c-led-by-capitalg-and-sequoia': (
        '4a81dd36ffb5f8f7a30a274b812e4cb31143efc12c2d5ae48da832222870c2e7',
        ('round_mention', 'valuation'),
    ),
    'https://ir.uipath.com/news/detail/106/uipath-closes-series-c-funding-extension-with-investment-from-ivp-madrona-venture-group-and-meritech-capital': (
        '61f9544cc3889fa9dca779f82f7e5003c4714a49558756301e746c79eb57938c',
        ('round_extension_context', 'cumulative_capital_context', 'valuation'),
    ),
}


# The stated amount belongs to an earlier round, not the unpriced extension.
# Only this exact issuer disclosure may override the generic round lead.
ISSUER_PRIOR_ROUND_REFERENCE_ONLY = {
    'https://deepgram.com/blog/voice-ai-infrastructure-leader-deepgram-to-establish-apac-headquarters-in-singapore-following-strategic-investment-from-edbi': (
        'deepgram', 'c800bba9f15554dfef617b4f3b23d6d43f2e4deaf670d5b69cf8b2c43e0dff34',
    ),
}


# Source-specific excerpts where an issuer reports multiple financing periods
# in the first person, without restating its name. The exact saved spans matter:
# a cumulative total is context, not a new round; no numbers or dates are filled.
ISSUER_FINANCING_EXCERPTS = {
    # Contemporary Series B announcement, not the separate year-end recap.
    'https://www.figma.com/blog/figma-raises-usd25mm-series-b/': ('figma', {
        excerpt_sha: ('round_lead', ['round_mention', 'issuer_first_person_round'])
        for excerpt_sha in (
            'a48cc4c66f2d35bffd391bb60c915735d85e8d9a4bc93e3ccbeb7019ac190d96',
            'cf9bdc41adf5ab2820336ac82be2816be4c715abd3c8e876b8f15c628aecc64a',
            '62ddf8355485c4bf808187f6b6d665f00899ca1216419d49bd21892c9290853c',
        )
    }),
    # The headline lead and founder's note confirm a close without pricing it.
    'https://www.figma.com/blog/figmas-series-e/': ('figma', {
        excerpt_sha: ('round_lead', ['round_mention', 'issuer_closed_round_no_amount'])
        for excerpt_sha in (
            'f49316e66717b917a554a07daa7e7b20756f2a123eec94b1b759836f79b3289c',
            '0c162011ef53c6a02cfb40c80911a3db1918b20e19f4ca69a9afe47ab9d64c67',
            'e501b1e97149d14e62d728f30cca30aaaf2304052c20252da0c545838ed8afc0',
            'a3b8c14c2a82e987cc6a0354ca3d5e8bd7d8c5bfb5f7e5df8fb328d4d563c6c3',
        )
    }),
    # February 2022 issuer paragraph: a distinct close without a series letter.
    'https://employmenthero.com/blog/employment-hero-unicorn-status-acquires-keypay/': ('employment hero', {
        '2a8ce8079f4c15946d0a429af452095d95bf8180336297b7002288f1195833de': (
            'round_lead', ['round_mention', 'issuer_unnamed_round'],
        ),
    }),
    # Reviewed Polish ElevenLabs releases provide explicit currency evidence.
    # Match only source-bound passages, without parsing amounts or bypassing review.
    'https://elevenlabs.io/pl/blog/elevenlabs-raises-2m-pre-seed-and-announces-ai-speech-platform-promising-to-revolutionize-audio-storytelling': ('elevenlabs', {
        '085d4750cabb4834b8576cc7bdccb681f8526087c254bb398f54573206ccdcff': (
            'early_round_lead', ['round_mention', 'early_stage_mention', 'issuer_localized_funding'],
        ),
    }),
    'https://elevenlabs.io/pl/blog/series-b': ('elevenlabs', {
        '1ce8243a16ac366ef5f386a14606b8adef53cece81071ebb8dd2f2d683a5d7f9': (
            'round_lead', ['round_mention', 'issuer_localized_funding'],
        ),
    }),
    'https://elevenlabs.io/pl/blog/series-c': ('elevenlabs', {
        '7e5e34df5e1acd2f8e50e0c043269324a3b70fad433cf005075f239305ced689': (
            'round_lead', ['round_mention', 'issuer_localized_funding'],
        ),
    }),
    'https://elevenlabs.io/pl/blog/series-d': ('elevenlabs', {
        'efe0535600b5630d60427a8948542daeac8e9936ed4700d29b879880314ac80e': (
            'round_lead', ['round_mention', 'issuer_localized_funding'],
        ),
    }),
    # Anthropic's IPO-close headline total includes seller receipts and the
    # concurrent placement. Preserve its exact scope for review, never as a
    # parsed amount, company-proceeds calculation, or private round lead.
    'https://www.anthropic.com/news/ipo-close': ('anthropic', {
        '6b1c0557534757f4b1b541b59b15d5a68df37af7c727259d60a044b7374a9378': (
            'context', ['ipo_combined_proceeds_context'],
        ),
    }),
    'https://dagger.io/blog/series-a/': ('dagger', {
        # Prior-year seed sentence, then the entire paragraph with the total.
        '1f8bfaf4e53d3aa916c1fd4e7560ab7241ded9cbcef8aa45af196ce14993f6a4': (
            'early_round_lead', ('round_mention', 'early_stage_mention', 'issuer_seed_retrospective'),
        ),
        'f539e720f7eb80274d4246d3c7ab7ca092c1d96d28cf26fe56a15bea939b2431': (
            'mixed_financing_lead',
            ('round_mention', 'early_stage_mention', 'issuer_seed_retrospective', 'cumulative_capital_context'),
        ),
        # Current Series A announcement, separately from the preceding seed.
        'dfb7af5831a45518bb865ec4e185123d9406a36ce6d0da9659443b988a26557a': (
            'round_lead', ('round_mention',),
        ),
        '5d4629adf0d4d053d168431e6a4e4bf999ae689c7a7549bc564e8a5b0542f64f': (
            'context', ('cumulative_capital_context',),
        ),
    }),
    # The initial round describes new capital. The later release describes a
    # total including prior equity and strategic financing, not a fresh total.
    'https://www.circeus.com/blogs/acquire/series-b-2025': ('circeus', {
        pin: ('round_lead', ('round_mention',))
        for pin in (
            '57e6faf8e42005d716cef885d5b8d575d5e6aace1e541a81465a9c925e3eed96',
            '881fdc9d74d087b68d214db641315e643be3324d23fc7b1b8d30c3c00363e0a0',
            'c47c1920b53dabf53e45334ed52f94a2d6e60d263e280e7a99fddcbcf7faea9f',
            '2fb853f8ec70092dc1e40f61882452aa6a0119867e144ffa1e1ab28d901e32bf',
        )
    }),
    'https://www.circeus.com/blogs/acquire/series-b-extension': ('circeus', {
        pin: ('context', ('round_extension_context', 'cumulative_capital_context'))
        for pin in (
            'b449220a1cc29f2362bbfbd2ceaf39be42487f7bbf77914508a60360500314a3',
            '5a03a515f0299d635289723f5ad799f22e4854b01dc2b9d51bc6bf964f05e856',
            '11ca30f831f031a97968f2f01d050f8a8862d50d58adf6b369ee981a195fa4d2',
        )
    }),
}


# Issuer-authored wire copies on a different host. Bind the exact reviewed
# passages to the canonical company and issuer website as well as the wire URL.
# A Series A with historical seed and lifetime total isn't a new seed lead.
BRIGHTAI_WIRE_FINANCING = {
    'https://www.webwire.com/ViewPressRel.asp?aId=329903': {
        pin: ('early_round_lead', ['round_mention', 'early_stage_mention'])
        for pin in (
            'a0b47eb13727e9a99bbaabd4d9238edd5b4034df176705c6f80ca1ed7560658b',
            '48706780a5940a8bd9609426c7c8f6793b6b4c0c2b7b2feedeb4dfcda4fb61c4',
        )
    },
    'https://www.webwire.com/ViewPressRel.asp?aId=341426': {
        '3b9f6f7d5358178e2e1e0122e91b9ae95b632ef232fe6c1dfa44271f9bcf27bc': (
            'round_lead', ['round_mention'],
        ),
        'd6b8400ceffb9d41b4aae1731387860704f2e40b012fe919f5ed2a31c6a7f980': (
            'round_lead', ['round_mention', 'prior_round_context', 'cumulative_capital_context'],
        ),
        '7c6be35881a31ed0d3ce469614cecba2cc897f7a6f14799a0d8be3548ded8be6': (
            'context', ['prior_round_context', 'cumulative_capital_context'],
        ),
        '1f12133db05db2ac8707e2511a019628d96a1affb9bb60f5c437efae3f603b90': (
            'context', ['cumulative_capital_context'],
        ),
    },
}


def brightai_wire_financing(excerpt, url, host, names):
    evidence = BRIGHTAI_WIRE_FINANCING.get(url)
    if not evidence or host != 'www.bright.ai' or 'brightai' not in names:
        return None
    span = ' '.join(excerpt.split())
    result = evidence.get(digest(span.encode()))
    if result is not None:
        return result
    # Hold an exact opening followed by a labelled correction for review.
    # Do not guess which part of the financing that correction invalidates.
    opening, marker, correction = span.rpartition(' Correction: ')
    if marker and correction and digest(opening.encode()) in evidence:
        return 'context', ['correction_requires_review']
    return None

# 11x's later German-language wire editions corroborate the currency of
# existing rounds. Bind each reviewed span to its exact URL and company;
# never turn a translation into a round lead, date, or parsed financial term.
LOCALIZED_WIRE_CURRENCY_CONTEXT = {
    ('https://www.globenewswire.com/fr/news-release/2024/09/17/2947453/0/de/'
     '11x-sichert-Serie-A-Finanzierungzur-Gestaltung-der-Zukunft-der-digitalen-Arbeit-'
     'in-H%C3%B6he-von-24-Mio-USD-unter-F%C3%BChrung-von-Benchmark.html'): (
        '11x', '11x.ai', '7f956af21390abf52a9bcda42b71698fbe1c9e77fa5325eaa751a932a539a7e4',
    ),
    ('https://www.globenewswire.com/news-release/2024/11/12/2979563/0/de/'
     '11x-bringt-eine-Serie-B-Finanzierung-in-H%C3%B6he-von-50-Millionen-US-Dollar-'
     'unter-der-Leitung-von-Andreessen-Horowitz-auf-um-das-Zeitalter-der-digitalen-'
     'Arbeiter-zu-beschleunigen.html'): (
        '11x', '11x.ai', '341f3b2b21aaa02d78516e62a7394f54c046a84648d0391dd79fe515f369fac0',
    ),
}


# Exact reviewed press-wire and investor passages: the newly raised capital
# may be a round lead, while the embedded lifetime figure is not additive.
# Covariant's later Series C extension and corrections stay review context.
COVARIANT_FINANCING_EXCERPTS = {
    'https://www.amplifypartners.com/blog-posts/building-brains-for-robots': {
        'f65a5ea2d13ff52afe116b9b37481bd03e586e7128b3eccb19625671985f7071': (
            'early_round_lead', ('round_mention', 'early_stage_mention'),
        ),
    },
    'https://www.prnewswire.com/news-releases/covariant-raises-40-million-in-series-b-funding-to-bring-ai-robotics-to-new-industries-301053756.html': {
        '6017c8c8cbc256b24fd0441f79c34cd34ac0b73ccb36efe7d096b55fbd2cfbbc': ('round_lead', ('round_mention', 'cumulative_capital_context')),
        '14dd5e5b2892f1e887504259c5a811ae92d08dabd89c673fbc3bef683f0cdc34': ('context', ('cumulative_capital_context',)),
    },
    'https://www.prnewswire.com/news-releases/covariant-raises-80m-in-series-c-funding-achieves-autonomy-across-industries-301340995.html': {
        'ce4f939c664311d5f66016a9ed24cb95a6b8e7b29a2fa233e6c298de251696dd': ('round_lead', ('round_mention', 'cumulative_capital_context')),
        '1274ebdbecec72f647d524af6cade5921d906f5c131648c6826f17844f39cf27': ('context', ('cumulative_capital_context',)),
    },
    'https://www.indexventures.com/perspectives/congratulations-to-covariant-on-their-75m-series-c/': {
        '43890d2235a50172c124ad3e6c68a553c35b2caf026086c1ab711b576227b1eb': ('context', ('round_extension_context', 'cumulative_capital_context')),
        '8da4c4c38cfe4bd276796d027f0283a0339b74627421b451ccc200533dc90c4c': ('context', ('cumulative_capital_context',)),
    },
}


def covariant_financing_excerpt(excerpt, url, host, names):
    evidence = COVARIANT_FINANCING_EXCERPTS.get(url)
    if not evidence or host != 'covariant.ai' or 'covariant' not in names:
        return None
    span = ' '.join(excerpt.split())
    pinned = evidence.get(digest(span.encode()))
    if pinned is not None:
        return pinned
    opening, marker, correction = span.rpartition(' Correction: ')
    if marker and correction and digest(opening.encode()) in evidence:
        return 'context', ('correction_requires_review',)
    return None


# A named lead investor confirms financing in the first person. A reviewed
# source and passage can surface that evidence without creating a stage,
# claiming a close, or promoting it to an equity round.
INVESTOR_UNTYPED_FINANCING_CONTEXT = {
    'https://www.smithpointcapital.com/news/the-intelligence-layer-for-critical-infrastructure': (
        'brightai', 'www.bright.ai',
        frozenset((
            '4da2538ae9daf9e3f11416367205a7f2ee30870cd056b86ecda0fee0c5fa3277',
            '9cc12d6c967d44da77c5424bc693c5ff1a5dc5759a2da5800f0fed0332d72021',
        )),
    ),
}


# Startmate's saved alumni update names Amber by its cohort shorthand and
# reports capital from other investors. Retain it in the review queue without
# making the publisher a participant or treating cohort shorthand as an alias.
ACCELERATOR_ALUMNI_FINANCING_CONTEXT = {
    'https://www.startmate.com/writing/october-2022-monthly-update': (
        'amber electric', 'www.amber.com.au',
        '9b6aa2152783b013ba7c57181c6093f8c31b090735817c3765505798794216d9',
    ),
}


# This first-party investor release supplies the round total and participation,
# not AES's cheque, a named stage, or an event/close date.
INVESTOR_ANNOUNCED_ROUND_TOTALS = {
    'https://www.prnewswire.com/news-releases/aes-and-5b-accelerating-worlds-transition-to-solar-energy-301102760.html': (
        '5b', '5b.co', frozenset((
            '7235b09fef398f3b31815e2d9f794a8428f1f8a5060e60e1c2815eb1e5908bb2',
            '20abecd434bc782890b50256c5f7f1e63c2c11aff1c08d6f2ff7389e5183fb1b',
        )),
    ),
}


# The grantor's saved announcements distinguish the original public award
# from an increment included in the expanded total. Neither is equity or
# evidence of cash disbursement. Bind the reduced excerpts to their sources.
AMBER_ARENA_GRANT_CONTEXT = {
    'https://arena.gov.au/news/batteries-on-wheels-unlocking-value-for-customers-through-smarter-charging/': (
        '483738a6763828d87b49f2658e6741d48db915fdc1936cd32bc7eb3ae2f600ab', 'original_grant_context',
    ),
    'https://arena.gov.au/news/arena-expands-amber-project-to-accelerate-vehicle-to-grid-rollout-in-australia/': (
        '62c2d9b68d61e1ccfa7ea559b639d1f77a8a12d051dd54e8b205172a6cd9de0c', 'grant_increment_included_in_total',
    ),
}


# The prize organiser names the company as a winner and describes a use
# for this funding. Neither statement identifies its share of a prize pool
# or suggests an equity round. Match only the reviewed document passages.
ORGANISER_PRIZE_CONTEXT = {
    'https://www.twilio.com/en-us/blog/company/news/twilio-org-2024-climate-tech-prize-winners': (
        'climasens', 'climasens.com',
        frozenset((
            'fa77a3efa025a53d244af0ce7eb51bdfbff330ef31d2740c134edf48f6ae57a9',
            '7b04b3392ad6c95fa99f6b87f526c14da517983f2a5d8f42e040ba1aae5462b1',
        )),
    ),
}


# Issuer's homepage uses a shorter brand than the pinned catalogue name.
# Both digests are visible copies of the same bound statement (sentence/full
# paragraph), not an alias grant or an approval of the financing terms.
ISSUER_HOMEPAGE_ROUND_RETROSPECTIVES = {
    'https://capimoney.com/': (
        'capi money', 'capimoney.com',
        frozenset((
            'dab263db90421f244909106a9047e663e74f8ce2b5cd57f1e3b8441b220d657d',
            'c574c536e36008d04233804e23fe1c527c6997799f33f5967dd239bc52e02671',
        )),
    ),
}


# One saved issuer article states the last incremental Series A tranche,
# not the round size. Pin the exact reviewed wording and never extract a
# normalized amount or promote a separate financing from this context.
ISSUER_FINAL_TRANCHE_CONTEXT = {
    'https://www.caristo.com/caristo-diagnostics-completes-series-a-financing/': (
        'caristo diagnostics', 'www.caristo.com',
        frozenset((
            '58cdfb481ff2df61f6072bb40ce31401d73e3c6d6a34eb3536173308e9a9b011',
            '21df710df24d0834c94dc86e32f6ce3974a0a74c6ddb17e06c5fe8478090267a',
            'd26ff148653100522b81976dc26ba8a13372d9b46736b3aaee66ec5f554c0d02',
        )),
    ),
}


# A reviewed issuer release says it exceeded a target, without giving the
# closing amount. Retain those exact saved observations only as context.
ISSUER_FINANCING_LOWER_BOUND_CONTEXT = {
    'https://cartherics.com/cartherics-raises-over-15-million-in-oversubscribed-'
    'private-financing-round-to-advance-cell-therapy-programs/': (
        'cartherics', 'cartherics.com',
        frozenset((
            '71f0e535f7e409b053605b29c57412fb9bfd66769f17c665e8976f96355f1f88',
            '0b36a0a36e4bb2d373a5b9d24a6d99a32e5755cc7bf62c49d88a5c4230a64c6e',
            'fd4391894d6f69868b516d175612cb1c8031121d227871179c6275b6b0f051e9',
            '454f6f413158302cdb7ada3a8d8656da4b919b8f30e6f751a266a73eea04cf4b',
        )),
    ),
}


# CodeHS confirms a completed raise but does not specify the stage or the
# currency of its bare dollar figure. Preserve the exact evidence for review
# without inferring a new round, date, currency or normalized amount.
ISSUER_RAISE_UNSPECIFIED_STAGE_CONTEXT = {
    'https://codehs.com/blog/whats-next-for-codehs-web-based-ap-java-'
    'better-professional-development-and-more-e8d925bd1721': (
        'codehs', 'codehs.com',
        frozenset((
            '35c21b93a21d438e5567a59e5c23c8577b5ee998223f77802c5b8a47171f735c',
            '8941269c6bbf97bbda7bb8586b4a81b363c0d5c8b12550ddba69bfdaf705e928',
        )),
    ),
}


# This issuer reports a completed first close, not the completed round or
# its final amount. Pin the two verified excerpts, not repeated navigation
# text, and never infer a currency from the bare dollar sign.
ISSUER_FIRST_CLOSE_CONTEXT = {
    'https://www.carinabiotech.com/carina-biotech-raises-7-5-million-at-first-close-'
    'with-tenmile-as-the-cornerstone-investor/': (
        'carina biotech', 'www.carinabiotech.com',
        frozenset((
            '345538aba4a0875e9c54ad43cb278e8b5a6d43a4c9c6a9a33d8e464657938eed',
            '7a4af96e8ff774ca96bb4758577b185384472d4314ce8a1b1caf2b03306e339f',
        )),
    ),
}


# An investor recap of an extension can also cite prior and cumulative
# amounts. Preserve this exact reviewed completion excerpt as context only;
# it does not approve the source for crawling or establish financial terms.
INVESTOR_ROUND_COMPLETION_CONTEXT = {
    'https://sosv.com/carv-is-the-fitbit-for-your-ski-boot/': (
        'carv', 'getcarv.com',
        'e6509e0f6391caddc7690bf0f52600e114c5ae8e62ef449468f8b37cecd1214e',
    ),
}


# Manually reviewed university profiles can carry unnamed retrospective
# sentences. Pin the exact source, entity, issuer host and saved wording;
# do not resolve pronouns across pages or treat the text as round terms.
UNIVERSITY_FUNDRAISING_CONTEXT = {
    'https://www.auckland.ac.nz/en/news/2026/05/11/nip-member-profile-loic-estier-rossops.html': (
        'rossops', 'rossops.com',
        'be07f11c9fb0f85ef2dd7a45b73e23cb9514a40b36a27d7ad443acb0adbdedc1',
    ),
}


# A field from Antler's memo on Unseen. The original company header links to
# unseen.id. Treat the saved field as backing context, not a second round
# candidate or a source of financing terms.
INVESTOR_MEMO_BACKING = {
    'https://www.startupdaily.net/partner-content/antler-australia/'
    'antler-investor-memo-series-unseen-is-making-sophisticated-data-intelligence-accessible-in-real-estate/': (
        'unseen', 'unseen.id', 'Latest funding | Pre-Seed from Antler',
    ),
}


# The later investor notes name prior JigSpace transactions. Their page
# dates and present financing figures do not belong to those events.
JIGSPACE_INVESTOR_PRIOR_FINANCING = {
    'https://rampersand.substack.com/p/rampersand-investment-notes-jigspace-1d5':
        '2bd899621fbd1fefdd250e98d86f06acb3832d8c04c2cf97edc964d239be0b2e',
    'https://www.investible.com/blog/jigspace-raises-5m-investible-rampersand-vulpes':
        'a355976be064efedd9a80aeb7fd5cb75127d9f74c109b011103b149cc568c0d4',
    'https://investible.com/blog/jigspace-raises-5m-investible-rampersand-vulpes':
        'a355976be064efedd9a80aeb7fd5cb75127d9f74c109b011103b149cc568c0d4',
}


# A founder interview records earlier backing and describes raising after the
# 2017 keynote in the same passage. Keep it reviewable, without treating that
# account as a separately resolved financing event or a new round.
FOUNDER_PRIOR_FINANCING_CONTEXT = {
    'https://www.qantas.com/travelinsider/en/business/jigspace': (
        'jigspace', 'jig.com',
        '181bc65784c9fd2e8d4ed00d373e7fbe77a7231bcc8e9cd7a21386f1ff99983a',
    ),
}


def includes_name(passage, normalized_name):
    return bool(normalized_name) and f' {normalized_name} ' in f' {name_key(passage)} '


def former_names(aliases, current, host, owners, evidence):
    if not isinstance(aliases, list) or len(aliases) > 4:
        raise ValueError('Expected at most four reviewed former names')
    names, held = [], []
    for alias in aliases:
        fields(alias, ('name', 'evidence_id'))
        label = text(alias['name'], 'former name', 256)
        key = name_key(label)
        evidence_id = text(alias['evidence_id'], 'alias evidence ID', 64)
        if not key:
            raise ValueError('Former name must identify a company')
        artifact = evidence.get((current, evidence_id, label))
        if artifact is None or website_host(artifact['source_url']) != host:
            held.append({**alias, 'reason': 'Independently pinned issuer evidence is required'})
            continue
        if key in owners:
            raise ValueError('Former name is ambiguous in the reviewed company inventory')
        owners.add(key)
        names.append({**alias, **artifact})
    names.sort(key=lambda item: item['name'])
    held.sort(key=lambda item: (item['name'], item['evidence_id']))
    return names, held


def associated_round(clause, mention, names):
    subject = clause[:mention.start()]
    tail = clause[mention.end():]
    if mention.re is SERIES and SERIES_EXTENSION_TAIL.match(tail):
        return False
    suffix = name_key(tail)
    if any(pattern.search(subject) for pattern in CONTEXT.values()):
        return False
    # Check the full tail so a valuation or award cannot hide another issuer.
    if any(pattern.search(tail) for pattern in CONTEXT.values()) and not SCOPED_CONTEXT_SUFFIX.fullmatch(suffix):
        return False
    investment_in = mention.group().casefold().endswith('investment') and (suffix == 'in' or suffix.startswith('in '))
    if investment_in and not INVESTMENT_MONTH_QUALIFIER.fullmatch(tail):
        return False
    # Use the last prospective predicate and retain punctuation at the issuer boundary.
    seed_plan = POSSESSIVE_SEED_PLAN.fullmatch(' '.join(subject.split())) if mention.re is EARLY else None
    # A company inside another actor's unresolved aside cannot own the next verb.
    prefix = name_key(ISSUER_BOUNDARY.split(ISSUER_APPOSITION.sub(' ', subject))[-1])
    for name in names:
        if suffix == f'for {name}' and LEAD_ACTION.search(prefix):
            return True
        _, found, after_name = f' {prefix} '.rpartition(f' {name} ')
        if not found:
            continue
        if seed_plan and name_key(seed_plan['issuer']) == name:
            continue
        after_name = after_name.strip()
        # Normalization loses quotation and question marks. These openings need the raw assertion check.
        if mention.re is SERIES and (
            NORMALIZED_CLOSING_PREFIX.match(after_name)
            or (NORMALIZED_RAISE_PREFIX.fullmatch(after_name) and NORMALIZED_TRAILING_AMOUNT.match(suffix))
        ):
            continue
        # Only the recipient can use the month/year exception for an investment.
        if (ISSUER_ACTION.fullmatch(after_name) and not EXTERNAL_ROUND_PURPOSE.match(suffix)
                and (not investment_in or RECEIPT_ACTION.search(after_name))):
            return True
        if ISSUER_RELEASE.fullmatch(after_name) and REPORTED_COMPLETION.match(suffix):
            return True
    return False


def prospective_clause(clause):
    if PROSPECTIVE.search(clause):
        return True
    for pattern in (EARLY, SERIES, FINANCING_ROUND):
        for mention in pattern.finditer(clause):
            prefix = name_key(clause[:mention.start()])
            suffix = re.sub(r'^round\b\s*', '', name_key(clause[mention.end():]))
            if (re.search(r'\bplanned\b', prefix) and not re.search(r'\b(?:closed|completed)\b', prefix)
                    and not ROUND_COMPLETION.match(suffix)):
                return True
    return False


def round_correction(following, issuer, series, asserted_action, *, first_person=False, closing_terms=None):
    if not following:
        return False
    statement = following[0]
    correction = ISSUER_ROUND_CORRECTION.fullmatch(statement)
    if correction:
        denied_action = (
            correction['simple_action'] or correction['contracted_close'] or correction['perfect_action']
        ).casefold()
        # A denial of raising funds still retracts the funding claim. Closing and securing are distinct assertions.
        if name_key(correction['issuer']) != issuer or denied_action not in ('raise', asserted_action):
            correction = None
    # "We" stays bound to the issuer only in a direct correction of a bound first-person opening.
    if correction is None and first_person:
        if statement.casefold() == 'i misspoke.' and len(following) > 1:
            statement = following[1]
        correction = ISSUER_FIRST_PERSON_CORRECTION.fullmatch(statement)
    if correction and (correction['series'] is None or name_key(correction['series']) == series):
        return True
    if closing_terms is None:
        return False
    # Bind only the repeated wording. Normalizing the amount could erase its currency qualifier.
    repeated = ISSUER_REPEATED_CLOSE_DENIAL.fullmatch(statement)
    return bool(repeated and name_key(repeated['issuer']) == issuer and repeated['terms'] == closing_terms)


def reported_raise_denial(following, issuer, series, amount, *, first_person=False):
    if round_correction(following, issuer, series, 'raise', first_person=first_person):
        return True
    if not following:
        return False
    statement = following[0]
    if denial := ISSUER_CONTRACTED_RAISE_DENIAL.fullmatch(statement):
        return name_key(denial['issuer']) == issuer and (
            denial['series'] is None or name_key(denial['series']) == series
        )
    denial = ISSUER_QUANTIFIED_RAISE_DENIAL.fullmatch(statement)
    if denial and name_key(denial['issuer']) != issuer:
        denial = None
    if first_person and not denial:
        if statement.casefold() == 'i misspoke.' and len(following) > 1:
            statement = following[1]
        denial = ISSUER_QUANTIFIED_FIRST_PERSON_DENIAL.fullmatch(statement)
    # Compare the stated amount without converting symbols, units or currencies.
    return bool(
        denial and name_key(denial['series'] or denial['leading_series']) == series
        and (denial['amount'] or denial['leading_amount']).casefold() == amount.casefold()
    )


def closing_retraction(following, issuer, report, patterns):
    series = name_key(report['series'])
    stated_amount = report.groupdict().get('amount')
    for offset, statement in enumerate(following):
        if offset:
            # Cross one unrelated sentence only for a labelled correction repeating the terms.
            intervening = following[0]
            if (not statement.casefold().startswith('correction: ')
                    or not CLOSING_DECLARATIVE_END.search(intervening)
                    or CLOSING_PREFACE_BOUNDARY.search(intervening)
                    or QUOTATION_MARK.search(intervening)
                    or any(pattern.search(intervening) for pattern in (EARLY, SERIES, FINANCING_ROUND))):
                break
        denial = None
        for pattern in patterns:
            denial = pattern.fullmatch(statement)
            if denial:
                break
        if not denial or name_key(denial['issuer']) != issuer:
            continue
        if denial['series'] is not None and name_key(denial['series']) != series:
            continue
        # Compare written amounts without interpreting currency symbols or multipliers.
        amounts = [denial[key].casefold() for key in ('leading_amount', 'trailing_amount') if denial[key]]
        if (not offset and not amounts) or (stated_amount and amounts == [stated_amount.casefold()]):
            return statement
    return None


def issuer_reported_rounds(excerpt, names, *, allow_saved_reports):
    """Review complete named financing assertions within their sentence scope."""
    statements = [' '.join(part.split()) for part in CLOSING_STATEMENT_BREAK.split(excerpt)]
    quotations = [tuple(QUOTATION_MARK.findall(statement)) for statement in statements]
    unresolved_quotation = any(marks and marks not in QUOTATION_PAIRS for marks in quotations)
    saved_assertion = allow_saved_reports and not unresolved_quotation
    round_mention = early_mention = corrected = False
    retractions = set()
    for index, statement in enumerate(statements):
        following = statements[index + 1:index + 2]
        denied = None
        match = ISSUER_CLOSING_REPORT.fullmatch(ISSUER_ROUND_DATELINE.sub('', statement))
        if match and (issuer := name_key(match['issuer'])) in names and not prospective_clause(statement):
            terms = ISSUER_CLOSING_TERMS.fullmatch(' ' + name_key(match['terms']))
            if terms:
                denied = round_correction(following, issuer, terms['series'], 'close', closing_terms=match['terms'])
        raised = ISSUER_RAISE_REPORT.fullmatch(statement) if saved_assertion else None
        if raised and (issuer := name_key(raised['issuer'])) in names and not prospective_clause(statement):
            series = name_key(raised['series'])
            denied = reported_raise_denial(following, issuer, series, raised['amount'])
        nominal = NOMINAL_CLOSING_REPORT.fullmatch(statement) if saved_assertion else None
        if nominal and (issuer := name_key(nominal['issuer'])) in names:
            retraction = closing_retraction(
                statements[index + 1:index + 3], issuer, nominal,
                (NOMINAL_CLOSING_CORRECTION, NOMINAL_POSSESSIVE_CLOSING_CORRECTION),
            )
            denied = retraction is not None
            if denied:
                retractions.add(retraction)
        seed_report = LATER_SEED_CLOSE.fullmatch(statement) if saved_assertion else None
        if saved_assertion and index == 0 and seed_report is None:
            relative = RELATIVE_SEED_CLOSE.fullmatch(statement)
            if (relative and name_key(relative['closer']) == name_key(relative['issuer'])
                    and not SEED_WIRE_CONDITION.search(statement) and not CLOSING_PREFACE_BOUNDARY.search(statement)):
                seed_report = relative
        if seed_report and (issuer := name_key(seed_report['issuer'])) in names and not prospective_clause(statement):
            retraction = closing_retraction(following, issuer, seed_report, LATER_SEED_CLOSE_CORRECTIONS)
            denied = retraction is not None
            if denied:
                retractions.add(retraction)
            else:
                early_mention = True
        if denied is not None:
            corrected |= denied
            round_mention |= not denied
        # Cross only complete prefacing statements. A quote that spans a split leaves later scope unresolved.
        body_start = raised.start('issuer') if raised else 0
        if (unresolved_quotation or not CLOSING_DECLARATIVE_END.search(statement)
                or CLOSING_PREFACE_BOUNDARY.search(statement, body_start)):
            break
    return round_mention, early_mention, corrected, retractions


def cited_seed_close(statements, names, reviewed_round):
    """Read an asserted wire opening only for its exact, unambiguous seed citation."""
    opening, *following = statements
    issuer, stage = reviewed_round
    if issuer not in names or not re.fullmatch(SEED_STAGE, stage):
        return False, None
    report = SEED_WIRE_CLOSE.fullmatch(opening)
    if (not report or name_key(report['issuer']) != issuer or name_key(report['series']) != stage
            or SEED_WIRE_CONDITION.search(opening) or prospective_clause(opening)
            or SEED_WIRE_INDIRECT_SUBJECT.search(report['description'] or '')):
        return False, None
    retraction = closing_retraction(following[:2], issuer, report, SEED_CLOSE_CORRECTIONS)
    if retraction is None and following:
        # Without a named issuer, require an immediate labelled correction repeating the literal terms.
        correction = SEED_DEFINITE_CORRECTION.fullmatch(following[0])
        if (correction and name_key(correction['series']) == stage
                and correction['amount'].casefold() == report['amount'].casefold()):
            retraction = following[0]
    return retraction is None, retraction


def linked_issuer_round(excerpt, names, article):
    # The exact opening binds the assertion before any nearby correction is considered.
    statements = [' '.join(part.split()) for part in ISSUER_FINANCIAL_BREAK.split(excerpt, maxsplit=6)]
    opening, *following = statements
    issuer, stage, attestation = article
    if issuer not in names or digest(opening.encode()) != attestation['opening_sha256']:
        return False, False, None
    if amount := attestation.get('completion_amount'):
        report = ISSUER_LINKED_COMPLETION.fullmatch(opening)
        if (not report or name_key(report['issuer']) != issuer or name_key(report['series']) != stage
                or report['amount'] != amount):
            return False, False, None
        retraction = closing_retraction(following[:2], issuer, report, NUMBERED_COMPLETION_CORRECTIONS)
        return retraction is None, retraction is not None, retraction
    match = ISSUER_LINKED_FIRST_PERSON.fullmatch(opening)
    if not match or name_key(match['issuer']) != issuer or name_key(match['series']) != stage:
        return False, False, None
    for expected in attestation['continuation_sha256']:
        if not following or digest(following[0].encode()) != expected:
            break
        following = following[1:]
    if following:
        if following[0].casefold().startswith('correction: '):
            following[0] = following[0][len('correction: '):]
        index = 1 if len(following) > 1 and following[0].casefold() == 'i misspoke.' else 0
        statement = following[index]
        # Reuse the same issuer, stage and amount checks after the explicit adverb.
        if denial := ADJACENT_RAISE_DENIAL.match(statement):
            negation = denial['before'] or denial['after']
            following[index] = f"{denial['subject']} {negation} {statement[denial.end():]}"
    corrected = reported_raise_denial(following, issuer, stage, match['amount'], first_person=True)
    return not corrected, corrected, None


def opening_issuer_round(statements, names, reviewed_round):
    # Match the full asserted opening before punctuation or coordination is removed.
    opening, *following = statements
    terms_pattern = ISSUER_ROUND_TERMS
    reviewed_stage = None
    asserted_action = 'raise'
    headline_only = False
    if match := ISSUER_TODAY_REPORT.fullmatch(ISSUER_ROUND_DATELINE.sub('', opening)):
        issuer = name_key(match['issuer'] or match['described_issuer'])
    elif match := ISSUER_CUSTOMER_REPORT.fullmatch(opening):
        issuer = name_key(match['issuer'])
        terms_pattern = ISSUER_WIRE_TERMS
        asserted_action = match['action'].casefold()
    elif following and (match := ISSUER_FUNDING_HEADLINE.fullmatch(opening)):
        issuer = name_key(match['issuer'])
        terms_pattern = ISSUER_WIRE_TERMS
        asserted_action = 'secure'
        headline_only = True
    elif reviewed_round and (match := ISSUER_FIRST_PERSON_REPORT.fullmatch(opening)):
        issuer, reviewed_stage = reviewed_round
    else:
        return False, False
    if issuer not in names or prospective_clause(opening):
        return False, False
    terms = terms_pattern.fullmatch(' ' + name_key(match['terms']))
    if not terms or (reviewed_stage is not None and terms['series'] != reviewed_stage):
        return False, False
    corrected = round_correction(
        following, issuer, terms['series'], asserted_action, first_person=reviewed_stage is not None,
    )
    return not (headline_only or corrected), corrected


# A total since the previous financing is not necessarily the new round's
# proceeds. This cue changes review routing, never extracts an amount.
ISSUER_CUMULATIVE_DATELINE = re.compile(
    r'^[A-Z][A-Z -]{1,40}, [A-Za-z]{2,16}\.? [—–-] [A-Z][a-z]{2,8} [0-9]{1,2}, '
    r'(?:19|20)[0-9]{2} [—–-] '
)
ISSUER_CUMULATIVE_CAPITAL = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:, (?:a|an|the) [^.!?;:]{{1,210}},)?'
    r' (?:today )?announced (?:the close of )?'
    r'(?:a|its) (?:fresh |new )?(?:financing|funding) round that brings '
    rf'{STATED_RAISE_AMOUNT} in total capital raised since the (?:last|previous) '
    r'(?:venture )?(?:financing|funding) round[.!]',
    re.I,
)


def issuer_cumulative_capital(excerpt, names):
    # Bind to the opening issuer and to the stated interval, rather than a
    # headline's amount, a portfolio mention or the release's later history.
    text = ' '.join(excerpt.split())
    dateline_free = ISSUER_CUMULATIVE_DATELINE.sub('', text)
    opening = ISSUER_FINANCIAL_BREAK.split(ISSUER_FINANCIAL_DATELINE.sub('', dateline_free), maxsplit=1)[0]
    match = ISSUER_CUMULATIVE_CAPITAL.fullmatch(opening)
    return bool(match and name_key(match['issuer']) in names
                and not prospective_clause(opening) and not SEED_WIRE_CONDITION.search(opening))


# A named round and an explicitly attributed lifetime total are distinct.
# Ignore a press-template date only when routing prose, never as date evidence.
ISSUER_LATEST_TEMPLATE_DATELINE = re.compile(
    r'^[A-Z][A-Za-z -]{1,40}, [A-Z]{2} [—–-] \[Date\], (?:19|20)[0-9]{2} [—–-] '
)
ISSUER_LATEST_ROUND = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:™)?(?: Inc\.)?(?:, (?:a|an|the) [^.!?;:]{{1,280}},)?'
    rf' (?:today )?announced (?:that )?it has raised {STATED_RAISE_AMOUNT} in '
    rf"{SERIES.pattern} (?:funding|financing)(?: led by [\w &'’.-]{{1,100}})?\.",
    re.I,
)
ISSUER_LATEST_INVESTORS = re.compile(
    r"[\w &'’.-]{1,100} was joined in this funding round by "
    r'(?:new |existing )?(?:strategic )?investors [^.!?;:]{1,260}\.',
    re.I,
)
ISSUER_LATEST_TOTAL = re.compile(
    rf'This latest investment brings (?P<issuer>{ISSUER_NAME})[\'’]s '
    rf'total funding to {STATED_RAISE_AMOUNT}\.',
    re.I,
)


def issuer_latest_round_and_total(excerpt, names):
    body = ' '.join(excerpt.split())
    if 'this latest investment brings ' not in body.casefold():
        return False
    body = ISSUER_LATEST_TEMPLATE_DATELINE.sub('', body)
    body = ISSUER_CUMULATIVE_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', body))
    # Keep a parenthetical explanatory abbreviation inside its sentence.
    body = body.replace('(i.e. ', '(that is, ')
    statements = ISSUER_FINANCIAL_BREAK.split(body, maxsplit=3)
    first = ISSUER_LATEST_ROUND.fullmatch(statements[0])
    if first is None or name_key(first['issuer']) not in names:
        return False
    next_index = 1
    if len(statements) > 2 and ISSUER_LATEST_INVESTORS.fullmatch(statements[1]):
        next_index = 2
    if len(statements) <= next_index or any(
            prospective_clause(part) or SEED_WIRE_CONDITION.search(part)
            for part in statements[:next_index + 1]):
        return False
    total = ISSUER_LATEST_TOTAL.fullmatch(statements[next_index])
    return bool(total and name_key(total['issuer']) == name_key(first['issuer']))


# A saved, exact issuer citation can bind first-person wording to the
# already-reviewed stage when the round and lifetime total are both explicit.
CITED_FIRST_PERSON_ROUND = re.compile(
    rf'(?:(?:But )?that shift (?:fueled|fuelled|drove) [\w -]{{1,140}} growth, culminating in the '
    rf'{STATED_RAISE_AMOUNT} (?P<series>{SERIES.pattern}) round that we announced today)\.',
    re.I,
)
CITED_FIRST_PERSON_INVESTORS = re.compile(
    r'This investment was led by [\w &’(),-]{1,400}\.', re.I,
)
CITED_FIRST_PERSON_TOTAL = re.compile(
    rf'With this new funding, our total capital raised is now {STATED_RAISE_AMOUNT}\.', re.I,
)


def cited_first_person_round_and_total(excerpt, names, reviewed_round):
    issuer, stage = reviewed_round
    if issuer not in names:
        return False
    statements = ISSUER_FINANCIAL_BREAK.split(' '.join(excerpt.split()))
    # Read the full bounded excerpt. A missing binding or appended correction
    # must not promote a first-person assertion based on a matching substring.
    if len(statements) != 3 or QUOTATION_MARK.search(excerpt):
        return False
    first, investors, total = statements
    match = CITED_FIRST_PERSON_ROUND.fullmatch(first)
    return bool(match and name_key(match['series']) == stage
                and CITED_FIRST_PERSON_INVESTORS.fullmatch(investors)
                and CITED_FIRST_PERSON_TOTAL.fullmatch(total)
                and not any(prospective_clause(part) or SEED_WIRE_CONDITION.search(part)
                            for part in statements))

# Some issuers open with a lifetime milestone and then report an included
# cash injection without naming a stage. Keep the pair as review context,
# not a round lead: neither the headline total nor the inclusion names one.
ISSUER_MILESTONE_TOTAL = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:, (?:a|an|the) [^,.!?;:]{{1,150}},)?'
    r' announced(?: today)? that it has reached a (?:significant )?funding milestone of '
    rf'{STATED_RAISE_AMOUNT}\.',
    re.I,
)
ISSUER_MILESTONE_INJECTION = re.compile(
    rf'This total includes a {STATED_RAISE_AMOUNT} cash injection, led by '
    r"[\w &'’\-]{1,100}(?: with participation from [^.!?;:]{1,400})?\.",
    re.I,
)


def issuer_milestone_includes_injection(excerpt, names):
    text = ' '.join(excerpt.split())
    body = ISSUER_CUMULATIVE_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', text))
    statements = ISSUER_FINANCIAL_BREAK.split(body, maxsplit=3)
    if len(statements) < 2:
        return False
    first = ISSUER_MILESTONE_TOTAL.fullmatch(statements[0])
    if first is None or name_key(first['issuer']) not in names:
        return False
    if not ISSUER_MILESTONE_INJECTION.fullmatch(statements[1]):
        return False
    return not any(
        prospective_clause(part) or RETROSPECTIVE_QUALIFIER.search(part)
        or SEED_WIRE_CONDITION.search(part) or QUOTATION_MARK.search(part)
        for part in statements[:2]
    )


# Reported round size can include already announced money. Flag the
# explicit mix for review without treating the gross figure, the new money
# or the separate lifetime total as a verified amount.
ISSUER_INCLUDED_PRIOR_ROUND = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:, (?:a|an|the) [^,.!?;:]{{1,150}},)?'
    rf' announced that it has closed (?:a|its) {STATED_RAISE_AMOUNT} '
    rf'(?P<series>{SERIES.pattern}) investment round, bringing total funding to '
    rf'(?:over )?{STATED_RAISE_AMOUNT}\.',
    re.I,
)
ISSUER_INCLUDED_PRIOR_INVESTORS = re.compile(
    r'Investors, led by [^,.!?;:]{1,90}, include [^.!?;:]{1,300}\.', re.I,
)
ISSUER_INCLUDED_PRIOR_PROCEEDS = re.compile(
    rf"The proceeds of (?P<issuer>{ISSUER_NAME})['’]s (?P<series>{SERIES.pattern}) round, "
    rf'which include {STATED_RAISE_AMOUNT} in new investment as well as '
    r'previously[- ]announced strategic investments, allow the company to '
    r'[^!?;:]{1,180}\.',
    re.I,
)


def issuer_round_includes_prior_investments(excerpt, names):
    body = ' '.join(excerpt.split())
    # Do not interpret an opening dateline as a round date.
    body = ISSUER_CUMULATIVE_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', body))
    body = re.sub(r'^[A-Z][A-Z -]{1,40}, [A-Z]{2} \([A-Z]+ [0-9]{1,2}, (?:19|20)[0-9]{2}\) [—–-] ',
                  '', body)
    statements = ISSUER_FINANCIAL_BREAK.split(body, maxsplit=3)
    opening = ISSUER_INCLUDED_PRIOR_ROUND.fullmatch(statements[0])
    if not opening or name_key(opening['issuer']) not in names:
        return False
    index = 2 if len(statements) > 2 and ISSUER_INCLUDED_PRIOR_INVESTORS.fullmatch(statements[1]) else 1
    if (len(statements) <= index
            or (len(statements) > index + 1 and re.match(
                r'(?:correction|clarification|retraction)\b', statements[index + 1], re.I))):
        return False
    if any(
        QUOTATION_MARK.search(part) or SEED_WIRE_CONDITION.search(part) or RETROSPECTIVE_QUALIFIER.search(part)
        for part in statements[:index + 1]
    ):
        return False
    proceeds = ISSUER_INCLUDED_PRIOR_PROCEEDS.fullmatch(statements[index])
    if not proceeds or name_key(proceeds['series']) != name_key(opening['series']):
        return False
    issuer = name_key(opening['issuer'])
    # Shorten only this already named issuer in the adjacent proceeds
    # sentence; this does not add a global alias or match another company.
    return name_key(proceeds['issuer']) in (issuer, issuer.split()[0])


# A reported facility limit is debt context, not an equity round or a draw.
REVOLVING_FACILITY = re.compile(
    rf'(?P<borrower>{ISSUER_NAME})(?:, the leading platform to '
    r'[^,.!?;]{1,100}, [^,.!?;]{1,100} and [^,.!?;]{1,100},)?'
    r' (?:today )?announced (?:that )?it (?:has )?secured '
    rf'(?:an? {STATED_RAISE_AMOUNT}|new debt financing totaling {STATED_RAISE_AMOUNT} comprising a)'
    r' (?:senior secured )?revolving credit facility from '
    r"[\w&'-]+(?: [\w&'-]+){0,9}(?: \([A-Z]{2,12}\))?"
    r"(?:, a division of [\w&'-]+(?: [\w&'-]+){0,9})?\.",
    re.I,
)


REVOLVING_FACILITY_RETRACTION = re.compile(
    rf'(?P<borrower>{ISSUER_NAME}) (?:later )?(?:said|stated|confirmed) (?:that )?it '
    r'(?:(?:had|has) not secured|did not secure) (?:the|that) '
    r'(?:(?:revolving (?:credit|debt) )?facility)\.',
    re.I,
)


# Some borrowers put "financing round" in the title and identify the
# instrument only in the lead paragraph. This is a limit, never a draw.
ISSUER_EURO_FACILITY = re.compile(
    rf'(?P<borrower>{ISSUER_NAME}) announces that it has secured an? '
    rf'€{RAISE_AMOUNT_NUMBER} revolving credit facility'
    r'(?: that will fuel its growth ambitions(?: and affirm its position as '
    r'[^,.!?;]{1,100})?)?\.',
    re.I,
)
GENERIC_FACILITY_HEADLINE = re.compile(
    rf'(?P<borrower>{ISSUER_NAME}) closes (?:a )?financing round '
    r'to fuel its growth ambitions\.',
    re.I,
)


def issuer_facility_lead(excerpt, names):
    """Return separately asserted text, or None when the lead is unconfirmed."""
    statements = ISSUER_FINANCIAL_BREAK.split(excerpt.strip(), maxsplit=3)
    headline = GENERIC_FACILITY_HEADLINE.fullmatch(' '.join(statements[0].split()))
    index = int(headline is not None)
    if len(statements) <= index:
        return None
    wording = ' '.join(statements[index].split())
    match = ISSUER_EURO_FACILITY.fullmatch(wording)
    if not match or prospective_clause(wording) or SEED_WIRE_CONDITION.search(wording):
        return None
    borrower = name_key(match['borrower'])
    if borrower not in names or (headline and name_key(headline['borrower']) != borrower):
        return None
    following = ' '.join(statements[index + 1].split()) if len(statements) > index + 1 else ''
    correction = REVOLVING_FACILITY_RETRACTION.fullmatch(following)
    if ((correction and name_key(correction['borrower']) == borrower)
            or re.match(r'(?:correction|clarification|retraction)\b', following, re.I)):
        return None
    return ' '.join(statements[index:])


def borrower_revolving_facility(excerpt, names):
    """Recognize a bounded, asserted borrower statement in saved evidence."""
    statements = [
        ISSUER_FINANCIAL_DATELINE.sub('', ' '.join(statement.split()))
        for statement in ISSUER_FINANCIAL_BREAK.split(excerpt)
    ]
    for i, wording in enumerate(statements):
        match = REVOLVING_FACILITY.fullmatch(wording)
        if (not match or name_key(match['borrower']) not in names
                or prospective_clause(wording) or SEED_WIRE_CONDITION.search(wording)):
            continue
        following = statements[i + 1] if i + 1 < len(statements) else ''
        correction = REVOLVING_FACILITY_RETRACTION.fullmatch(following)
        if not correction or name_key(correction['borrower']) != name_key(match['borrower']):
            return True
    return False


def issuer_financial_signals(excerpt, names):
    """Keep explicit operating and investment statements as review context."""
    signals = set()
    for statement in ISSUER_FINANCIAL_BREAK.split(excerpt):
        # Parse a complete asserted statement so an attributed second verb keeps its subject.
        text = ISSUER_FINANCIAL_DATELINE.sub('', ' '.join(statement.split()))
        wording = ISSUER_APPOSITION.sub('', text, count=1)
        match = ISSUER_FINANCIAL_CONTEXT.fullmatch(wording)
        if not match or name_key(match['issuer']) not in names:
            continue
        if match['arr']:
            signals.add('annual_recurring_revenue')
        if match['paired'] or match['investment']:
            signals.add('strategic_investment')
    return sorted(signals)


def chips_support_clauses(excerpt, names):
    """Find explicitly attributed programme wording in saved review excerpts."""
    in_cohort = False
    support = {}
    for statement in CHIPS_STATEMENT_BREAK.split(excerpt):
        # Check questions before splitting coordinated clauses or normalizing punctuation.
        if '?' in statement or '？' in statement:
            in_cohort = False
            continue
        clauses = CLAUSE_BREAK.split(statement)
        wording = name_key(CHIPS_ISSUER_APPOSITION.sub(r'\g<subject> ', statement))
        issuer_intent = CHIPS_ISSUER_INTENT.fullmatch(wording)
        if issuer_intent and issuer_intent['recipient'] in names:
            support.update(dict.fromkeys(clauses, 'public_support_letter_of_intent'))
            in_cohort = False
            continue
        for clause in clauses:
            wording = name_key(clause)
            if CHIPS_INTENT_FRAME.fullmatch(wording):
                in_cohort = True
                continue
            planned = CHIPS_PLANNED_RECIPIENT.fullmatch(wording) if in_cohort else None
            if planned:
                if planned['recipient'] in names:
                    support[clause] = 'public_support_letter_of_intent'
                continue
            # A cohort frame applies only to its contiguous recipient statements.
            in_cohort = False
            signed = CHIPS_SIGNED_RECIPIENT.fullmatch(wording)
            if signed and signed['recipient'] in names:
                support[clause] = 'public_support_signed_award'
    return support


COHORT_LIST = re.compile(
    rf"(?P<programme>{CAPITALIZED_NAME})['’]s (?:first|second|third) round of scale[- ]?ups "
    r"includes? (?P<recipients>[^!?;:]{1,420})\.", re.I,
)
COHORT_CAPITAL_MINIMUM = re.compile(
    rf"Each participating company will receive a minimum of (?:(?:US|USD|AU|AUD)?"
    rf"\${STATED_AMOUNT_NUMBER}) in capital as part of (?:a|the) (?:tailored )?"
    r"(?:(?:three|six|nine|twelve|[1-9][0-9]?)-month )?(?:(?:accelerator|scale-up) )?program(?:me)?"
    r"(?: addressing (?![^.!?;:]*\b(?:if|unless|subject to)\b)[^.!?;:]{1,120})?\.", re.I,
)
COHORT_LIST_GROUP = re.compile(
    r"^(?:(?:fellow )?[\w-]+ (?:companies|outfits|scale[- ]?ups) )", re.I,
)


def cohort_capital_commitment(excerpt, names):
    """Recognize named programme recipients without accepting an amount or a closed round."""
    statements = [' '.join(part.split()) for part in ISSUER_FINANCIAL_BREAK.split(excerpt)]
    for roster, terms in zip(statements, statements[1:]):
        listed = COHORT_LIST.fullmatch(roster)
        if not listed or not COHORT_CAPITAL_MINIMUM.fullmatch(terms):
            continue
        if re.search(r'\b(?:proposal|draft|hypothetical|proposed|possible|example|for|if|whether)\b',
                     listed['programme'], re.I):
            continue
        if re.search(r'\b(?:which|who|excluded?|withdrew|formerly|mentor|conditional|pending)\b',
                     listed['recipients'], re.I):
            continue
        recipients = (name_key(COHORT_LIST_GROUP.sub('', member.strip()))
                      for member in re.split(r',|\s+and\s+', listed['recipients'], flags=re.I))
        if any(member in names for member in recipients):
            return True
    return False


# Match a complete saved assertion before period-bearing issuer names are split
# into clauses. This is a review cue, not a stage, date or amount extractor.
INTERIM_ROUND_CLOSE = re.compile(
    rf"(?P<issuer>{ISSUER_NAME}) (?:has )?closed (?:an|its) interim (?:funding |financing )?"
    rf"round of {STATED_RAISE_AMOUNT} with (?:the )?participation (?:of|from) "
    rf"(?:existing )?investors(?: and new ones)? including {CAPITALIZED_NAME}"
    rf"(?:, (?:and )?{CAPITALIZED_NAME}| and {CAPITALIZED_NAME}){{0,12}}\.", re.I,
)


# Narrow saved-statement cue: the issuer reports new AUD capital, an earlier
# raise, a consistent cumulative seed total, and a named lead for this round.
# Validate the roles without emitting any numerical funding metadata.
def seed_topup_millions(role):
    return rf'(?:A|AU|AUD)\$(?P<{role}>[0-9]{{1,6}}(?:\.[0-9]{{1,3}})?)(?:M| million)'


SEED_TOPUP = re.compile(
    rf'(?P<issuer>{ISSUER_NAME}) (?:has )?secured an additional {seed_topup_millions("new")} in funding, '
    rf'on top of (?P<original_owner>our|its) original {seed_topup_millions("prior")} raised [1-9][0-9]? months ago, '
    rf'bringing (?P=original_owner) total seed raise to {seed_topup_millions("total")}\. '
    rf'This round was led by (?P<lead>{CAPITALIZED_NAME}), supported by '
    rf'(?P<supporters>{CAPITALIZED_NAME}(?:, (?:and )?{CAPITALIZED_NAME}| and {CAPITALIZED_NAME}){{0,8}})\.',
    re.I,
)


def saved_seed_topup(wording, names, *, issuer_source):
    match = SEED_TOPUP.fullmatch(wording)
    if not match or name_key(match['issuer']) not in names or SEED_WIRE_CONDITION.search(wording):
        return False
    if match['original_owner'].lower() == 'our' and not issuer_source:
        return False
    if any(pattern.search(wording) for pattern in CONTEXT.values()):
        # Preserve the existing classifier's grant, contract and other context.
        return False
    supporters = re.split(r', (?:and )?| and ', match['supporters'], flags=re.I)
    if any(UNCLEAR_INVESTOR_LABEL.search(name_key(name)) for name in [match['lead'], *supporters]):
        return False
    new, prior, total = (Decimal(match[role]) for role in ('new', 'prior', 'total'))
    return new > 0 and prior > 0 and new + prior == total


def classify(excerpt, names, *, reviewed_round=None, reviewed_article=None, search_result=False,
             issuer_source=False):
    if not search_result:
        wording = ' '.join(excerpt.split())
        match = INTERIM_ROUND_CLOSE.fullmatch(wording)
        if match and name_key(match['issuer']) in names and not SEED_WIRE_CONDITION.search(wording):
            return 'round_lead', ['round_mention']
        if saved_seed_topup(wording, names, issuer_source=issuer_source):
            return 'early_round_lead', ['round_mention', 'early_stage_mention']
    clauses = CLAUSE_BREAK.split(excerpt)
    matching = [part for part in clauses if any(includes_name(part, name) for name in names)]
    if not matching and reviewed_round is None:
        return 'unmatched', []
    opening_text = excerpt.lstrip()
    raw_statements = ISSUER_FINANCIAL_BREAK.split(opening_text, maxsplit=3)
    statements = [' '.join(part.split()) for part in raw_statements]
    opening_round, opening_corrected = opening_issuer_round(statements, names, reviewed_round)
    report_round, report_seed, report_corrected, report_retractions = issuer_reported_rounds(
        opening_text, names, allow_saved_reports=not search_result,
    )
    seed_close = False
    if reviewed_round and not search_result:
        seed_close, seed_retraction = cited_seed_close(statements, names, reviewed_round)
        opening_corrected |= seed_retraction is not None
        if seed_retraction:
            report_retractions.add(seed_retraction)
    if reviewed_article and not search_result:
        linked_round, linked_corrected, linked_retraction = linked_issuer_round(opening_text, names, reviewed_article)
        opening_round |= linked_round
        opening_corrected |= linked_corrected
        if linked_retraction:
            report_retractions.add(linked_retraction)
    if not (matching or opening_round or opening_corrected or report_round or report_corrected or seed_close):
        return 'unmatched', []
    subjects = ' '.join(matching)
    support = chips_support_clauses(excerpt, names) if 'chips' in excerpt.casefold() else {}
    # A retracted opening supplies context. Later independent round statements can still qualify.
    round_candidates = matching
    if opening_corrected:
        remainder = opening_text[len(raw_statements[0]):].lstrip()
        round_candidates = [clause for clause in CLAUSE_BREAK.split(remainder) if clause in matching]
    round_clauses = [
        clause for clause in round_candidates
        if clause not in support and not prospective_clause(clause)
        # A bound possessive correction can otherwise match as "company's Series B".
        and (not report_retractions or ' '.join(clause.split()) not in report_retractions)
    ]
    early = seed_close or report_seed
    has_contribution = False
    early_mentions = ((clause, match) for clause in round_clauses for match in EARLY.finditer(clause))
    for clause, match in early_mentions:
        contribution = SEED_CONTRIBUTION.search(' '.join(clause[:match.start()].split()))
        if contribution and name_key(contribution['issuer']) in names:
            has_contribution = True
        elif associated_round(clause, match, names):
            early = True
            break
    round_mention = early or any(
        associated_round(clause, match, names) for clause in round_clauses
        for pattern in (SERIES, FINANCING_ROUND) for match in pattern.finditer(clause)
    ) or opening_round or report_round
    context = [label for label, pattern in CONTEXT.items() if pattern.search(excerpt)]
    if issuer_source and not search_result:
        paired_total = issuer_latest_round_and_total(excerpt, names)
        if paired_total or issuer_cumulative_capital(excerpt, names):
            context.append('cumulative_capital_context')
        round_mention |= paired_total
    if (not search_result and 'debt_or_secondary' not in context
            and borrower_revolving_facility(excerpt, names)):
        context.append('debt_or_secondary')
    if not search_result and cohort_capital_commitment(excerpt, names):
        context.append('programme_capital_commitment')
    if support:
        if 'grant_or_public_support' not in context:
            context.append('grant_or_public_support')
        context.extend(sorted(set(support.values())))
    for clause in matching:
        extension = ROUND_EXTENSION_REPORT.match(' '.join(clause.split()))
        if extension and name_key(extension['issuer']) in names:
            context.append('round_extension_context')
            break
    context.extend(issuer_financial_signals(excerpt, names))
    if opening_corrected or report_corrected or any(prospective_clause(clause) for clause in matching):
        context.append('prospective_or_negated')
    signals = (['early_stage_mention'] if early else []) + context
    if round_mention:
        signals.insert(0, 'round_mention')
        if context:
            return 'mixed_financing_lead', signals
        return ('early_round_lead' if early else 'round_lead'), signals
    if has_contribution or BACKING.search(subjects):
        signals.append('backing_context')
    return ('context' if signals else 'unmatched'), signals


def extension_currency(amount):
    match = EXTENSION_CURRENCY.search(amount)
    if not match:
        return None
    code = match[0].upper()
    return {'US': 'USD', 'AU': 'AUD'}.get(code, code)


def issuer_mixed_transaction_extension(excerpt, names):
    # Bind the immediately following transaction reference to the named issuer's opening.
    wording = EXTENSION_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', ' '.join(excerpt.split())))
    statements = ISSUER_FINANCIAL_BREAK.split(wording, maxsplit=2)
    opening = MIXED_TRANSACTION_OPENING.match(statements[0])
    return (opening is not None and name_key(opening['issuer']) in names and len(statements) > 1
            and MIXED_TRANSACTION_EXTENSION.match(statements[1]) is not None)


def issuer_extension_amounts(excerpt, names):
    """Return literal amount roles, an empty dict for ambiguous totals or None for no match."""
    wording = EXTENSION_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', ' '.join(excerpt.split())))
    if QUOTATION_MARK.search(wording):
        return None
    match = EXPLICIT_EXPANSION.fullmatch(wording) or NUMBERED_EXPANSION.fullmatch(wording)
    if not match or name_key(match['issuer']) not in names:
        return None
    amounts = {key: value for key, value in match.groupdict().items() if key != 'issuer' and value is not None}
    if alternate := amounts.get('alternate_total'):
        primary_code = extension_currency(amounts['expanded_total'])
        alternate_code = extension_currency(alternate)
        if primary_code is None or alternate_code is None or primary_code == alternate_code:
            return {}
    return amounts


def issuer_investor_update(excerpt, names):
    """Recognise a complete named issuer statement about an investor joining its round."""
    wording = ISSUER_FINANCIAL_DATELINE.sub('', ' '.join(excerpt.split()))
    if QUOTATION_MARK.search(wording):
        return False
    update = ISSUER_INVESTOR_UPDATE.fullmatch(wording)
    if not update or name_key(update['issuer']) not in names:
        return False
    if UNCLEAR_INVESTOR_LABEL.search(name_key(update['investor'])):
        return False
    return bool(update['existing'] or re.search(r'[1-9]', update['raised_amount'] or ''))


# One saved passage, one named portfolio company, one explicitly completed
# later action. No cross-sentence pronoun resolution or inferred date/terms.
INVESTOR_LATER_ROUND = re.compile(
    rf"(?P<issuer>{ISSUER_NAME}) was our (?:first|second|third) ever investment as a fund, "
    r"and [1-9][0-9]? months? later (?:they've|they’ve|they have|it has) raised "
    r"(?:a|its) (?:substantial )?(?:pre[- ]seed|seed) round"
    r"(?: to create an? [\w-]+(?: [\w-]+){0,20})?\.?",
    re.I,
)
RETROSPECTIVE_QUALIFIER = re.compile(
    r"\b(?:but|if|unless|would|could|subject to|never|not|instead|reportedly|allegedly|pending|denied|retracted|hypothetical)\b",
    re.I,
)


def investor_later_round(excerpt, names):
    wording = ' '.join(excerpt.split())
    match = INVESTOR_LATER_ROUND.fullmatch(wording)
    return (match is not None and name_key(match['issuer']) in names
            and not RETROSPECTIVE_QUALIFIER.search(wording[match.end('issuer'):]))


# A saved field excerpt from a single investor's portfolio card. Match the
# canonical company path, title and outbound issuer host before surfacing a
# review cue; an investor's reported month is not a round or a close date.
PORTFOLIO_MONTHS = (
    'january', 'february', 'march', 'april', 'may', 'june',
    'july', 'august', 'september', 'october', 'november', 'december',
)
PORTFOLIO_CARD = re.compile(
    rf"(?P<company>{ISSUER_NAME}) \| Invested \| (?P<month>{'|'.join(PORTFOLIO_MONTHS)}) "
    r"(?P<year>(?:19|20)[0-9]{2}) \| Website \| (?P<website>https://[a-z0-9.-]+/?)",
    re.I,
)


def investor_portfolio_backing(excerpt, url, host, names, retrieved_on):
    match = PORTFOLIO_CARD.fullmatch(' '.join(excerpt.split()))
    if not match:
        return False
    page = urlsplit(url)
    company = name_key(match['company'])
    linked_host = website_host(match['website'])
    path = f"/portfolio/{company.replace(' ', '-')}"
    issuer = (host or '').removeprefix('www.')
    if (page.netloc not in ('mseq.vc', 'www.mseq.vc') or page.query or page.fragment
            or company not in names or page.path not in (path, path + '/')
            or issuer in ('', 'mseq.vc') or not linked_host
            or linked_host.removeprefix('www.') != issuer):
        return False
    month = PORTFOLIO_MONTHS.index(match['month'].casefold()) + 1
    return f"{match['year']}-{month:02d}" <= retrieved_on[:7]


# A buyer's exchange filing can compare a secondary purchase with an
# earlier valuation without disclosing new issuer proceeds or a new valuation.
SECONDARY_EXCHANGE_OPENING = re.compile(
    rf'(?P<buyer>{ISSUER_NAME}) \("(?P<buyer_alias>[\w .-]{{1,36}})" or the "Company"\) '
    r'today announces that it has entered into an agreement to acquire secondary shares in '
    rf'(?:(?:[\w-]+ ){{1,5}}service )?(?P<target>{ISSUER_NAME})(?: \([“"](?P<brand>{ISSUER_NAME})[”"]\))? '
    rf'in the amount of (?:approximately )?(?:EUR|USD) {STATED_AMOUNT_NUMBER} (?:mln|million) '
    rf'at the same valuation as (?P<earlier_buyer>{ISSUER_NAME})[’\']s (?:initial|previous) investment '
    rf'in (?P<earlier_target>{ISSUER_NAME}) in [A-Za-z]{{3,9}} (?:19|20)\d{{2}} '
    r'\(the [“"]Transaction[”"] or the [“"]Acquisition[”"]\)\.',
    re.I,
)


def exchange_secondary_opening(excerpt, url, names):
    """Isolate a dated deal *agreement* clause; keep later unrelated cues."""
    ref = urlsplit(url)
    if (ref.hostname, ref.path) != ('view.news.eu.nasdaq.com', '/view') and not (
        ref.hostname == 'attachment.news.eu.nasdaq.com' and re.fullmatch(r'/[a-f0-9]{32,36}', ref.path)
    ):
        return None
    opening, *tail = ISSUER_FINANCIAL_BREAK.split(excerpt.strip(), maxsplit=1)
    match = SECONDARY_EXCHANGE_OPENING.fullmatch(' '.join(opening.split()))
    if not match:
        return None
    target = name_key(match['brand'] or match['target'])
    buyer = name_key(match['buyer'])
    earlier_buyer = name_key(match['earlier_buyer'])
    # Only strip the buyer's ordinary legal suffix, not a different acquirer.
    if (target not in names or name_key(match['earlier_target']) != target
            or earlier_buyer not in (buyer, re.sub(r' (?:ltd|limited|inc)$', '', buyer), name_key(match['buyer_alias']))
            or buyer in names):
        return None
    remainder = tail[0] if tail else ''
    if re.match(r'\s*(?:correction|clarification|retraction)\b', remainder, re.I):
        return None
    return remainder


# An editor's note can qualify the amount stated in the issuer opening.
# This narrow saved-excerpt witness routes the two amounts to review only.
ISSUER_PARTIAL_CLOSE_DATELINE = re.compile(
    r'^[A-Z][A-Z ]{1,30} [0-2][0-9]:[0-5][0-9] [A-Z]{2,4} & '
    r'[A-Z][A-Z ]{1,30} [0-2][0-9]:[0-5][0-9] [A-Z]{2,4} '
    r'[0-9]{1,2} [A-Z][a-z]{2,8}, (?:19|20)[0-9]{2} [—–-] '
)
USD_MILLION = r'USD ?(?P<{name}>[0-9]{{1,7}}(?:[.][0-9]{{1,3}})?) million'
ISSUER_PARTIAL_CLOSE_OPENING = re.compile(
    rf'(?P<issuer>{ISSUER_NAME})(?:, (?:a|an|the) [^,.!?;:]{{1,140}},)?'
    rf' (?:today )?announced that it has secured a {SERIES.pattern} funding round of '
    + USD_MILLION.format(name='announced')
    + r'(?:, (?:making it the latest [A-Za-z ]{3,72} tech unicorn )?'
    r'at a valuation of USD ?[0-9]{1,7}(?:[.][0-9]{1,3})? (?:million|billion))?[.]',
    re.I,
)
ISSUER_PARTIAL_CLOSE_NOTE = re.compile(
    r'The first close of ' + USD_MILLION.format(name='completed')
    + r' has completed[.] The round is expected to fully close later '
    r'(?:this year|in the year) subject to regulatory approvals[.]',
    re.I,
)


def issuer_partial_close_pending_approval(excerpt, names):
    body = ' '.join(excerpt.split())
    body = ISSUER_PARTIAL_CLOSE_DATELINE.sub('', ISSUER_FINANCIAL_DATELINE.sub('', body))
    opening, marker, note = body.partition(' Notes to Editors ')
    if not marker:
        return False
    entity = ISSUER_PARTIAL_CLOSE_OPENING.fullmatch(opening)
    partial = ISSUER_PARTIAL_CLOSE_NOTE.fullmatch(note)
    if not entity or not partial or name_key(entity['issuer']) not in names:
        return False
    # Parse only to reject inverted/zero numbers; never expose these as
    # verified proceeds or infer the date, status or nature of the remainder.
    return Decimal('0') < Decimal(partial['completed']) < Decimal(entity['announced'])


JIGSPACE_HYPERDRIVE_URL = 'https://moonshotspace.co/2018/10/mission-accomplished-hyperdrive-cohort-1/'
JIGSPACE_HYPERDRIVE_TERMS = 'dbe6ef876af927e593f46759ec7f2bdc29a93c829e8bf6ba6c8233e080abf369'


def retain_jigspace_hyperdrive_context(observations, host, names):
    if host != 'www.jig.com' or 'jigspace' not in names:
        return
    # The cohort terms do not name a company in the same sentence. Require
    # the exact publisher's named heading in the same dated capture batch.
    saved = [
        o for o in observations
        if o['url'] == JIGSPACE_HYPERDRIVE_URL and o['acquisition'] == 'page_excerpt'
        and not o.get('dates') and 'coverage_listing' not in o
    ]
    member_days = {o['retrieved_on'] for o in saved if ' '.join(o['excerpt'].split()) == 'JigSpace'}
    for observation in saved:
        if (observation['bucket'] == 'unmatched' and observation['retrieved_on'] in member_days
                and digest(' '.join(observation['excerpt'].split()).encode()) == JIGSPACE_HYPERDRIVE_TERMS):
            observation.update(bucket='context', signals=['accelerator_cohort_safe_context'])


def saved_results(captures, host, names, *, reviewed_rounds=None, reviewed_articles=None):
    if not isinstance(captures, list) or len(captures) > 32:
        raise ValueError('Expected at most 32 saved captures per company')
    documents = defaultdict(dict)
    for capture in captures:
        fields(capture, ('url', 'excerpt', 'acquisition', 'retrieved_on'), ('dates', 'coverage_listing'))
        url = source_url(capture['url'])
        document_url = site_url(url)
        excerpt = text(capture['excerpt'], 'saved excerpt', 1500)
        acquisition = capture['acquisition']
        if acquisition not in ('page_excerpt', 'reviewer_paraphrase', 'search_result'):
            raise ValueError('Expected saved page, reviewer paraphrase or search result provenance')
        date_observation(capture['retrieved_on'], full_day=True)
        dates = fields(capture.get('dates', {}), (), ('published', 'announced', 'closed'))
        if dates and acquisition == 'search_result':
            raise ValueError('Date observations require saved document evidence')
        observation = dict(capture)
        if 'coverage_listing' in capture:
            if acquisition == 'search_result' or 'dates' in capture:
                raise ValueError('Coverage listings require a saved index capture with dates only in listed_on')
            listing = fields(capture['coverage_listing'], ('article_url',), ('listed_on',))
            article_url = source_url(listing['article_url'])
            if site_url(article_url) == document_url:
                raise ValueError('A coverage listing needs a separate article URL')
            observation['coverage_listing'] = {'article_url': article_url}
            if 'listed_on' in listing:
                observation['coverage_listing']['listed_on'] = date_observation(listing['listed_on'])
            # The index supplies discovery context. The article needs its own capture.
            bucket, signals = 'context', ['coverage_listing']
        else:
            issuer_excerpt = acquisition == 'page_excerpt' and website_host(url) == host
            amounts = issuer_extension_amounts(excerpt, names) if issuer_excerpt else None
            if amounts is not None:
                bucket, signals = 'context', ['round_extension_context']
                if amounts:
                    observation['round_extension_amounts'] = amounts
                else:
                    signals.append('ambiguous_extension_total')
            else:
                reviewed_round = reviewed_rounds.get(url) if reviewed_rounds and acquisition == 'page_excerpt' else None
                reviewed_article = reviewed_articles.get(url) if reviewed_articles and acquisition == 'page_excerpt' else None
                facility_lead = issuer_facility_lead(excerpt, names) if issuer_excerpt else None
                secondary_remainder = exchange_secondary_opening(excerpt, url, names) if acquisition == 'page_excerpt' else None
                bucket, signals = classify(
                    secondary_remainder if secondary_remainder is not None else facility_lead or excerpt,
                    names, reviewed_round=reviewed_round, reviewed_article=reviewed_article,
                    search_result=acquisition == 'search_result', issuer_source=website_host(url) == host,
                )
                if (issuer_excerpt and bucket == 'context' and 'debt_or_secondary' in signals
                        and 'round_extension_context' not in signals
                        and issuer_mixed_transaction_extension(excerpt, names)):
                    signals.append('round_extension_context')
                if secondary_remainder is not None:
                    signals = list(dict.fromkeys([*signals, 'debt_or_secondary', 'secondary_purchase_agreement']))
                    bucket = 'mixed_financing_lead' if 'round_mention' in signals else 'context'
                if facility_lead is not None and 'debt_or_secondary' not in signals:
                    signals.append('debt_or_secondary')
                    bucket = 'mixed_financing_lead' if 'round_mention' in signals else 'context'
                if (issuer_excerpt and reviewed_round is not None and bucket == 'unmatched'
                        and cited_first_person_round_and_total(excerpt, names, reviewed_round)):
                    bucket, signals = 'mixed_financing_lead', ['round_mention', 'cumulative_capital_context']
                if issuer_excerpt and issuer_partial_close_pending_approval(excerpt, names):
                    bucket = 'mixed_financing_lead'
                    signals = list(dict.fromkeys([
                        'round_mention', *signals, 'partial_close_pending_approval',
                    ]))
                if (issuer_excerpt and ('round_mention' in signals or signals == ['backing_context'])
                        and 'prospective_or_negated' not in signals
                        and issuer_round_includes_prior_investments(excerpt, names)):
                    bucket = 'mixed_financing_lead'
                    signals = list(dict.fromkeys([
                        'round_mention', *(signal for signal in signals if signal != 'backing_context'),
                        'cumulative_capital_context', 'round_includes_prior_investments',
                    ]))
                if (issuer_excerpt and bucket == 'unmatched'
                        and issuer_milestone_includes_injection(excerpt, names)):
                    bucket, signals = 'context', [
                        'cumulative_capital_context', 'included_cash_injection_context',
                    ]
                cited_valuation = ISSUER_CITED_VALUATION_CONTEXT.get(url) if issuer_excerpt else None
                if cited_valuation and bucket == 'unmatched':
                    attribution, published_on, excerpt_sha, qualifier = cited_valuation
                    if (reviewed_round == attribution and attribution[0] in names
                            and dates.get('published') == published_on
                            and digest(' '.join(excerpt.split()).encode()) == excerpt_sha):
                        bucket, signals = 'context', ['valuation', qualifier]
                round_with_valuation = ISSUER_ROUND_WITH_VALUATION.get(url) if issuer_excerpt else None
                if (bucket == 'context' and signals == ['valuation'] and round_with_valuation
                        and round_with_valuation[0] in names
                        and digest(' '.join(excerpt.split()).encode()) == round_with_valuation[1]):
                    bucket, signals = 'round_lead', ['round_mention', 'valuation']
                unnamed_close = ISSUER_UNNAMED_CLOSE_WITH_VALUATION.get(url) if issuer_excerpt else None
                if (unnamed_close and unnamed_close[0] in names
                        and (bucket == 'unmatched' or (bucket == 'context' and signals == ['valuation']))
                        and digest(' '.join(excerpt.split()).encode()) in unnamed_close[1]):
                    bucket, signals = 'round_lead', ['round_mention', 'valuation', 'issuer_unnamed_round']
                signed_agreement = ISSUER_SIGNED_ROUND_AGREEMENTS.get(url) if issuer_excerpt else None
                if (signed_agreement and signed_agreement[0] in names
                        and (bucket == 'unmatched' or (bucket == 'context'
                             and signals in (['valuation'], ['valuation', 'backing_context'])))
                        and digest(' '.join(excerpt.split()).encode()) in signed_agreement[1]):
                    bucket, signals = 'round_lead', ['round_mention', 'valuation', 'issuer_signed_round_agreement']
                uipath = UIPATH_SERIES_C_DISCLOSURES.get(url) if issuer_excerpt else None
                if (bucket == 'context' and signals == ['valuation', 'backing_context'] and uipath
                        and 'uipath' in names and host == 'ir.uipath.com'
                        and digest(' '.join(excerpt.split()).encode()) == uipath[0]):
                    bucket, signals = 'round_lead', list(uipath[1])
                prior_round = ISSUER_PRIOR_ROUND_REFERENCE_ONLY.get(url) if issuer_excerpt else None
                if (bucket == 'round_lead' and signals == ['round_mention'] and prior_round
                        and prior_round[0] in names
                        and digest(' '.join(excerpt.split()).encode()) == prior_round[1]):
                    bucket, signals = 'context', ['round_extension_context', 'prior_round_amount_context']
                bound = ISSUER_FINANCING_EXCERPTS.get(url) if issuer_excerpt else None
                if (bound and bound[0] in names
                        and (bucket == 'unmatched' or signals == ['backing_context'])):
                    pinned = bound[1].get(digest(' '.join(excerpt.split()).encode()))
                    if pinned:
                        bucket, pinned_signals = pinned
                        signals = list(pinned_signals)
                if acquisition == 'page_excerpt':
                    localized = LOCALIZED_WIRE_CURRENCY_CONTEXT.get(url)
                    if (bucket == 'unmatched' and localized and localized[0] in names
                            and localized[1] == host
                            and digest(' '.join(excerpt.split()).encode()) == localized[2]):
                        bucket, signals = 'context', ['localized_wire_currency_context']
                    reviewed_wire = brightai_wire_financing(excerpt, url, host, names)
                    if reviewed_wire is not None:
                        bucket, wire_signals = reviewed_wire
                        signals = list(wire_signals)
                    covariant = covariant_financing_excerpt(excerpt, url, host, names)
                    if covariant is not None:
                        bucket, covariant_signals = covariant
                        signals = list(covariant_signals)
                prize = ORGANISER_PRIZE_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and prize and prize[0] in names and prize[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in prize[2]):
                    bucket, signals = 'context', ['organiser_prize_context']
                archive = ARCHIVED_SEED_RETROSPECTIVES.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and archive and archive[0] in names and archive[1] == host
                        and digest(' '.join(excerpt.split()).encode()) == archive[2]):
                    bucket, signals = 'early_round_lead', [
                        'round_mention', 'early_stage_mention', 'archived_issuer_retrospective',
                    ]
                retrospective = ISSUER_HOMEPAGE_ROUND_RETROSPECTIVES.get(url) if issuer_excerpt else None
                if (bucket == 'unmatched' and retrospective and retrospective[0] in names
                        and retrospective[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in retrospective[2]):
                    bucket, signals = 'context', ['issuer_homepage_round_retrospective']
                tranche = ISSUER_FINAL_TRANCHE_CONTEXT.get(url) if issuer_excerpt else None
                if (bucket == 'unmatched' and tranche and tranche[0] in names
                        and tranche[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in tranche[2]):
                    bucket, signals = 'context', ['issuer_final_tranche_context']
                lower_bound = ISSUER_FINANCING_LOWER_BOUND_CONTEXT.get(url) if issuer_excerpt else None
                if (bucket == 'unmatched' and lower_bound and lower_bound[0] in names
                        and lower_bound[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in lower_bound[2]):
                    bucket, signals = 'context', ['issuer_financing_lower_bound_context']
                untyped_raise = ISSUER_RAISE_UNSPECIFIED_STAGE_CONTEXT.get(url) if issuer_excerpt else None
                if (bucket == 'unmatched' and untyped_raise and untyped_raise[0] in names
                        and untyped_raise[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in untyped_raise[2]):
                    bucket, signals = 'context', ['issuer_raise_unspecified_stage_context']
                first_close = ISSUER_FIRST_CLOSE_CONTEXT.get(url) if issuer_excerpt else None
                if (bucket in ('unmatched', 'context') and first_close
                        and first_close[0] in names and first_close[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in first_close[2]):
                    bucket, signals = 'context', [*signals, 'issuer_first_close_context']
                university = UNIVERSITY_FUNDRAISING_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and university and university[0] in names and university[1] == host
                        and digest(' '.join(excerpt.split()).encode()) == university[2]):
                    bucket, signals = 'context', ['university_fundraising_context']
                memo = INVESTOR_MEMO_BACKING.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and memo and memo[0] in names
                        and (host or '').removeprefix('www.') == memo[1] and ' '.join(excerpt.split()) == memo[2]):
                    bucket, signals = 'context', ['investor_memo_backing']
                jigspace_prior = JIGSPACE_INVESTOR_PRIOR_FINANCING.get(url) if acquisition == 'page_excerpt' else None
                if (jigspace_prior and (bucket == 'unmatched' or signals == ['backing_context'])
                        and 'jigspace' in names and (host or '').removeprefix('www.') == 'jig.com'
                        and digest(' '.join(excerpt.split()).encode()) == jigspace_prior):
                    bucket, signals = 'context', ['investor_prior_financing_context']
                founder_prior = FOUNDER_PRIOR_FINANCING_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and founder_prior and founder_prior[0] in names
                        and (host or '').removeprefix('www.') == founder_prior[1]
                        and digest(' '.join(excerpt.split()).encode()) == founder_prior[2]):
                    bucket, signals = 'context', ['founder_prior_financing_context']
                financing = INVESTOR_UNTYPED_FINANCING_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and financing and financing[0] in names and financing[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in financing[2]):
                    bucket, signals = 'context', ['investor_untyped_financing_context']
                alumni = ACCELERATOR_ALUMNI_FINANCING_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and alumni and alumni[0] in names and alumni[1] == host
                        and digest(' '.join(excerpt.split()).encode()) == alumni[2]):
                    bucket, signals = 'context', ['accelerator_alumni_financing_context']
                investor_total = INVESTOR_ANNOUNCED_ROUND_TOTALS.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'context' and signals == ['backing_context'] and investor_total
                        and investor_total[0] in names and investor_total[1] == host
                        and digest(' '.join(excerpt.split()).encode()) in investor_total[2]):
                    bucket, signals = 'round_lead', ['round_mention', 'investor_announced_round_total']
                arena_grant = AMBER_ARENA_GRANT_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and arena_grant and 'amber electric' in names
                        and host == 'www.amber.com.au'
                        and digest(' '.join(excerpt.split()).encode()) == arena_grant[0]):
                    bucket, signals = 'context', ['grant_or_public_support', arena_grant[1]]
                completion = INVESTOR_ROUND_COMPLETION_CONTEXT.get(url) if acquisition == 'page_excerpt' else None
                if (bucket == 'unmatched' and completion and completion[0] in names and completion[1] == host
                        and digest(' '.join(excerpt.split()).encode()) == completion[2]):
                    bucket, signals = 'context', ['investor_round_completion_context']
                if (acquisition == 'page_excerpt' and bucket == 'unmatched'
                        and investor_portfolio_backing(excerpt, url, host, names, capture['retrieved_on'])):
                    bucket, signals = 'context', ['investor_portfolio_backing']
                if (acquisition == 'page_excerpt' and bucket == 'context'
                        and signals == ['backing_context'] and investor_later_round(excerpt, names)):
                    bucket, signals = 'early_round_lead', [
                        'round_mention', 'early_stage_mention', 'investor_retrospective_later_round',
                    ]
                if (issuer_excerpt and bucket == 'context' and 'backing_context' in signals
                        and issuer_investor_update(excerpt, names)):
                    signals.append('existing_round_investor_update')
        observation.update(bucket=bucket, signals=signals)
        if dates:
            observation['dates'] = {label: date_observation(day) for label, day in dates.items()}
        # Collapse repeated URL hits while keeping distinct captures and source assertions.
        documents[document_url][observation_key(observation)] = observation

    results = []
    for url, observations in documents.items():
        if url == site_url(JIGSPACE_HYPERDRIVE_URL):
            retain_jigspace_hyperdrive_context(observations.values(), host, names)
        ordered = sorted(observations.values(), key=lambda item: (
            BUCKETS.index(item['bucket']), item['acquisition'] == 'search_result', observation_key(item),
        ))
        results.append({'url': url, 'on_issuer_host': website_host(url) == host,
                        'bucket': ordered[0]['bucket'], 'observations': ordered, 'review_required': True})
    return sorted(results, key=lambda item: (
        BUCKETS.index(item['bucket']), item['observations'][0]['acquisition'] == 'search_result',
        not item['on_issuer_host'], item['url'],
    ))


def observation_key(value):
    # A stable key preserves distinct provenance even if their text agrees.
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def next_action(fields):
    early = fields['early_financing']
    if 'conflict' in (early, fields['rounds']):
        return 'reconcile_financing_sources'
    if early in ('unsearched', 'searched_unknown'):
        return 'search_early_history'
    if early == 'candidate':
        return 'review_saved_leads'
    return early


def reviewed_round_sources(record, host, catalogue, queue):
    """Bind first-person review cues to unambiguous reviewed issuer citations."""
    if not record or website_host(site_url(record.get('website'))) != host:
        return {}, {}
    name = record['name']
    if any(
        other['name'] != name and (other_host := website_host(site_url(other.get('website'))))
        and other_host.removeprefix('www.') == host.removeprefix('www.')
        for other in (*catalogue.values(), *queue.values())
    ):
        return {}, {}
    citations, wire_citations = defaultdict(list), defaultdict(list)
    article = REVIEWED_ISSUER_ARTICLES.get(name)
    attested_sources = [article['round_source']] if article else []
    if article and article.get('replacement_round_source'):
        attested_sources.append(article['replacement_round_source'])
    def document_key(url):
        ref = urlsplit(url)
        return ref.netloc.removeprefix('www.'), ref.path

    wire_documents = {document_key(url) for url in attested_sources}
    article_document = document_key(article['url']) if article else None
    linked_wire_citations, article_citations = [], []
    for company in catalogue.values():
        rounds = company.get('funding_rounds')
        if not isinstance(rounds, list):
            continue
        for event in rounds:
            if not isinstance(event, dict):
                continue
            source = event.get('source')
            page = site_url(source)
            if page and (wire := urlsplit(page)).hostname in ('businesswire.com', 'www.businesswire.com'):
                if release := BUSINESS_WIRE_RELEASE.fullmatch(wire.path):
                    # Alternative paths, query strings and fragments can cite the same release.
                    wire_citations[release[1]].append((source, company['name'], event.get('stage')))
            if website_host(page) == host and urlsplit(page).path != '/':
                # Group fragments to check ambiguity. Attribution still requires the recorded URL.
                citations[page].append((source, company['name'], event.get('stage')))
            if article and page:
                document = document_key(page)
                if document in wire_documents:
                    linked_wire_citations.append((company['name'], event))
                if document == article_document:
                    article_citations.append((source, company['name'], event))
    results = {}
    for linked_rounds in citations.values():
        if len(linked_rounds) != 1:
            continue
        source, owner, stage = linked_rounds[0]
        if owner == name and isinstance(stage, str) and SERIES.fullmatch(stage):
            results[source] = (name_key(name), name_key(stage))
    for linked_rounds in wire_citations.values():
        if len(linked_rounds) != 1:
            continue
        source, owner, stage = linked_rounds[0]
        if (owner == name and isinstance(stage, str) and re.fullmatch(SEED_STAGE, stage, re.I)
                and not (urlsplit(source).query or urlsplit(source).fragment)):
            results[source] = (name_key(name), name_key(stage))
    articles = {}
    if len(linked_wire_citations) == 1:
        owner, event = linked_wire_citations[0]
        expected = {'id': article['round_id'], 'stage': article['stage'], **article.get('round_terms', {})}
        url = article['url']
        source = event.get('source')
        source_matches = source == article['round_source'] and not article_citations
        if source == article.get('replacement_round_source') and len(article_citations) == 1:
            prior_source, prior_owner, prior = article_citations[0]
            source_matches = (prior_source == url and prior_owner == name
                              and all(prior.get(key) == value
                                      for key, value in article['preceding_round'].items()))
        if (owner == name and source_matches and all(event.get(key) == value for key, value in expected.items())
                and website_host(url) == host):
            articles[url] = (name_key(name), name_key(article['stage']), article)
    return results, articles


def prepare_funding_review(report, overlay, manifest_path, alias_evidence):
    raw = read_bytes(manifest_path)
    request = fields(load_json(raw), ('version', 'revision', 'plan_id', 'companies'))
    if (type(request['version']) is not int or request['version'] != 1
            or any(request[key] != report[key] for key in ('revision', 'plan_id'))):
        raise ValueError('Funding review must match the exact inventory plan and revision')
    overlay_bytes = read_input(overlay)
    if digest(overlay_bytes) != report['input_hashes']['overlay_sha256']:
        raise ValueError('Funding review overlay bytes have changed')
    catalogue = {row['name']: row for row in load_json(overlay_bytes)['startups']}
    rows = {row['name']: row for row in report['queue']}
    owners = {name_key(name) for name in rows}
    companies = request['companies']
    if not isinstance(companies, list) or not 1 <= len(companies) <= 4:
        raise ValueError('Funding review accepts one to four companies')
    entries = {}
    for company in companies:
        fields(company, ('name', 'captures'), ('former_names',))
        name = text(company['name'], 'funding review company', 256)
        row = rows.get(name)
        if name in entries or not row or row['fields']['identity'] not in ('reviewed', 'published'):
            raise ValueError('Funding review needs one exact, reviewed company identity per entry')
        record = catalogue.get(name, {})
        host = website_host(site_url(row.get('website') or record.get('website')))
        if not host:
            raise ValueError('Funding review needs the reviewed official website')
        aliases, held = former_names(company.get('former_names', []), name, host, owners, alias_evidence)
        action = next_action(row['fields'])
        searches = []
        if action == 'search_early_history':
            searches = [{'name': name, 'site': host, 'terms': EARLY_TERMS}]
            searches.extend({'name': alias['name'], 'terms': EARLY_TERMS, 'identity_source': alias['source_url']}
                            for alias in aliases)
        captures = company['captures']
        reviewed_rounds, reviewed_articles = reviewed_round_sources(record, host, catalogue, rows)
        results = saved_results(
            captures, host, [name_key(name), *(name_key(alias['name']) for alias in aliases)],
            reviewed_rounds=reviewed_rounds, reviewed_articles=reviewed_articles,
        )
        entries[name] = {
            'name': name, 'official_host': host, 'action': action, 'searches': searches,
            'prior_rounds': row['fields']['rounds'], 'prior_early_financing': row['fields']['early_financing'],
            'former_names': aliases, 'captures': len(captures), 'repeated_url_hits': len(captures) - len(results),
            'unique_urls_by_bucket': {bucket: sum(result['bucket'] == bucket for result in results) for bucket in BUCKETS},
            'results': results,
        }
        if held:
            entries[name]['held_former_names'] = held
    return {'manifest_sha256': digest(raw), 'external_source_population': 'unknown',
            'review_required': True, 'companies': [entries[name] for name in sorted(entries)]}
