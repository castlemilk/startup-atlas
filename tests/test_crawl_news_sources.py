"""The news frontier registry: shape, membership and traversal parity.

The crawl's news mode reads ``data/startup-news-sources.json`` only.
Until #536 the frontier was four company newsrooms (unchanged since
13 Nov 2026), so trade press — where most Australian rounds are
actually reported — was structurally unreachable. These tests pin the
registry shape the collector consumes, the trade-press membership,
and that ``crawl_startup_news`` traverses a publication listing
exactly the way it traverses a company newsroom: same-host funding
links followed, everything else left alone, candidates unreviewed.
No URL is fetched; transports are fixtures.
"""
import importlib.util
import io
import json
from pathlib import Path
import types
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('crawl_news_sources', ROOT / 'scripts/crawl.py')
crawl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crawl)
REGISTRY = json.loads((ROOT / 'data/startup-news-sources.json').read_text())

NEWSROOMS = [
    {'id': 'canva-news', 'name': 'Canva', 'url': 'https://www.canva.com/newsroom/news/'},
    {'id': 'airwallex-news', 'name': 'Airwallex', 'url': 'https://www.airwallex.com/global/newsroom'},
    {'id': 'bugcrowd-news', 'name': 'Bugcrowd', 'url': 'https://www.bugcrowd.com/about/press-releases/'},
    # Morse Micro was one of the original four newsrooms but was
    # removed on 2026-12-01 (UTC): its website terms explicitly
    # prohibit robots/page-scraping, so it sits on a source-use hold
    # in #213 and must not be an active crawl source. The hold is
    # pinned by SourceUseHoldTests below.
]
ADDED_NEWSROOMS = [
    # #82 registry expansion, verified live on the companies' own
    # domains (matching data/startup-research.json websites) on
    # 2026-12-01: Culture Amp's page is titled "News, insights and
    # updates — The latest in product and company news", and Q-CTRL's
    # "News and Updates" page carries its 12 Nov 2026 Series C press
    # release — the round the GDELT evaluation on #82 missed.
    {'id': 'culture-amp-news', 'name': 'Culture Amp',
     'url': 'https://www.cultureamp.com/company/newsroom'},
    {'id': 'q-ctrl-news', 'name': 'Q-CTRL', 'url': 'https://q-ctrl.com/blog'},
    # Second #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Emesent's page is titled "News" and FloodMapp's
    # "News | Floodmapp" page lists its press coverage and releases.
    {'id': 'emesent-news', 'name': 'Emesent',
     'url': 'https://www.emesent.com/news'},
    {'id': 'floodmapp-news', 'name': 'FloodMapp',
     'url': 'https://www.floodmapp.com/news'},
    # Third #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): PsiQuantum's page is titled "News — PsiQuantum"
    # ("PsiQuantum in the news — the latest news and updates from
    # PsiQuantum"), and Cauldron's "Cauldron | News" page carries
    # its own press releases, including its $13.25M Series A2
    # announcement. Gilmour Space and Quantum Brilliance were
    # checked and deliberately not added: both are on source-use
    # holds in #213.
    {'id': 'psiquantum-news', 'name': 'PsiQuantum',
     'url': 'https://www.psiquantum.com/news'},
    {'id': 'cauldron-news', 'name': 'Cauldron',
     'url': 'https://www.cauldronferm.com/news'},
    # Fourth #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Advanced Navigation's listing is titled "News"
    # ("News | Advanced Navigation", paginated at /news/page/2/)
    # and carries its own releases including its US$110M Series C
    # announcement (17 Mar 2026, led by Airtree); Diraq's listing
    # is titled "Latest news about Diraq's silicon spin qubits"
    # and carries its own releases including its USD $15M
    # Series A-2 announcement. Loam Bio and Eucalyptus were
    # checked and deliberately not added: neither publishes a
    # single newsroom listing on its own domain (Loam splits
    # posts across /resources/ and /blog/; Eucalyptus publishes
    # only /blog/ and /research/ articles).
    {'id': 'advanced-navigation-news', 'name': 'Advanced Navigation',
     'url': 'https://www.advancednavigation.com/news'},
    {'id': 'diraq-news', 'name': 'Diraq',
     'url': 'https://www.diraq.com/newsdesk'},
    # Fifth #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Arkeus's listing is titled "News | Arkeus" and
    # carries its own releases and raise coverage, including its
    # A$25 million Series A; Arlula's listing is titled "Arlula
    # News & Updates" and carries its own announcement "Arlula
    # Raises $3.4m to Reshape Earth Observation Data
    # Infrastructure". Go1, JigSpace, Accelo, Amber Electric and
    # Cortical Labs were checked and deliberately not added: none
    # serves a newsroom listing at /news on its own domain (404,
    # or releases distributed only via PR Newswire in Go1's case).
    {'id': 'arkeus-news', 'name': 'Arkeus',
     'url': 'https://arkeus.com/news'},
    {'id': 'arlula-news', 'name': 'Arlula',
     'url': 'https://www.arlula.com/news'},
    # Sixth #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): AgriDigital's News category exposes direct article
    # links, unlike the /news section navigation. August Robotics' listing is
    # titled "August Robotics | News" and carries its own releases
    # including "August Robotics raises $30M Series B to accelerate
    # autonomous construction robotics". AskNicely and Archistar
    # were checked and deliberately not added: neither serves a
    # newsroom listing on its own domain (AskNicely's /blog
    # redirects to a customer-experience resource hub; Archistar
    # serves only a /blog publication).
    {'id': 'agridigital-news', 'name': 'AgriDigital',
     'url': 'https://www.agridigital.io/blog-categories/news'},
    {'id': 'august-robotics-news', 'name': 'August Robotics',
     'url': 'https://augustrobotics.com/news'},
    # Seventh #82 expansion, verified live on 2026-12-01 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Baraja's official blog ("Inner Circle") lists its
    # press releases, including the Veoneer investment release
    # (3 Jan 2023) and the TIER IV MOU release (5 Jan 2023);
    # SunDrive's "News Page | Latest News" carries entries to
    # 9 Nov 2026, including ARENA A$25.3M funding coverage
    # (Nov 2025) and its own releases. Athena Home Loans and
    # Abridge were checked and deliberately not added: Athena's
    # articles sit under /learn/ with no single newsroom listing,
    # and Abridge's press filter was the weaker candidate this
    # round.
    {'id': 'baraja-news', 'name': 'Baraja',
     'url': 'https://www.baraja.com/en/blog'},
    {'id': 'sundrive-news', 'name': 'SunDrive',
     'url': 'https://www.sundrivesolar.com/news'},
    {'id': 'uluu-news', 'name': 'ULUU', 'url': 'https://www.uluu.com.au/press'},
    # Eighth #82 expansion, verified live on 2026-12-01 (UTC) on the
        # companies' own domains (matching data/startup-research.json
        # websites): ULUU's listing is titled "Press" and carries its
        # own releases including "Uluu attracts $16m to scale
        # world-first plastic alternative" (its Series A announcement);
        # Skykraft's listing is titled "News | Skykraft" and carries
        # its own releases including its FAA director appointment
        # release; Andromeda Robotics' listing is titled "News about
        # Abi and our industry | Andromeda" (heading "News & Insights")
        # and carries its own announcements and funding coverage.
        {'id': 'skykraft-news', 'name': 'Skykraft',
              'url': 'https://www.skykraft.com.au/news'},
        {'id': 'andromeda-robotics-news', 'name': 'Andromeda Robotics',
              'url': 'https://andromedarobotics.ai/news'},
    # Ninth #82 expansion, verified on the companies' own domains
    # (matching data/startup-research.json websites): Endua's
    # listing (titled "Endua hydrogen technology | News", heading
    # "Latest news") was read live on 2026-12-02 and carries its
    # own press releases, including its CSIRO India-Australia TCC
    # grant release (24 Nov 2026); MGA Thermal's listing is titled
    # "MGA Thermal News & Resources | Industrial Heat" and carries its own releases,
    # including "Energy Storage Innovator MGA Thermal Secures
    # AUD $17M to Accelerate Decarbonisation of Heavy Industry"
    # (13 Mar 2026). Loam Bio, Cortical Labs, JigSpace, Go1,
    # Carbonaught and Goterra were checked and deliberately not
    # added: Loam Bio's and Carbonaught's /news redirect to their
    # homepages, Cortical Labs' and JigSpace's /news return 404,
    # Go1's newsroom is a third-party coverage listing with no
    # entries after 2021, and Goterra's /news did not resolve.
    {'id': 'endua-news', 'name': 'Endua',
     'url': 'https://www.endua.com/news'},
    {'id': 'mga-thermal-news', 'name': 'MGA Thermal',
     'url': 'https://mgathermal.com/newsroom/all'},
    # Tenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): AdvanCell's listing is titled "AdvanCell | Cancer
    # Research & Treatment News" and carries its own releases,
    # including "AdvanCell Closes US $315 Million Oversubscribed
    # Series D Financing" (15 Jul 2026); ENA Respiratory's listing
    # is titled "News – ENA Respiratory" (heading "Press Releases")
    # and carries its own releases, including its AUD $2,980,000
    # Biointelect Venturer funding announcement (1 Sep 2026).
    # Abyss Solutions, Terria, StrongRoom AI and 90 Seconds were
    # checked and deliberately not added: Abyss's /news redirects
    # to its homepage, Terria's /news is an "Insights" blog,
    # StrongRoom AI's /news is a mixed blog with no entries after
    # Feb 2025, and 90 Seconds' /news redirects to its blog.
    {'id': 'advancell-news', 'name': 'AdvanCell',
     'url': 'https://www.advancell.com.au/news'},
    {'id': 'ena-respiratory-news', 'name': 'ENA Respiratory',
     'url': 'https://enarespiratory.com/news'},
    # Eleventh #82 expansion, verified live on 2026-12-02 on the
    # company's own domain (matching data/startup-research.json
    # website): Tiliter's listing is titled "News | Tiliter"
    # (heading "News & announcements — Launches, partnerships and
    # milestones from Tiliter") and carries its own dated releases,
    # including its Google for Startups Accelerator selection
    # (31 Aug 2026) and its Cleensight launch (3 Mar 2026). Eyes of
    # AI, Fluency, Bower and Rainstick were checked and deliberately
    # not added: Eyes of AI's /news is a mixed press roundup dominated
    # by external links, Fluency's /news ("Fluency in the News") links
    # out to external coverage only, Bower's /news returns 404, and
    # Rainstick's /news could not be verified (HTTP 429).
    {'id': 'tiliter-news', 'name': 'Tiliter',
     'url': 'https://www.tiliter.com/news'},
    # Twelfth #82 expansion, verified live on 2026-12-02 on the
    # company's own domain (matching data/startup-research.json
    # website): JigSpace's blog listing is titled "JigSpace Blog:
    # Cutting-Edge AR Insights for Business Growth" and carries its
    # own dated company announcements, including "Announcing our
    # AUD$6 million Series A funding" (30 Jun 2021) and its 2025
    # Year in Review (11 Dec 2025). An earlier slice checked only
    # JigSpace's /news (404); the listing is the blog, the same
    # shape as Q-CTRL's /blog entry above. Go1 was re-checked and
    # still not added: no first-party newsroom listing could be
    # verified — its releases run through PR Newswire. Loam Bio
    # remains not added for the fourth-expansion reason (posts
    # split across /resources/ and /us/resources/, no single
    # newsroom listing).
    {'id': 'jigspace-news', 'name': 'JigSpace',
     'url': 'https://www.jig.com/blog'},
    # Thirteenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Amber Electric's footer-linked Media Centre is
    # titled "Amber Media Centre | Latest News and Updates" and
    # lists dated media coverage. Brighte's media route is excluded
    # under the existing website source-use hold (#926).
    # Cortical Labs' nav-linked Press page describes
    # itself as the "Cortical Labs newsroom" and lists dated press
    # releases; CoinJar's footer-linked Press page ("Read about
    # CoinJar in the press") lists dated coverage; Lorikeet's blog
    # ("The Perch") has a Company News filter and carries its own
    # funding announcement ("Why we've raised another $11m").
    # Athena Home Loans, Askable and Eucalyptus were checked and
    # deliberately not added: Athena has no newsroom (its /learn
    # index's newest news-tagged item is from Feb 2024), Askable's
    # only dated listing is a product changelog (its blog carries
    # research-method articles only), and Eucalyptus has no
    # news/press/media page at all (its blog is health education).
    {'id': 'amber-electric-news', 'name': 'Amber Electric',
     'url': 'https://www.amber.com.au/media-centre'},
    {'id': 'cortical-labs-news', 'name': 'Cortical Labs',
     'url': 'https://www.corticallabs.com/press/'},
    {'id': 'coinjar-news', 'name': 'CoinJar',
     'url': 'https://www.coinjar.com/au/press'},
    {'id': 'lorikeet-news', 'name': 'Lorikeet',
     'url': 'https://www.lorikeetcx.ai/blog'},
    # Fourteenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Stripe's listing is titled "Stripe Newsroom: The
    # Latest News & Announcements"; Revolut's "News and Media"
    # listing carries its own dated corporate releases, including
    # "Revolut completes fundraising process establishing $115
    # billion valuation" (4 Nov 2026); Attio's blog carries its own
    # funding announcements under Company, including "Attio raises
    # $52m Series B" (Aug 2025) and "Attio raises $33 million in
    # funding" (Aug 2024); Partly's blog has a Press releases filter
    # and carries "Partly raises Series B to bring frontier AI to
    # the repair industry"; Wayve's /press/ describes itself as
    # "The official media centre and source for press releases for
    # Wayve" and lists its own dated releases. Carta, Wise,
    # Coinbase, Synthesia, Consensus and UiPath were checked and
    # deliberately not added: Carta's /news returns 404 and its blog
    # is research and education with no own funding announcements;
    # Wise's /gb/press page is press enquiries and a press kit only,
    # with no release listing; Coinbase's blog is a mixed ecosystem
    # and product publication; Synthesia's blog is how-to guides and
    # case studies; Consensus's blog is product updates with no
    # funding announcements visible; and UiPath's newsroom showed
    # its Press Releases filter but no release entries in the
    # static text read.
    {'id': 'stripe-news', 'name': 'Stripe',
     'url': 'https://stripe.com/newsroom'},
    {'id': 'revolut-news', 'name': 'Revolut',
     'url': 'https://www.revolut.com/news/'},
    {'id': 'attio-news', 'name': 'Attio',
     'url': 'https://attio.com/blog'},
    {'id': 'partly-news', 'name': 'Partly',
     'url': 'https://www.partly.com/blog'},
    {'id': 'wayve-news', 'name': 'Wayve',
     'url': 'https://wayve.ai/press/'},
    # Sixteenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Abridge's blog press filter lists dated items
    # tagged PRESS, current to 16 Nov 2026 (Wiley partnership
    # release), on the same listing shape as its other company
    # announcements; Aidoc's "Read Our Latest News and Updates"
    # listing carries dated announcements including "Aidoc Raises
    # $150 Million Series E Led by Goldman Sachs" (29 Apr 2026).
    # Abyss Solutions and Ambience Healthcare were checked and
    # deliberately not added: Abyss's /news route serves its
    # product homepage with no dated listing, and Ambience's blog
    # is engineering/product-led with a News category but no own
    # funding announcements visible.
    {'id': 'abridge-news', 'name': 'Abridge',
     'url': 'https://www.abridge.com/blog?type=press'},
    {'id': 'aidoc-news', 'name': 'Aidoc',
     'url': 'https://www.aidoc.com/about/news/'},
    # Seventeenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Go1's blog listing leads with its OpenAI Academy
    # partnership announcement alongside dated company posts (the
    # www host redirects to the apex domain recorded here); Terria's
    # /news listing carries dated company updates including its
    # CSIRO spin-out announcement. Loam Bio, Abyss Solutions and
    # Rainstick were checked and deliberately not added: Loam's and
    # Abyss's /news routes serve their homepages with no dated
    # listing, and Rainstick's /news returns 404.
    {'id': 'go1-news', 'name': 'Go1',
     'url': 'https://go1.com/blog'},
    {'id': 'terria-news', 'name': 'Terria',
     'url': 'https://terria.com/news'},
    # Eighteenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Cloudflare's press-releases listing ("Press
    # Overview | Cloudflare — Official press releases distributed
    # by Cloudflare, Inc.") carries 44 dated releases current to
    # 13 Nov 2026; Akeneo's press page ("Press Articles & Bylines |
    # Akeneo") has a Press Releases section with dated releases
    # current to 28 Oct 2026. Baseten, Bitrise and Cyble were
    # checked and deliberately not added: Baseten's blog is
    # engineering/product-led (its News-tagged items are partner
    # and product posts, with no own funding announcement on the
    # listing), Bitrise's blog is product and engineering posts
    # with no press listing, and Cyble's /press-release/ returns
    # 404 with no press listing verified on its own domain.
    {'id': 'cloudflare-news', 'name': 'Cloudflare',
     'url': 'https://www.cloudflare.com/press-releases/'},
    {'id': 'akeneo-news', 'name': 'Akeneo',
     'url': 'https://www.akeneo.com/press/'},
    # Nineteenth #82 expansion, verified live on 2026-12-02 on the
    # companies' own domains (matching data/startup-research.json
    # websites): AMBOSS's newsroom listing ("Newsroom — We stay
    # ahead. You stay updated.") carries its own dated
    # announcements, including its NEJM Group master-classes
    # release (30 Oct 2025, datelined Berlin / New York);
    # Affinity's blog carries its own funding announcements,
    # including "Affinity's Series C Funding for Relationship
    # Intelligence" (its $80M Series C led by Menlo Ventures),
    # alongside dated company and product-release posts — the
    # same blog shape as the Attio and Partly entries above.
    # Chuffed was checked and deliberately not added: its Press &
    # Media page lists external coverage only ("In the News"
    # links out to other publications), with no first-party
    # release listing.
    {'id': 'amboss-news', 'name': 'AMBOSS',
     'url': 'https://www.amboss.com/us/newsroom'},
    {'id': 'affinity-news', 'name': 'Affinity',
     'url': 'https://www.affinity.co/blog'},
    # Twentieth #82 expansion, verified live on 2026-12-03 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Wise's official newsroom releases archive carries
    # dated first-party releases current to 2 Dec 2026 (Banco do
    # Brasil / Wise Platform); Synthesia's company-news blog
    # category carries its own dated announcements, including
    # "Synthesia raises $200 million Series E at $4 billion
    # valuation" (26 Jan 2026) — the same blog shape as the Attio,
    # Partly and Affinity entries above; UiPath's official
    # investor-relations news listing carries its dated press
    # releases (financial results, partnerships, product launches).
    {'id': 'wise-news', 'name': 'Wise',
     'url': 'https://newsroom.wise.com/en-UKI/releases/'},
    {'id': 'synthesia-news', 'name': 'Synthesia',
     'url': 'https://www.synthesia.io/blog/category/synthesia'},
    {'id': 'uipath-news', 'name': 'UiPath',
     'url': 'https://ir.uipath.com/news'},
    # Twenty-first #82 expansion, verified live on 2026-12-03 on the
    # companies' own domains (matching data/startup-research.json
    # websites): Coinbase's company blog landing carries its own
    # dated announcements current to 28 Nov 2026 (Q3 2026 earnings,
    # 28 Oct 2026; National Trust Company launch, 9 Nov 2026);
    # Ambience Healthcare's news listing carries its dated first-party
    # announcements, including its $243M Series C co-led by Oak HC/FT
    # and Andreessen Horowitz; Loam Bio's Blog & Insights resources
    # listing carries its own dated posts (newest verified on the
    # live listing: "Pulse inoculation takes a new step", 22 Oct
    # 2026; CEO appointment, 24 Jun 2026). Brighte was checked and
    # deliberately not added: brighte.com.au is on the #926
    # source-use hold list below.
    {'id': 'coinbase-news', 'name': 'Coinbase',
     'url': 'https://www.coinbase.com/en-au/blog/landing/company'},
    {'id': 'ambience-healthcare-news', 'name': 'Ambience Healthcare',
     'url': 'https://www.ambiencehealthcare.com/blog-legacy'},
    {'id': 'loam-bio-news', 'name': 'Loam Bio',
     'url': 'https://www.loambio.com/resources/'},
    # Twenty-second #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Billogram's "News & press" listing carries its own
    # dated announcements current to 7 Sep 2026 (Billogram and coeo
    # partnership), including its funding releases (Partech's
    # 350 MSEK investment, 13 Sep 2021; Swisscom Ventures joining
    # the 15 MEUR round, 31 Aug 2022); Cardless's blog carries its
    # own dated announcements, including "Announcing our Series C"
    # (its $60M round led by Spark Capital) and its American
    # Express network launch release — the same blog shape as the
    # Attio, Partly and Affinity entries above. 90 Seconds,
    # CarbonChain and CatalYm were checked and deliberately not
    # added: 90 Seconds' blog announcements are dormant (newest
    # verified posts from 2022); CarbonChain's press page is an
    # external-coverage roundup ("In the News" links out to other
    # publications) and its own releases run only through
    # PR Newswire; CatalYm publishes first-party releases as
    # individual /press-release/ pages but no listing page could
    # be verified in this pass.
    {'id': 'billogram-news', 'name': 'Billogram',
     'url': 'https://www.billogram.com/news'},
    {'id': 'cardless-news', 'name': 'Cardless',
     'url': 'https://www.cardless.com/blog'},
    # Twenty-third #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Baseten's blog carries its own dated announcements
    # current to Nov 2026 (the Grid/Sandboxes/Loops launches of
    # 3-5 Nov 2026), including "Announcing Baseten's $300M Series E"
    # (24 Jan 2026); Bitrise's blog carries its own dated posts,
    # including "We've raised $60M Series C to help you be faster,
    # more efficient and more successful on mobile" (24 Nov 2021);
    # Carta's Announcements category listing carries its own
    # company announcements, including "Carta announces Middle East
    # expansion" and the Accelex acquisition announcement
    # (2 Oct 2025). Athena Home Loans and Consensus were checked
    # and deliberately not added: Athena's /learn/ hub carries no
    # company announcement newer than 2021, so it is dormant as a
    # news source; Consensus's /home/blog/ is a science digest for
    # researchers, not a company-announcements listing (its $30M
    # Series B post is a one-off there).
    {'id': 'baseten-news', 'name': 'Baseten',
     'url': 'https://www.baseten.co/blog'},
    {'id': 'bitrise-news', 'name': 'Bitrise',
     'url': 'https://bitrise.io/blog'},
    {'id': 'carta-news', 'name': 'Carta',
     'url': 'https://carta.com/blog/category/announcements/'},
    # Twenty-fourth #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Agicap's News category listing ("Blog - News")
    # carries its own dated releases, including "Agicap raises
    # €45m in Series C" (12 Nov 2024) and its CashLab acquisition;
    # Alloy's blog ("Stories from the frontline of robotics")
    # carries dated announcements including "Alloy Robotics emerges
    # from stealth with $4.5m pre-seed from Blackbird, Airtree and
    # Skip Capital" (Sep 2025); Anytype's blog (on its blog
    # subdomain; /blog and /news on the apex return 404) carries
    # "Announcing our $13.4M Raise" (23 Aug 2023) alongside current
    # community updates (Feb 2026); CAIS's Press listing ("CAIS in
    # the News", dated archive back to 2021) carries "CAIS Welcomes
    # New Strategic Investors, Valuing the Company at Over
    # $2 Billion" (29 Jul 2026). Accelo, A Cloud Guru, Appear Here
    # and Chronicle were checked and deliberately not added:
    # Accelo's blog carries leadership/awards announcements but no
    # funding announcement was seen, A Cloud Guru's /blog and /news
    # redirect off-domain to Pluralsight with no listing on its own
    # domain, Appear Here's press releases are dormant (newest
    # Oct 2017), and Chronicle's Company news category holds a
    # single launch post with no funding announcement.
    {'id': 'agicap-news', 'name': 'Agicap',
     'url': 'https://agicap.com/en/category/news/'},
    {'id': 'alloy-news', 'name': 'Alloy',
     'url': 'https://www.usealloy.ai/blog'},
    {'id': 'anytype-news', 'name': 'Anytype',
     'url': 'https://blog.anytype.io/'},
    {'id': 'cais-news', 'name': 'CAIS',
     'url': 'https://www.caisgroup.com/our-company/press'},
    # Twenty-fifth #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Archistar's News category listing ("News articles |
    # Archistar", 62 articles) carries its own dated announcements,
    # including "The Australian Financial Review Ranks Archistar on
    # its 2026 AFR Fast 100 List" (11 Nov 2026). Daybreak Health was
    # removed after source-use review (see the hold below). Brighte and Blinq were
    # checked and deliberately not added: both are on the #926
    # source-use hold list pinned below. Avarni, Ascenda, Chope,
    # Eyes of AI and Strongroom AI were also checked and not added:
    # Avarni splits posts across /news/ and /news-detail/ with no
    # single verified listing, Ascenda publishes releases only via
    # PR Newswire (no first-party listing), Chope's press page is a
    # dormant coverage list, and neither Eyes of AI nor Strongroom
    # AI publishes a first-party news listing.
    {'id': 'archistar-news', 'name': 'Archistar',
     'url': 'https://www.archistar.ai/blog/category/news/'},
    # Twenty-sixth #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Atticus's blog ("News, insights and more") carries
    # a Press releases category and its own dated company posts,
    # including "Skip Capital and Blackbird invest $10.8M in
    # Atticus" (10 Jun 2024), current to its Glide launch release
    # (16 Oct 2026); Avarni's /news is a single "Media releases"
    # listing of dated first-party releases, including "Avarni
    # raises $2.5 million extension" (21 Nov 2023) and "Avarni
    # raises $3M" (12 Dec 2022), current to 4 Sep 2026; Strongroom
    # AI's /news ("News • StrongRoom AI") lists its own dated
    # releases, including its global-footprint expansion release
    # (6 Feb 2025) and its UK launch (1 Oct 2024). The twenty-fifth
    # expansion recorded Avarni and Strongroom AI as checked and
    # not added; a direct live read of the two listings on
    # 2026-12-03 shows each is a single first-party listing, so
    # both are added here — the same kind of re-check reversal as
    # JigSpace (twelfth), Carta and Wise (twentieth/twenty-third).
    # Cuttable, Beam, Breedr, Authsignal, Carepatron, A Cloud Guru
    # and Chronicle were checked and deliberately not added:
    # Cuttable's /news returns 404 and its /blog serves the
    # product homepage; Beam's /news returns 404; Breedr's news
    # listing shows no dated funding announcement; Authsignal's
    # and Carepatron's blogs are product/how-to publications with
    # no funding announcements; A Cloud Guru's recorded website is
    # a Pluralsight product page with no first-party newsroom; and
    # Chronicle's blog is product and customer stories with no
    # funding announcement visible.
    {'id': 'atticus-news', 'name': 'Atticus',
     'url': 'https://www.atticus.tech/blog'},
    {'id': 'avarni-news', 'name': 'Avarni',
     'url': 'https://www.avarni.co/news'},
    {'id': 'strongroom-ai-news', 'name': 'Strongroom AI',
     'url': 'https://strongroom.ai/news'},
    # Twenty-seventh #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Cyble's /press/ listing ("Cyble Mentions In News,
    # Media, And Press") groups its first-party press releases by
    # year, 2020-2026, including its $24M Series B release, its
    # Series B close at US$30.2M and its $4M seed release, current
    # to its 2026 releases; Darwinium's /resources/news ("Darwinium
    # News, Updates and Insights on Fraud Prevention") is a dated
    # first-party press listing carrying its GBG partnership
    # release (30 Sep 2026) and its U.S. expansion release
    # (19 Apr 2023), current to 8 Oct 2026. Blinq, Brighte and
    # Askable have qualifying first-party listings (Blinq's
    # announcements category carries both its raises; Brighte's
    # media centre carries its funding releases) but were
    # deliberately NOT added: all three sit on #926 source-use
    # holds, pinned by SourceUseHoldTests below. Also checked and
    # not added: Accelo's blog is professional-services how-to
    # content with no funding announcements; 90 Seconds' current
    # blog is video-production marketing content and its funding
    # posts sit on a stale inside.90seconds.com blog; Consensus's
    # blog is dominated by research Q&A and product posts, with a
    # single $30M funding post and no dedicated newsroom listing;
    # and Eucalyptus's blog is patient and health content with no
    # funding announcements.
    {'id': 'cyble-news', 'name': 'Cyble',
     'url': 'https://cyble.com/press/'},
    {'id': 'darwinium-news', 'name': 'Darwinium',
     'url': 'https://www.darwinium.com/resources/news'},
    # Twenty-eighth #82 expansion, verified live on 2026-12-03 on
    # the company's own domain (matching data/startup-research.json
    # websites): Azura Ophthalmics' /press-releases/ listing
    # ("press releases – Azura Ophthalmics") is a single first-party
    # listing of dated releases, including "Azura Ophthalmics
    # Receives $16 Million in Series B Funding" and "Azura
    # Ophthalmics Raises US$20 Million for Registration Studies",
    # current to its NDA-submission corporate update. Also checked
    # and deliberately not added: Aravax's only listing ("In the
    # News") links exclusively to third-party publishers and its
    # own releases are standalone posts with no first-party listing;
    # Anthro Energy, BioticsAI, Cotiss and Agave Games publish no
    # first-party newsroom listing on their own domains (their
    # funding coverage is third-party only); AstronauTx's releases
    # are syndicated through newswires with no first-party listing;
    # Aumio's seed release sits on its investor's site, not its own;
    # atopile's blog is engineering and release notes with no
    # funding announcements; Gheorg's blog News category is awards,
    # podcasts and features with no funding announcement; and
    # Constantinople's site carries insights and case studies but
    # no newsroom or funding listing.
    {'id': 'azura-ophthalmics-news', 'name': 'Azura Ophthalmics',
     'url': 'https://azuraophthalmics.com/press-releases/'},
    # Twenty-ninth #82 expansion, verified live on 2026-12-03 on
    # the company's own domain (matching data/startup-research.json
    # websites): Procore's Pressroom (/press, "Procore Pressroom |
    # Procore") is a single first-party listing of dated press
    # releases, current to its third-quarter fiscal 2026 earnings
    # releases and carrying its acquisition releases ("Procore to
    # Acquire DroneDeploy", "Procore Acquires Datagrid"). Also
    # checked and deliberately not added: Evatto's /news serves its
    # own 404 page, almentor's /en/news serves its page-not-found
    # page, and Applied's /news returns 404 — none publishes a
    # first-party newsroom listing on its own domain.
    {'id': 'procore-news', 'name': 'Procore',
     'url': 'https://www.procore.com/press'},
    {'id': 'accelo-news', 'name': 'Accelo',
     'url': 'https://www.accelo.com/blog'},
    # Thirty-first #82 expansion, verified live on 2026-12-03 on
    # the company's own domain (matching data/startup-research.json
    # website): Cactos's /news listing ("Latest news and press
    # releases") is a single first-party listing of dated releases
    # carrying its own funding announcements, including "Cactos
    # raises \u20ac12.5 million to expand battery storage across
    # Europe", "Finnish startup Cactos raises over \u20ac26m to
    # increase its battery energy storage system portfolio" and
    # "Cactos raised 2.5 million in funding to address the energy
    # transition". Also checked and deliberately not added in this
    # pass: Abyss Solutions' /newsroom is a JS-rendered page whose
    # static HTML carries no article links (the #356 pattern).
    {'id': 'cactos-news', 'name': 'Cactos',
     'url': 'https://cactos.com/news'},
    # Thirty-second #82 expansion, verified live on 2026-12-03 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Alta's Newsroom (/news/, "Newsroom — Alta") is a
    # single first-party listing carrying its own announcements,
    # including "Raising $80M to Optimise Global Finance"
    # (10 Nov 2026, its Series A release) and its launch post;
    # CounterCurrent's /news listing ("News") carries its own dated
    # posts and press summaries, including its featured announcement
    # "CounterCurrent secures pre-seed investment from TRaCE and
    # Investible to scale AI shipping solution" (12 Feb 2026);
    # Puralink's /news/ listing ("Puralink news, trials and field
    # notes") carries its own dated funding posts, including
    # "Puralink raises $6.4M to take the Ferret from sewers to
    # energy, mining and data centres" (30 Nov 2026) and its
    # $2.5M pre-seed post. Also checked and deliberately not added:
    # Fluency's /news ("Fluency in the News") links exclusively to
    # third-party publishers with no first-party posts;
    # OriginsNext's /news is project and traceability updates with
    # no funding announcement; Blendid's /press is a third-party
    # coverage list dormant since 2020; CarbonChain serves no
    # newsroom listing on its own domain (/news, /blog and
    # /newsroom 404, /press redirects to the homepage); and
    # Aquila's /news, /blog and /press all serve the same SPA
    # shell with no article links in static HTML (the #356
    # pattern).
    {'id': 'alta-news', 'name': 'Alta',
     'url': 'https://alta.finance/news/'},
    {'id': 'countercurrent-news', 'name': 'CounterCurrent',
     'url': 'https://countercurrent.ai/news'},
    {'id': 'puralink-news', 'name': 'Puralink',
     'url': 'https://puralink.com/news/'},
    # Thirty-third #82 expansion, verified live on 2026-12-03 on
    # the company's own domain (matching data/startup-research.json
    # website): CatalYm's News & Events listing
    # (/news-events/, "News & Events - CatalYm") is a single
    # first-party listing of dated press releases carrying its own
    # funding announcements, including "CatalYm Raises
    # \u20ac140.8 Million in Series E Financing to Advance
    # Visugromab's Late-Stage Clinical Development in Solid Tumors
    # and Cancer-associated Cachexia" (2 Dec 2026). Also checked
    # and deliberately not added in this pass: Wise and UiPath
    # are already in the frontier (wise-news, uipath-news);
    # Breedr's /news is product and insights posts with no
    # funding announcement; Askable's, Chronicle's, Blinq's and
    # Brighte's blogs carry no first-party funding announcements;
    # Eucalyptus's blog is health content with no funding post;
    # and Carbonaught's recorded website now redirects to a
    # different company (Kallion Labs), so no source was added
    # under its name.
    {'id': 'catalym-news', 'name': 'CatalYm',
     'url': 'https://www.catalym.com/news-events/'},
    # Thirty-fourth #82 expansion, verified live on 2026-12-03 on
    # the company's own domain (matching data/startup-research.json
    # website): Currus Biologics' News and Resources listing
    # (/news, "News and Resources | Currus Bio") is a single
    # first-party listing of dated posts carrying its own funding
    # announcement ("Currus Biologics raises $10 million Series A
    # investment", June 2021) and current to its September 2026
    # FDA IND clearance announcement. Also checked and deliberately
    # not added in this pass: Advano's site serves a hosting
    # "Account Suspended" page; Akridata's /news/ serves a
    # navigation shell with no article links and its News link
    # points at a different domain (akridata.ai); David Energy's
    # /press and /newsroom both 404; Checkmate's /news, Blixt's
    # /news, Aaru's /news, Coherence Neuro's /news, Beacon Power
    # Services' /news, Thermal Dawn's /news, Kimia's /news and
    # Daylight's /blog all 404; Anon's /blog 404s; and Build Club's
    # blog is course content with no funding announcements.
    {'id': 'currus-biologics-news', 'name': 'Currus Biologics',
     'url': 'https://currusbio.com/news'},
    # Thirty-fifth #82 expansion, verified live on 2026-12-04 on
    # the companies' own domains (matching data/startup-research.json
    # websites): ai-coustics' blog listing is titled "Blog |
    # ai-coustics | Audio intelligence" and carries a Company
    # updates category alongside its product and research posts;
    # OriginsNext publishes its own announcements under /news/,
    # including its 20 Nov 2026 CRC-P AgriGuard grant award
    # ($2.58M grant towards a $7.2M project with CSIRO) and the
    # 4 Nov 2026 Australian Wildlife Traceability System launch
    # release; Eyes of AI publishes its own press releases under
    # /news/ (labelled "Press Release" / "Latest News"), including
    # its national iAwards release. Also checked and deliberately
    # not added in this pass: Goterra, Rainstick, Ascenda, Cuttable
    # and Akridata publish no first-party newsroom listing on their
    # own domains (releases distributed via PR Newswire or covered
    # only by third-party press); 90 Seconds publishes only a blog;
    # alphin's only release sits under its blog with no news
    # listing; and Abyss Solutions has rebranded to ABYSS with
    # releases via PR Newswire only.
    {'id': 'ai-coustics-news', 'name': 'ai-coustics',
     'url': 'https://ai-coustics.com/blog'},
    {'id': 'originsnext-news', 'name': 'OriginsNext',
     'url': 'https://www.originsnext.com/news'},
    {'id': 'eyes-of-ai-news', 'name': 'Eyes of AI',
     'url': 'https://eyesofai.com/news'},
    # Chronicle was added in #1106. Beam was present in that slice but
    # removed after the source-use review; see SOURCE_USE_HOLDS below.
    {'id': 'chronicle-news', 'name': 'Chronicle',
     'url': 'https://chroniclehq.com/blog'},
    # Thirty-seventh #82 expansion, verified live on 2026-12-04 on
    # the company's own domain (matching data/startup-research.json
    # websites): CarbonChain's listing is titled "News" and carries
    # its own releases, including "CarbonChain Raises $10M Series A
    # to Accelerate Global Decarbonization through Carbon
    # Accounting". Also checked and deliberately not added in this
    # pass: Wise (/newsroom returns 404), Athena Home Loans (/news
    # returns 410), AskNicely (/blog is a customer-experience
    # resource hub with no company-news listing), 90 Seconds
    # (/press/ returns 404; blog-only, as noted in an earlier pass)
    # and Rainstick (/news returns 404; no listing, as noted in an
    # earlier pass). UiPath was also checked: it is already in the
    # frontier via its investor-relations newsroom (uipath-news).
    {'id': 'carbonchain-news', 'name': 'CarbonChain',
     'url': 'https://carbonchain.com/news'},
    # Thirty-eighth #82 expansion, verified live on 2026-12-04 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Adora's blog carries a NEWS-tagged listing with its
    # own funding announcement ("Adora's launches! We raised $7M to
    # map your entire product experience", 11 Feb 2026), and Blink's
    # blog carries Newsroom-tagged company announcements, including
    # "Blink named a Leader in the first Gartner Magic Quadrant for
    # frontline worker communications" and "Blink Unites Frontline
    # Communication and Task Management in One App". Also checked
    # and deliberately not added in this pass: Alpic (blog is
    # industry content on MCP/ChatGPT apps with no company
    # announcements), Tendor (blog is tender/procurement industry
    # content only), Black.ai (/blog returns 404), Guin (/news
    # returns 404), Deeligence (no news or blog listing; homepage
    # nav offers Platform/Customers/Resources only), Board
    # (Shopify storefront with no news listing), Totex Energy (no
    # news listing; newsletter signup only) and Alts (newsletter and
    # investor-community content, not company announcements).
    {'id': 'adora-news', 'name': 'Adora',
     'url': 'https://www.adora.ai/blog'},
    {'id': 'blink-news', 'name': 'Blink',
     'url': 'https://www.joinblink.com/blog'},
    # Thirty-ninth #82 expansion, verified live on 2026-12-04 on
    # the companies' own domains (matching data/startup-research.json
    # websites): Aravax's News & Events listing carries its own
    # announcements, including "Aravax closes Series B round with
    # US$42m to accelerate Phase 2 development for peanut allergy
    # therapy" and "Aravax Announces Positive Results of Phase 2
    # Clinical Trial of PVX108, a Novel Immunotherapy for the
    # Treatment of Peanut Allergy"; Akridata's News listing carries
    # its own announcements, including "Akridata Closes $15 Million
    # in Series A Financing Round" and "Akridata Launches World's
    # First Edge Data Platform for Data-Centric AI"; Authsignal's
    # blog carries its own launch announcements, including
    # "Authsignal launches new UK data region for authentication",
    # "Authsignal launches Call Connect for Salesforce Service
    # Cloud" and "Authsignal joins IATA Strategic Partnership
    # Program to advance digital identity adoption in travel and
    # aviation"; and atopile's blog leads with its own product
    # launch and release announcements, including "atopile can now
    # lay out your board" and "atopile now runs in your browser".
    # Also checked and deliberately not added in this pass:
    # Eucalyptus (blog "The check-up" is telehealth thought
    # leadership and policy content with no company announcements;
    # /news, /press and /newsroom all return 404), Abyss Solutions
    # (abysssolutions.co now redirects to abyssfabric.com, where
    # /news returns 404 and no news listing was found), Askable
    # (blog is UX-research industry content only), Goterra (site
    # did not respond to fetches, so no live listing could be
    # verified), Cuttable (/blog redirects to the homepage and
    # /news returns 404), Aumio (/blog, /news and /press all
    # return 404), Anon (/blog, /news and /press all return 404),
    # Advano (advano.io redirects to a hosting "Account Suspended"
    # page), Ascenda (blog is personal-productivity thought
    # leadership with no company announcements; /news returns
    # 404) and Fluency (blog is enterprise-AI thought leadership
    # listicles; /news is third-party press clippings, "Fluency in
    # the news", not the company's own announcements).
    {'id': 'aravax-news', 'name': 'Aravax',
     'url': 'https://www.aravax.com.au/news'},
    {'id': 'akridata-news', 'name': 'Akridata',
     'url': 'https://akridata.com/news/'},
    {'id': 'authsignal-news', 'name': 'Authsignal',
     'url': 'https://www.authsignal.com/blog'},
    {'id': 'atopile-news', 'name': 'atopile',
     'url': 'https://atopile.io/blog'},
    # Fortieth #82 expansion, verified live on 2026-12-04 on the
    # company's own domain (matching data/startup-research.json
    # website): AstronauTx's News & Events listing carries its own
    # dated first-party releases, including its MJFF grant
    # announcement for prodromal Parkinson's research (22 Sep 2026)
    # and its Saniona development-candidate release (10 Aug 2026),
    # current to Sep 2026. The twenty-eighth expansion recorded
    # AstronauTx as syndicated-only with no first-party listing; a
    # direct live read of /news shows a single first-party listing,
    # so it is added here — the same kind of re-check reversal as
    # Avarni/Strongroom AI (twenty-sixth) and Akridata (thirty-
    # ninth). Also checked and deliberately not added in this pass:
    # Anthro Energy (/news is a press-clippings listing linking
    # exclusively to third-party publishers and PRWeb), Levur
    # (/news is a media-coverage roundup dormant since Jan 2025
    # with no funding announcement), David Energy (blog is energy-
    # tips content with no company announcements), Accordance
    # (/blog serves its homepage with no listing), and Blackbird
    # Labs, Arinex Live, AURA, BioticsAI, Anitron, Common Fabric,
    # Agave Games, 1001 AI, DHI-AI and Appear Here (each /blog or
    # /news returns 404 or a page-not-found page on its own
    # domain).
    {'id': 'astronautx-news', 'name': 'AstronauTx',
     'url': 'https://astronautx.bio/news'},
    # Forty-first #82 expansion, verified live on 2026-12-04 on the
    # company's own domain (matching data/startup-research.json
    # website): Breaker's Newsroom listing carries its own dated
    # first-party releases, including its US$6M seed round led by
    # Bessemer Venture Partners (17 Feb 2026) and its AU$1.7M
    # Australian Government CRC Projects grant with Rheinmetall and
    # UNSW (25 Nov 2026), current to Nov 2026. Also checked and
    # deliberately not added in this pass: Carepatron (blog is
    # practice-management content with no company announcements),
    # Checkmate (blog is shopping-deals content), Carbonaught
    # (/news serves the Kallion homepage with no listing), and
    # Breedr, Beacon Power Services, Blixt, Borne, Bower and
    # Chuffed (each /blog or /news returns 404 on its own domain).
    {'id': 'breaker-news', 'name': 'Breaker',
     'url': 'https://breakerindustries.com/news'},
    # Forty-second #82 expansion, verified live on 2026-12-04 on
    # the company's own domain (matching
    # data/startup-research.json website): Consensus's Blog
    # listing carries a dated first-party "Company news" stream,
    # including its US$30M Series B announcement led by
    # GreatPoint Ventures and its AAAS partnership release
    # (21 Sep 2026), current to 1 Dec 2026. Also checked and
    # deliberately not added in this pass: Chirp (blog is
    # sales-insights thought leadership with no company
    # announcements), Cotiss (blog is commercial-intelligence
    # thought leadership with no company announcements),
    # Cuttable (/blog serves its homepage with no listing),
    # Brosa (an e-commerce storefront with no newsroom listing),
    # Build Club, Caligra and Care GP (no newsroom or blog
    # listing on their own domains), and Causal Labs, Circular
    # Sourcing and Constantinople (each /blog or /news returns
    # 404 on its own domain).
    {'id': 'consensus-news', 'name': 'Consensus',
     'url': 'https://consensus.app/blog'},
    # Forty-third #82 expansion, verified live on 2026-12-04 on
    # the companies' own domains (matching
    # data/startup-research.json websites): Axelia Oncology's
    # News Archive carries its own first-patient dosing release
    # under its Regeneron Clinical Supply Agreement (14 Feb 2025),
    # FlowGo was removed under its existing automated collection hold. Also
    # checked and deliberately not added in this pass: DDLoop,
    # Daybreak Health, Deeligence, Draper, Evatto, Antares
    # Aerospace, Neuralindex, Vixia and Lockii (each /blog or
    # /news returns 404, or no newsroom listing on the company's
    # own domain), Daylight (site now serves only a rebrand
    # notice for Clicker, with no newsroom), Astrix Astronautics
    # (/news is a third-party press roundup), Facere AI (news
    # listing's newest dated item is 26 Mar 2024), Ansight
    # (/articles is product guides and thought leadership with
    # no company announcements) and Azonic (/blog is titled
    # "Company news" but serves no listing items).
    {'id': 'axelia-oncology-news', 'name': 'Axelia Oncology',
     'url': 'https://axeliaoncology.com/news'},
    # Forty-fourth #82 expansion, verified live on 2026-12-04 on
    # the companies' own domains (matching
    # data/startup-research.json websites): Byron's Blog listing
    # carries a dated first-party Insights stream, including
    # "Byron Opens 1040 Preparation to All CPA Firms" (3 Dec 2026)
    # and "Byron Ranks #1 in Tax Preparation Software for Firms
    # and AI Tax Assistants" (1 Dec 2026), alongside a separate
    # "In the News" third-party section; and T:0's Blog carries a
    # dated first-party Company News stream, including its launch
    # release "T:0 has Arrived: Real-Time Accounting and Financial
    # Intelligence for Startups" (1 Sep 2026) and its Product
    # Launch post "T:0 MCP: Connect Your Accounting to Claude,
    # ChatGPT, or Cursor" (9 Nov 2026). Also checked and
    # deliberately not added in this pass: Brainwaves, iBnkVault,
    # Superstat, Unseen, AMI Labs, Aigentsphere, Amblea, Ao Air,
    # Beam Checkout, Aatmunn, Co Connect App and Boosters (each
    # /news, /blog, /press and /newsroom returns 404 on its own
    # domain), Fusion Books (its recorded domain now redirects to
    # canva.com, so no newsroom on its own domain), AI-NC (its
    # recorded domain redirects to designonce.ai, where each path
    # returns 404), AI Hay (each path serves the homepage SPA
    # shell), alqem (each path serves the same unrendered template
    # shell with no article links, the #356 pattern), Alassio (its
    # pages are JS-rendered with no extractable listing), Zabidou
    # (/news carries its "News from Zabidou" heading but no
    # listing items; its WordPress posts feed is empty),
    # Blackbird Labs (/news serves a bare page with no listing
    # items), Clausifai (each path redirects to a login page),
    # ApolloShield (blog is counter-drone guides), cascayd (blog
    # is Shopify A/B-testing guides), CheckGen (blog is skincare
    # evidence guides), Blunge (blog is customer stories and
    # tutorials), Atrium (blog is VC relationship-management
    # thought leadership), ablefy (blog is creator-business
    # content), BrandViz.AI (blog is AI-visibility research and
    # guides), CrossCourtAI (its /insights listing is a property-
    # market newsletter), RossOps (blog is manufacturing thought
    # leadership mixed with Press-tagged third-party roundups),
    # PI.EXCHANGE (Mentana's blog is thought leadership whose
    # newest dated item is 30 Jan 2024), Alt. Leather (its
    # /press-and-blog listing mixes third-party coverage with
    # blog essays and its newest item is 9 Oct 2025), Merchmix
    # (/press mixes its own headlines with third-party coverage
    # and carries no dates on the listing) and Clove (its blog
    # carries News-tagged first-party announcements, including a
    # Hardie Grant Books partnership post, but the listing
    # carries no dates for its posts).
    {'id': 'byron-news', 'name': 'Byron',
     'url': 'https://www.usebyron.com/blog'},
    {'id': 't0-news', 'name': 'T:0',
     'url': 'https://t0.ai/blog'},
    # Forty-fifth #82 pass, verified live on 2026-12-04: no new
    # newsroom added — this pass closes out the first-party pool.
    # Every startup in data/startup-research.json with a recorded
    # website has now been probed for a newsroom on its own domain
    # or pinned below. The last six unchecked companies were
    # checked and deliberately not added: Antares Aerospace and
    # 01Health (each /news, /blog, /press and /newsroom returns
    # 404 on its own domain; 01Health's paths first redirect to
    # its /us/ locale prefix), Circular Sourcing and CLUTCH Glue
    # (bot-walled for scripted fetches — 403/429 — and /blog and
    # /news return 404 through the browser fetcher), Relay
    # (429/403 bot wall on every path, so no listing could be
    # verified), and Coco (its recorded domain cocothecreator.com
    # now redirects to trustcoco.ai, whose /blog carries a single
    # dated partnership post, 3 Oct 2026 — off the recorded
    # domain, the AI-NC/Fusion Books pattern, and a single post
    # is not a crawlable announcement listing). Future frontier
    # growth therefore depends on new startups entering
    # data/startup-research.json, on bot-walled hosts becoming
    # verifiable, or on re-check reversals of earlier pins.
    # Forty-sixth #82 expansion, verified live on 2026-12-04 on
    # the company's own domain (matching
    # data/startup-research.json website): Kimia's Blog listing
    # carries a dated first-party Company News stream, including
    # its press release "Prospector Delivers Advanced AI Powered
    # Ingredient Search" (21 May 2026), "Univar Solutions Deploys
    # Kimia to Accelerate Sales" (21 Jul 2026) and "Kimia Expands
    # to Germany" (30 Sep 2026), current to 30 Nov 2026. This is
    # a re-check reversal of the kind the forty-fifth pass
    # anticipated: the thirty-fourth pass pinned only Kimia's
    # /news (404) and never probed /blog, so the forty-fifth
    # pass's pool-closure note was premature for this company.
    # Also re-checked in this pass and deliberately not added,
    # each already pinned in an earlier pass: BioticsAI, Blixt,
    # Borne, Caligra, Checkmate, Coherence Neuro, Cotiss,
    # Clausifai, David Energy, Daybreak Health, Evatto, Gheorg,
    # Neuralindex, Thermal Dawn and Vixia.
    {'id': 'kimia-news', 'name': 'Kimia',
     'url': 'https://kimia.ai/blog'},
    # Forty-seventh #82 pass, verified live on 2026-12-04: a
    # re-check sweep of the single-path pins the forty-fifth pass
    # left open, probing the alternate listing paths earlier
    # passes had not tried. No new source qualified, so the
    # frontier stays at 95 sources. Checked and deliberately not
    # added: Checkmate's /blog ("The Checkmate Edit") is shopping
    # guides and promo-code roundups with no company or funding
    # announcements; Blixt's /blog and /newsroom both return 404
    # (its /news was pinned in the thirty-fourth pass); Aaru's
    # /blog ("Publications") is a research-publications listing
    # with a single post and its /press returns 404; Daylight's
    # /news returns 404 (its /blog was pinned in the
    # thirty-fourth pass); Evatto's /blog serves its own 404
    # page (its /news was pinned in the twenty-ninth pass);
    # Applied's /blog is hiring and behavioural-science
    # thought leadership with no funding announcements (its
    # /news was pinned in the twenty-ninth pass); David Energy's
    # /news returns 404 and its /blog ("Powering Your
    # Business") is energy-cost tips and product updates with
    # no funding announcements (its /press and /newsroom were
    # pinned in the thirty-fourth pass); Beacon Power Services'
    # /blog returns 404 (its /news was pinned in the
    # thirty-fourth pass); Thermal Dawn's /blog carries a
    # single product guide post with no announcements (its
    # /news was pinned in the thirty-fourth pass); and Bower's
    # /blog and /newsroom both return 404 (its /news was pinned
    # in an earlier pass). With this sweep the single-path-pin
    # re-check pool is closed: every remaining unpinned indexed
    # startup is either pinned on multiple paths, on a #213 /
    # #926 source-use hold, or has no website recorded in
    # data/startup-research.json. Future frontier growth
    # depends on new startups entering the research file, as
    # the forty-fifth pass concluded.
    # Forty-eighth #82 expansion, verified live on 2026-12-05
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): 15Five's blog
    # Announcements listing carries dated first-party
    # announcements, including "Dr. Jeff Smith Named 15Five CEO"
    # (18 May 2026), "15Five Acquires Kona, the AI-Powered
    # Manager Effectiveness Coach for Remote Managers" and
    # "15Five Launches Kona, the AI-powered Manager Effectiveness
    # Coach". 15Five entered the research file after the
    # forty-fifth pass closed the first-party pool and was never
    # pinned — the same gap shape as Kimia in the forty-sixth
    # pass. Its /press Press Center was checked and not used: it
    # links its press releases off-host (Business Wire), so the
    # Announcements listing is the crawlable first-party listing.
    # 6sense's Newsroom ("6sense Newsroom: Press Releases &
    # Company News") carries its own dated releases, including
    # "6sense Raises $125 Million in Series D Funding, Increases
    # Valuation to $2.1 Billion", "6sense Secures $100 Million
    # Revolving Debt Facility with Silicon Valley Bank" and its
    # Breakthrough 2026 repositioning release (3 Nov 2026).
    # Also checked in this pass and deliberately not added:
    # Brighte (its media centre carries its funding releases but
    # brighte.com.au sits on the #926 source-use hold pinned
    # below), Athena Home Loans and Ascenda (both already pinned
    # in earlier passes — Athena's /learn hub, Ascenda's
    # PR-Newswire-only distribution), Goterra (no first-party
    # newsroom found; the company entered voluntary
    # administration in 2026 and creditors voted to place it in
    # liquidation) and Appear Here (no first-party newsroom or
    # press listing found on its own domain).
    {'id': '15five-news', 'name': '15Five',
     'url': 'https://www.15five.com/blog/tag/announcements'},
    {'id': '6sense-news', 'name': '6sense',
     'url': 'https://6sense.com/news'},
    # Forty-ninth #82 expansion, verified live on 2026-12-05
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Aiven's Press Room
    # carries its own dated press releases, current to
    # "Aiven launches Runtime and DataHub" (23 Sep 2026) and
    # including its funding releases "Aiven raises $210M"
    # (11 May 2022) and "Aiven raises $100M Series C"
    # (28 Sep 2021); and Alchemy's Blog carries a dated
    # first-party Announcements stream, including "This month
    # at Alchemy: November edition" (3 Dec 2026), "Pay with
    # crypto on Alchemy" (1 Dec 2026) and "Introducing
    # organizations and RBAC for enterprise teams"
    # (17 Nov 2026). Both companies entered the research file
    # in the December intake batches after the forty-fifth
    # pass closed the first-party pool, and neither was pinned
    # before — the same gap shape as 15Five/6sense in the
    # forty-eighth pass. Also checked in this pass and
    # deliberately not added: Adyen (its /press-and-media page
    # is a press kit plus third-party "In the media" links,
    # with no dated first-party release listing, and
    # /newsroom returns 404), 1Password (its /press page is a
    # media kit whose Press releases listing carries no dates
    # for its posts, the Clove pattern) and Affirm (its /press
    # redirects off its recorded domain to its
    # investors.affirm.com IR news listing, which is
    # bot-walled — 403 — for scripted fetches, the Relay
    # pattern).
    {'id': 'aiven-news', 'name': 'Aiven',
     'url': 'https://aiven.io/press'},
    {'id': 'alchemy-news', 'name': 'Alchemy',
     'url': 'https://www.alchemy.com/blog'},
    # Fiftieth #82 expansion, verified live on 2026-12-05 (UTC)
    # on the companies' own domains (matching
    # data/startup-research.json websites): Anduril's Newsroom
    # listing carries its own dated releases, current to
    # "Anduril to Deliver Mesh Network for Space C2"
    # (3 Dec 2026) and including its funding releases
    # "Anduril Raises $1.5 Billion to Rebuild the Arsenal of
    # Democracy" (7 Aug 2024) and "Anduril Raises $1.48 Billion
    # in Series E Funding" (1 Dec 2022); and Addepar's Newsroom
    # press-releases listing carries "Addepar Raises $230
    # Million at $3.25 Billion Valuation in Series G Investment
    # Round" (13 May 2025) alongside dated company releases
    # current to 6 Oct 2026. Both companies entered the
    # research file in the December intake batches and were
    # never pinned before — the same gap shape as Aiven/Alchemy
    # in the forty-ninth pass. Also checked in this pass and
    # deliberately not added: Amplitude (its /press listing,
    # "Amplitude in the News", carries dated financial-results
    # releases for the now-listed company and no funding-round
    # announcement), Airtable (its Newsroom mixes product and
    # company posts; no funding release on the listing),
    # Aircall (its Press Room's own releases are leadership
    # and acquisition posts; its funding coverage sits in the
    # external "Aircall in the News" section) and Algorand
    # (its /newsroom-1 page is undated external media coverage;
    # its dated first-party listing is a blog tag page carrying
    # no funding announcement).
    {'id': 'anduril-news', 'name': 'Anduril Industries',
     'url': 'https://www.anduril.com/news'},
    {'id': 'addepar-news', 'name': 'Addepar',
     'url': 'https://addepar.com/newsroom'},
    # Fifty-first #82 expansion, verified live on 2026-12-05 (UTC)
    # on the companies' own domains (matching
    # data/startup-research.json websites): Ably's blog listing
    # carries dated company posts current to "AI Transport 1.0:
    # keep agent experiences live on every device" (20 Nov 2026),
    # and its Ably-news filtered listing carries its funding
    # announcements "Ably announces $70 million Series B funding
    # from Insight Partners and Dawn Capital" (30 Jun 2021) and
    # "Ably raises $1m to deliver next generation realtime
    # digital experiences" (13 Jul 2017); and Alation's News and
    # Press Releases listing carries dated first-party releases
    # current to "Alation Named a Six-Time Leader in the 2026
    # Gartner Magic Quadrant for Metadata Management Solutions"
    # (2 Dec 2026), including its funding release "Alation
    # Raises $123M Series E to Meet Surging Global Demand for
    # Data Intelligence Platforms" (2 Nov 2022). Both companies
    # were already in the research file and were never pinned
    # before — the same gap shape as Anduril/Addepar in the
    # fiftieth pass. Also checked in this pass and verified but
    # held for the next pass to keep this slice at two:
    # Amperity (its Newsroom/Announcements archive carries
    # "Amperity Closes $100 Million Series D Funding",
    # 14 Jul 2021) and Andela (its Newsroom press-releases
    # filter carries "Andela announces $200M investment led by
    # SoftBank", 29 Sep 2021).
    {'id': 'ably-news', 'name': 'Ably',
     'url': 'https://ably.com/blog'},
    {'id': 'alation-news', 'name': 'Alation',
     'url': 'https://www.alation.com/news-and-press/'},
    # Fifty-second #82 expansion, verified live on 2026-12-07
    # (UTC) on the company's own domain (matching
    # data/startup-research.json website): Arctic Wolf's Press
    # Releases listing (/resources/press-releases/, "Press
    # Releases - Arctic Wolf") is a single first-party listing of
    # dated releases, current to its 18 Nov 2026 releases and
    # carrying its acquisition release "Arctic Wolf and
    # BlackBerry Announce Closing of Acquisition for Cylance"
    # (3 Feb 2025). Candidates from this source stay review-only
    # and unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'arctic-wolf-news', 'name': 'Arctic Wolf',
     'url': 'https://arcticwolf.com/resources/press-releases/'},
    # Fifty-third #82 expansion, verified live on 2026-12-07
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): the two newsrooms
    # held for this pass by the fifty-first pass. Amperity's
    # Newsroom (/newsroom, "Amperity Newsroom") leads with its
    # dated Latest Announcements, current to 27 Oct 2026, and
    # its announcements archive carries "Amperity Closes $100
    # Million Series D Funding" (14 Jul 2021). Andela's
    # Newsroom (/newsroom, "Andela Newsroom") carries a dated
    # Press releases stream, current to 1 Dec 2026, and its
    # press-releases archive carries "Andela announces $200M
    # investment led by SoftBank" (29 Sep 2021). Candidates
    # from these sources stay review-only and unattributed
    # until article evidence matches, per the existing
    # frontier tests.
    {'id': 'amperity-news', 'name': 'Amperity',
     'url': 'https://amperity.com/newsroom'},
    {'id': 'andela-news', 'name': 'Andela',
     'url': 'https://www.andela.com/newsroom'},
    # Fifty-fourth #82 expansion, verified live on 2026-12-07
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Boom Supersonic's
    # Newsroom (/newsroom, "Newsroom - Boom Supersonic") is a
    # single first-party listing of dated press releases,
    # current to its 22 Oct 2026 turbine-core release and
    # carrying its funding release "Boom Supersonic to Power AI
    # Data Centers with Superpower Natural Gas Turbines; Adds
    # $300 Million in New Funding" (9 Dec 2025). Boku's
    # Pressroom (/press, "Pressroom - Boku") is a single
    # first-party listing of dated releases, current to its
    # 18 Nov 2026 YouTube Premium bundling release. Askable,
    # Athena Home Loans and 90 Seconds were checked and
    # deliberately not added: Askable publishes only a
    # thought-leadership blog with no news or release listing,
    # and neither Athena nor 90 Seconds publishes a press or
    # newsroom listing on its own domain. Candidates from
    # these sources stay review-only and unattributed until
    # article evidence matches, per the existing frontier
    # tests.
    {'id': 'boom-supersonic-news', 'name': 'Boom Supersonic',
     'url': 'https://boomsupersonic.com/newsroom'},
    {'id': 'boku-news', 'name': 'Boku',
     'url': 'https://www.boku.com/press'},
    # Fifty-fifth #82 expansion, verified live on 2026-12-07
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Babbel's press room
    # (/press/en-us, "Welcome to the Babbel press room") is a
    # single first-party listing of dated releases, current to
    # its 15 Aug 2026 ambassadors release. BetterUp's News and
    # Press page (/about-us/news-and-press, "News and Press")
    # is a single first-party listing of dated announcements,
    # current to its 12 Nov 2026 Microsoft collaboration
    # release. Benchling, Bitso, BitPay and BigCommerce were
    # checked and deliberately not added: Benchling and Bitso
    # publish releases only via PR Newswire with no first-party
    # listing, BitPay's own press page omits its newest
    # releases, and BigCommerce's own press listing is stale
    # (top release 29 Jan 2026) after its parent brand moved to
    # Commerce. Candidates from these sources stay review-only
    # and unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'babbel-news', 'name': 'Babbel',
     'url': 'https://www.babbel.com/press/en-us'},
    {'id': 'betterup-news', 'name': 'BetterUp',
     'url': 'https://www.betterup.com/about-us/news-and-press'},
    # Fifty-sixth #82 expansion, verified live on 2026-12-07
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): BlaBlaCar's
    # Newsroom (newsroom.blablacar.com, "Latest news") is a
    # single first-party listing of dated releases, current to
    # its 30 Jun 2026 global-expansion announcement.
    # Blockdaemon's Press page (/press, "Blockdaemon Press")
    # is a single first-party listing of dated press items,
    # current to its 9 Oct 2026 DTCC tokenization item. Back
    # Market, BharatPe and Beam Therapeutics were checked and
    # deliberately not added: Back Market publishes releases
    # as individual pages with no first-party listing found,
    # BharatPe's releases surface only via PR Newswire and
    # trade press with no first-party listing found, and Beam
    # Therapeutics distributes releases via wire and SEC
    # filings with no first-party listing found. Candidates
    # from these sources stay review-only and unattributed
    # until article evidence matches, per the existing
    # frontier tests.
    {'id': 'blablacar-news', 'name': 'BlaBlaCar',
     'url': 'https://newsroom.blablacar.com/'},
    {'id': 'blockdaemon-news', 'name': 'Blockdaemon',
     'url': 'https://www.blockdaemon.com/press'},
    # Fifty-seventh #82 expansion, verified live on 2026-12-08
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Cerebras Systems'
    # Press Releases listing (/company/press-release, titled
    # "Press Releases") is a single first-party listing of dated
    # releases, current to its 7 Dec 2026 Scala Data Centers
    # Brazil deployment release. Cato Networks' Press releases
    # listing (/resources/press-release/, "Press releases |
    # Resources | Cato Networks") is a single first-party listing
    # of 106 press-release resources, current to its SMB FlexPool
    # release. Brex, Checkr, Braze and Chime were checked and
    # deliberately not added: Brex and Checkr publish releases
    # only via PR Newswire with no first-party listing found,
    # Braze publishes individual release pages with no
    # first-party listing verified, and Chime's newsroom listing
    # mixes third-party press coverage with its own posts.
    # Candidates from these sources stay review-only and
    # unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'cerebras-news', 'name': 'Cerebras Systems',
     'url': 'https://www.cerebras.ai/company/press-release'},
    {'id': 'cato-networks-news', 'name': 'Cato Networks',
     'url': 'https://www.catonetworks.com/resources/press-release/'},
    # Fifty-eighth #82 expansion, verified live on 2026-12-08
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Cedar's Press
    # listing (/press, titled "Press | Cedar", described in its
    # own schema as "Latest news, announcements, and press
    # releases from Cedar") is a single first-party listing of
    # Cedar announcements, current to its 18 Nov 2026 Deloitte
    # Technology Fast 500 release. CircleCI's Newsroom listing
    # (/newsroom/, "Newsroom: Press Releases and Updates -
    # CircleCI") is a single first-party listing of dated press
    # releases, current to its 19 Nov 2026 smarter-testing
    # release. Censys, CertiK, Chainalysis, Chainguard,
    # Chronosphere and Clay were checked and deliberately not
    # added: Censys' newsroom and Chainguard's newsroom mix
    # third-party press coverage (NPR, TechCrunch and similar)
    # in with their own posts, Chainalysis' /press/ page is a
    # media-resources page of featured third-party coverage and
    # company-news blog posts rather than a press-release
    # listing, CertiK has no first-party listing (/press/
    # returns 404), Chronosphere's /newsroom/ redirects to its
    # acquirer Palo Alto Networks' newsroom, and Clay's /press
    # is a brand-kit/media-assets page with no release listing.
    # Candidates from these sources stay review-only and
    # unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'cedar-news', 'name': 'Cedar',
     'url': 'https://www.cedar.com/press'},
    {'id': 'circleci-news', 'name': 'CircleCI',
     'url': 'https://circleci.com/newsroom/'},
    # Fifty-ninth #82 expansion, verified live on 2026-12-11
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): ClassPass's Press
    # category listing (/blog/category/press-releases/,
    # "Press - ClassPass Blog") is a single first-party listing
    # of dated ClassPass press releases, current to its 9 Sep
    # 2026 Overture Global Entertainment expansion release.
    # Clearco's Press Releases listing (/press-release,
    # "Explore the Latest from Clearco" — product launches,
    # funding updates and company milestones) is a single
    # first-party listing of dated Clearco releases, current
    # to its 23 Sep 2025 growth-funding-suite release.
    # Cityblock Health and CloudBees were checked and
    # deliberately not added: Cityblock's /media press room
    # mixes third-party "Cityblock in the News" coverage in
    # with its own press releases, and CloudBees' /newsroom
    # is a press-and-recognition page of awards and media
    # assets with no press-release listing. Candidates from
    # these sources stay review-only and unattributed until
    # article evidence matches, per the existing frontier
    # tests.
    {'id': 'classpass-news', 'name': 'ClassPass',
     'url': 'https://classpass.com/blog/category/press-releases/'},
    {'id': 'clearco-news', 'name': 'Clearco',
     'url': 'https://www.clear.co/press-release'},
    # Sixtieth #82 expansion, verified live on 2026-12-11
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): ClickHouse's
    # /company/news listing ("Latest news and press releases
    # from ClickHouse") is a single first-party listing of
    # dated ClickHouse releases, current to its 23 Nov 2026
    # AWS strategic-collaboration release. ClickUp's
    # Announcements listing (/news/category/announcements,
    # "Announcements | ClickUp News") is a single
    # first-party listing of dated ClickUp announcements,
    # current to its 19 Nov 2026 launch announcement.
    # Candidates from these sources stay review-only and
    # unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'clickhouse-news', 'name': 'ClickHouse',
     'url': 'https://clickhouse.com/company/news'},
    {'id': 'clickup-news', 'name': 'ClickUp',
     'url': 'https://clickup.com/news/category/announcements'},
    # Sixty-first #82 expansion, verified live on 2026-12-11
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Climate X's Press
    # Releases listing (/press-releases, "Press Releases by
    # Climate X", headed "Our latest News & Press Releases")
    # is a single first-party listing of Climate X releases,
    # current to its 16 Sep 2026 Aroundtown partnership
    # release. CloudBees' Press releases listing (/pr, "Press
    # releases | Cloudbees" — "The latest announcements from
    # Cloudbees") is a single first-party listing of dated
    # CloudBees press releases, current to its 30 Nov 2026
    # AI-powered-tools release; this is the dated listing
    # behind the press-and-recognition page the fifty-ninth
    # expansion checked at /newsroom. ClimaSens, Climatic,
    # Clock & Cloud and Clockwork Labs were checked and
    # deliberately not added: ClimaSens has no first-party
    # news/press listing on its site, Climatic has only a
    # marketing blog, Clock & Cloud's /news is an undated
    # geopolitics-insights listing rather than a press or
    # announcements listing, and Clockwork Labs' /press is a
    # media-contacts/logo-kit page with no release listing.
    # Candidates from these sources stay review-only and
    # unattributed until article evidence matches, per the
    # existing frontier tests.
    {'id': 'climate-x-news', 'name': 'Climate X',
     'url': 'https://www.climate-x.com/press-releases'},
    {'id': 'cloudbees-news', 'name': 'CloudBees',
     'url': 'https://www.cloudbees.com/pr'},
    # Sixty-second #82 expansion, verified live on 2026-12-11
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): CloudTrucks' Company
    # News blog category (/blog/company-news) is a single
    # first-party listing of CloudTrucks announcements, headed
    # by its FleetFirst leasing-partner announcement and
    # carrying its $115M funding announcement. Cloudera's
    # Newsroom (/about/news-and-blogs.html, "Cloudera Newsroom")
    # leads with a dated Press Releases listing, current to its
    # 30 Nov 2026 Maui release. CloudHealth and Cloudburst
    # Technologies were checked and deliberately not added:
    # CloudHealth publishes only product documentation/updates
    # with no first-party press or news listing, and
    # Cloudburst's /latest-news/ is a market-signal insights
    # listing (latest entry 21 Jan 2026), not a press or
    # announcements listing. Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cloudtrucks-news', 'name': 'CloudTrucks',
     'url': 'https://www.cloudtrucks.com/blog/company-news'},
    {'id': 'cloudera-news', 'name': 'Cloudera',
     'url': 'https://www.cloudera.com/about/news-and-blogs.html'},
    # Sixty-third #82 expansion, verified live on 2026-12-14
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Clove's News blog
    # category (/blog/categories/news, heading "News") is a
    # single first-party announcements listing — its main blog
    # mixes guides and product posts, so only the category is
    # registered. Clover Health's investor Financial Releases
    # listing (investors.cloverhealth.com/news-and-events/
    # financial-releases) is its dated press-release listing,
    # current to its 2 Dec 2026 Clover Assistant diabetes-care
    # study release; its /about-us/press/ page carries only
    # stale 2020-2021 in-the-news items and directs readers to
    # the investor site. Clova was checked and deliberately
    # not added: joinclova.com publishes no first-party
    # news/press listing. Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'clove-news', 'name': 'Clove',
     'url': 'https://clove.kitchen/blog/categories/news'},
    {'id': 'clover-health-news', 'name': 'Clover Health',
     'url': 'https://investors.cloverhealth.com/news-and-events/financial-releases'},
    # Sixty-fourth #82 expansion, verified live on 2026-12-14
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): Clutch's Press
    # Releases listing (withclutch.com/press-releases/) is a
    # dated first-party release listing, current to its
    # 17 Aug 2026 30-million-members release. Coactive AI's
    # News blog category (coactive.ai/blog-category/news)
    # leads with its dated first-party announcements,
    # current to its 18 Jun 2026 Context Studio launch and
    # carrying its Series B funding post; its main blog
    # mixes product, team and research posts, so only the
    # News category is registered. Checked in this pass and
    # deliberately not added: CLST, Cluso and Co:Create
    # publish no first-party news/press listing; Clubs
    # Poker's blog is promotions and tournament recaps;
    # CLUTCH Glue's blog is consumer content with no news
    # category; Clutter's releases surface via Business
    # Wire; Co Connect App's resources page mixes newsletter,
    # safety and education categories with no clean news
    # listing; Coalition and Cockroach Labs publish
    # individual announcement/press pages with no first-party
    # listing found; Coast's press page is third-party
    # in-the-news coverage. Candidates from these sources
    # stay review-only and unattributed until article
    # evidence matches, per the existing frontier tests.
    {'id': 'clutch-news', 'name': 'Clutch',
     'url': 'https://withclutch.com/press-releases/'},
    {'id': 'coactive-ai-news', 'name': 'Coactive AI',
     'url': 'https://www.coactive.ai/blog-category/news'},
    # Sixty-fifth #82 expansion, verified live on 2026-12-14
    # (UTC) on the companies' own domains: Code Climate's
    # Company Updates blog category
    # (codeclimate.com/blog-category/company-updates) is a
    # first-party listing leading with its enterprise/SEI
    # shift and CEO/Qlty spin-out announcements.
    # Codecademy's News and events blog category
    # (codecademy.com/resources/blog/category/news) carries
    # its latest company news, product launches and events,
    # dated, most recent 02/03/2026 and 01/20/2026 entries.
    # Checked in this pass and deliberately not added:
    # Cobblestone Labs has no website in research data;
    # Cobl's blog is comparison/guide content with no news
    # category; Coco and Coco and Breezy publish no
    # first-party news listing; Cocoon's blog is
    # product-update content with launch releases via
    # Business Wire; Coda's blog mixes company, product and
    # maker content with no clean news listing (now
    # Superhuman Docs); Codat's resources mix insights and
    # its docs updates are product/engineering; Code
    # (getcode.com) is retired, team moved to Flipcash, no
    # listing; Code States publishes no first-party news
    # listing. Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'code-climate-news', 'name': 'Code Climate',
     'url': 'https://codeclimate.com/blog-category/company-updates'},
    {'id': 'codecademy-news', 'name': 'Codecademy',
     'url': 'https://www.codecademy.com/resources/blog/category/news'},
    # Sixty-sixth #82 expansion, verified live on 2026-12-14
    # (UTC) on the companies' own domains (matching
    # data/startup-research.json websites): CodeRabbit's
    # Newsroom (coderabbit.ai/newsroom) is a dated
    # first-party listing of its releases and stories,
    # current to its 23 Nov 2026 survey release and
    # carrying its 12 Aug 2026 Series C announcement;
    # third-party coverage entries link off-host and are
    # left alone by the same-host traversal. CodeSignal's
    # Press Releases listing (codesignal.com/newsroom/
    # press-releases/) is a dated first-party release
    # listing, current to its 10 Nov 2026 release.
    # Checked in this pass and deliberately not added:
    # Codefresh has no website in research data;
    # CodeCombat's blog mixes education and product
    # content with no clean news category; CodeHS
    # publishes a product changelog, not a news/press
    # listing. Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'coderabbit-news', 'name': 'CodeRabbit',
     'url': 'https://www.coderabbit.ai/newsroom'},
    {'id': 'codesignal-news', 'name': 'CodeSignal',
     'url': 'https://codesignal.com/newsroom/press-releases/'},
    # Sixty-seventh #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cohere's Newsroom (cohere.com/newsroom) is a
    # first-party recent-company-news listing, leading
    # with its AISLE/cubic acquisition expansion and
    # carrying its Aleph Alpha agreement announcement.
    # Cohesity's News listing (cohesity.com/newsroom/
    # news/) is a dated first-party press-release
    # listing, current to its 8 Dec 2026 Photon release.
    # Checked in this pass and deliberately not added:
    # Codex (codex.xyz) shows a blog heading but no
    # clean indexed news listing; Codi, Cofactory,
    # CoFiX and Cognosys have no website in research
    # data; Codified's blog is thought-leadership with
    # no news category; Coherence Neuro has no
    # first-party news listing. Candidates from these
    # sources stay review-only and unattributed until
    # article evidence matches, per the existing
    # frontier tests.
    {'id': 'cohere-news', 'name': 'Cohere',
     'url': 'https://cohere.com/newsroom'},
    {'id': 'cohesity-news', 'name': 'Cohesity',
     'url': 'https://www.cohesity.com/newsroom/news/'},
    # Sixty-eighth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # CoinDCX's Announcements archive (coindcx.com/
    # blog/announcements) is a dated first-party
    # listing of the latest news from CoinDCX,
    # current to 11 Dec 2026. Coinflow's blog
    # listing (coinflow.cash/blog/all) is a dated
    # first-party listing current to 11 Dec 2026,
    # carrying News-tagged company announcements
    # (Versine powering, Chicago Innovation Award,
    # Coinflow Spend launch). Checked in this pass
    # and deliberately not added: Coho Data and
    # Coily have no website in research data;
    # Cohort (getcohort.com) has no first-party news
    # listing; Coin Metrics has research/status
    # pages but no newsroom listing; Coin98's and
    # Coinfeeds' blogs are general crypto market
    # content, not company news listings; Coinbase
    # and CoinJar are already in the registry.
    # Candidates from these sources stay
    # review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'coindcx-news', 'name': 'CoinDCX',
     'url': 'https://coindcx.com/blog/announcements'},
    {'id': 'coinflow-news', 'name': 'Coinflow',
     'url': 'https://coinflow.cash/blog/all'},
    # Sixty-ninth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # CoinSwitch's Bulletin Board (coinswitch.co/
    # building-blocks/bulletin-board/) is its dated
    # first-party listing of "news, updates and
    # stories from the world of CoinSwitch", latest
    # entry the 28 Oct 2025 CoinSwitch Cares update.
    # Collective Health's Newsroom
    # (collectivehealth.com/newsroom/) is its
    # first-party news and announcements listing,
    # carrying same-host announcements current to
    # its 3 Dec 2026 HITRUST certification release
    # alongside press coverage. Checked in this
    # pass and deliberately not added: Coinmine,
    # Collaborate.com and Collections Labs have no
    # website in research data; CoinTracker's blog
    # is general crypto-tax and product content,
    # not a company news listing. Candidates from
    # these sources stay review-only and
    # unattributed until article evidence matches,
    # per the existing frontier tests.
    {'id': 'coinswitch-news', 'name': 'CoinSwitch',
     'url': 'https://coinswitch.co/building-blocks/bulletin-board/'},
    {'id': 'collective-health-news', 'name': 'Collective Health',
     'url': 'https://collectivehealth.com/newsroom/'},
    # Seventieth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Collectly's blog (collectly.co/blog, "The
    # latest news, tips and advice") carries its
    # dated first-party announcements alongside
    # general articles — the 9 Jul 2026 Epic
    # Showroom launch and 30 Apr 2026 Sunbit
    # partnership near the top, the Pledge Health
    # acquisition and $29M Series A further down.
    # Collibra's press-releases listing
    # (collibra.com/company/newsroom/press-releases)
    # is its dated first-party release index, 55
    # releases current to 3 Dec 2026. Checked in
    # this pass and deliberately not added:
    # Collective Retreats' press page is stale
    # third-party coverage; Collective.work has no
    # own-domain news listing; College Pulse's blog
    # is survey-research reports, not company
    # announcements. Candidates from these sources
    # stay review-only and unattributed until
    # article evidence matches, per the existing
    # frontier tests.
    {'id': 'collectly-news', 'name': 'Collectly',
     'url': 'https://www.collectly.co/blog'},
    {'id': 'collibra-news', 'name': 'Collibra',
     'url': 'https://www.collibra.com/company/newsroom/press-releases'},
    # Seventy-first #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Comanche Biopharma's news-and-events page
    # (comanchebiopharma.com/news-and-events) carries
    # its dated first-party press-release index —
    # 2 Dec 2025 leadership appointments, 8 Apr 2025
    # EMA orphan-drug designation, 17 Jan 2024 $75M
    # Series B close. comma.ai's blog
    # (blog.comma.ai, a subdomain of its corpus
    # website comma.ai) is its dated first-party
    # listing, current to the 5 Dec 2026 balltoss
    # post and the 23 Oct 2026 openpilot 0.11.2
    # release. Checked in this pass and deliberately
    # not added: Colossus, Comeet, Comfy Workflows
    # and CommandK have no website in the corpus;
    # Comento (comento.kr) and Command Zero
    # (cmdzero.io) have no own-domain news/blog
    # listing. Candidates from these sources stay
    # review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'comanche-biopharma-news', 'name': 'Comanche Biopharma',
     'url': 'https://comanchebiopharma.com/news-and-events'},
    {'id': 'comma-ai-news', 'name': 'comma.ai',
     'url': 'https://blog.comma.ai/'},
    # Seventy-second #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Common Fabric's Notebook listing
    # (commonfabric.com/notes/) carries its dated
    # first-party essays — 21 Oct 2026 'Fail small to
    # reach further', 17 Sep 2026 'Inverting the
    # physics of trust'. Commonwealth's blog
    # (blog.common.xyz, a subdomain of its corpus
    # website common.xyz) is its dated first-party
    # listing, current to the Mar 2026 Postcoins and
    # MCP-integration announcements. Checked in this
    # pass and deliberately not added: Command Zero
    # (cmdzero.io, checked slice 71) and Communion
    # (communion.games) have no own-domain news/blog
    # listing; CommandK, Common, Common Room, Common
    # Sense Machines and Community Gaming have no
    # website in the corpus; CommerceIQ's press page
    # (commerceiq.ai/press-news) mixes undated
    # third-party coverage with its own releases, so
    # it is not a clean first-party listing.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'common-fabric-news', 'name': 'Common Fabric',
     'url': 'https://commonfabric.com/notes/'},
    {'id': 'commonwealth-news', 'name': 'Commonwealth',
     'url': 'https://blog.common.xyz/'},
    # Seventy-third #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Compass Reg's blog listing
    # (compassregulatory.com/blog, linked from its
    # homepage navigation and footer) carries dated
    # first-party entries — 9 Sep 2026 ESA/FIFRA
    # compliance guide, 19 Aug 2026 EPA NAMs list
    # update, 31 Jul 2026 EPA bilingual labeling.
    # ComplyAdvantage's press-release listing
    # (complyadvantage.com/press-media/type/releases/)
    # is its dated first-party release index, current
    # to 11 Dec 2026 (G2 Winter 2027 Leader) and
    # 4 Dec 2026 (European FinCrime Tech Awards).
    # Checked in this pass and deliberately not
    # added: Community Labs' blog posts are stale
    # (2022-2024) with no listing linked from its
    # current homepage; Compass Therapeutics has no
    # own-domain news listing (releases run via
    # GlobeNewswire/SEC); Companion (dog training)
    # and Complex Polygon have no website in the
    # corpus; CompliMind's blog mixes third-party
    # coverage summaries with its own posts, so it
    # is not a clean first-party listing.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'compass-reg-news', 'name': 'Compass Reg',
     'url': 'https://compassregulatory.com/blog'},
    {'id': 'complyadvantage-news', 'name': 'ComplyAdvantage',
     'url': 'https://complyadvantage.com/press-media/type/releases/'},
    # Seventy-fourth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Complyance's blog listing
    # (complyance.com/resource-type/blog) is its
    # first-party article index, including 'What's
    # New in Complyance: Agents That Find, Collect,
    # and Cross-Check Your Evidence' and 'Complyance
    # Raises $20M Series A Led by GV'. Conduit's blog
    # listing (conduit.xyz/blog) is its first-party
    # article index, leading with 'Handling OP Stack
    # Upgrades: The Karst Prestate' and 'Introducing
    # Conduit DA'. Checked in this pass and
    # deliberately not added: Composo has dated posts
    # under /post/ but no blog/news index listing;
    # Compound in the corpus is the DeFi protocol
    # (compound.finance, now compound.xyz) with no
    # own-domain blog/news listing — the
    # compoundplanning.com newsroom belongs to a
    # different company that is not in the corpus, so
    # it must not be registered as Compound;
    # Comprehend Systems has no website in the
    # corpus; Compular, comstruct, Concurrence and
    # ConductorAI show no blog/news listing on their
    # homepages; Conduct's /blog page renders no
    # dated entries.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'complyance-news', 'name': 'Complyance',
     'url': 'https://www.complyance.com/resource-type/blog'},
    {'id': 'conduit-news', 'name': 'Conduit',
     'url': 'https://www.conduit.xyz/blog'},
    # Seventy-fifth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # ConfigHub's Blog and News listing
    # (confighub.com/news) carries dated first-party
    # entries, leading with 5 Nov 2026 'No human in
    # the loop? Agents manage a Sveltos fleet in
    # ConfigHub' and 1 Oct 2026 'Is my configuration
    # repo a database?' (a segregated 'In the press'
    # section sits below the first-party listing).
    # Confluent's press-release listing
    # (confluent.io/press-releases/) is its dated
    # first-party release index, current to 4 Nov
    # 2026 (Streamhouse Architecture) and 30 Jul 2026
    # (East Japan Railway adoption). Checked in this
    # pass and deliberately not added: Confida
    # (confida.ai) and ConfigAI (configai.co) show no
    # blog/news listing; Confide (getconfide.com) is
    # the messaging app, no longer maintained from
    # 15 Dec 2026, with no news listing (the GRC
    # company of the same name is a different
    # company); Conflixis releases run via
    # BusinessWire with no own-domain news listing;
    # Conduit Tech has no website in the corpus.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'confighub-news', 'name': 'ConfigHub',
     'url': 'https://confighub.com/news'},
    {'id': 'confluent-news', 'name': 'Confluent',
     'url': 'https://www.confluent.io/press-releases/'},
    # Seventy-sixth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Consensys's blog listing (consensys.com/blog)
    # is its dated first-party news/article index,
    # leading with 10 Dec 2026 'Our PQAI Commitment
    # for Lineth', 7 Dec 2026 'Our Post-Quantum
    # Commitment to Enterprise Besu' and 2 Nov 2026
    # Sovereign Network Interoperability press
    # release (older material sits at consensys.io;
    # corpus website is consensys.com).
    # Constantinople's insights listing
    # (cxnpl.com/resources/insights) carries its
    # first-party articles, leading with
    # 'Introducing Constantinople: The fabric for
    # banking's AI era'. Checked in this pass and
    # deliberately not added: Constance Therapeutics
    # (constancetherapeutics.com) has only two items
    # under /news/ with Webflow template suffixes in
    # the page titles — too thin to register.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'consensys-news', 'name': 'Consensys',
     'url': 'https://consensys.com/blog'},
    {'id': 'constantinople-news', 'name': 'Constantinople',
     'url': 'https://www.cxnpl.com/resources/insights'},
    # Seventy-seventh #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Constructor's blog listing (constructor.com/blog)
    # is its dated first-party article index, leading
    # with 7 Dec 2026 'Your Ranked Product Results,
    # Accessible Inside ChatGPT' and 5 Dec 2026 'Best
    # Agentic Commerce Platforms'. Contentful's news
    # category (contentful.com/blog/category/news/) is
    # its dated company-news index, leading with
    # 9 Dec 2026 'New from the Learning Center: Getting
    # Started with Palmata', 8 Dec 2026 Salesforce
    # Marketing/Commerce Cloud apps and 2 Dec 2026
    # Gartner DXP Leader recognition. Checked in this
    # pass and deliberately not added: Contactually and
    # Context.ai (no website in the corpus to verify a
    # first-party listing against).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'constructor-news', 'name': 'Constructor',
     'url': 'https://constructor.com/blog'},
    {'id': 'contentful-news', 'name': 'Contentful',
     'url': 'https://www.contentful.com/blog/category/news/'},
    # Seventy-eighth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Continua's blog archive (blog.continua.ai/archive)
    # is its dated first-party article index, leading
    # with 3 Jun 2026 'Introducing Wheelie!', 9 Apr 2026
    # 'The LoCoMo "Fair Fight"' and 26 Mar 2026
    # 'Agentic Testing Will Save You' (the blog root
    # renders no post listing in fetched text, so the
    # archive is registered). Contraline's news listing
    # (contraline.com/news) carries its dated releases,
    # leading with 4 Feb 2026 Population Council NES/T
    # licence, 8 Jun 2025 'Why Men Want Different Male
    # Contraceptives' and 20 May 2025 AUA Innovation
    # Nexus award. Checked in this pass and deliberately
    # not added: Control4 (press room is an undated
    # case-study listing, not dated releases; its blog
    # is consumer home-automation tips) and Convercent
    # (no website in the corpus to verify a first-party
    # listing against).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'continua-news', 'name': 'Continua',
     'url': 'https://blog.continua.ai/archive'},
    {'id': 'contraline-news', 'name': 'Contraline',
     'url': 'https://www.contraline.com/news'},
    # Seventy-ninth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Convex's news listing (news.convex.dev) is its
    # dated first-party article index, leading with
    # 21 Sep 2026 'Introducing Convex AI Gateway' and
    # 4 Aug 2026 'Convex raises a $57M Series B'.
    # Coplay's blog listing (coplay.dev/blog) is its
    # dated first-party article index, leading with
    # 26 Oct 2026 'Winding Down Legacy Coplay
    # Services', 26 Jun 2026 'Aura for Unity v0.15.0
    # Powered by Coplay' and 16 Mar 2026 'Ramen
    # Acquires Coplay'. Checked in this pass and
    # deliberately not added: Convey (convey.dev/blog
    # renders only its single 17 Jun 2026 Series A
    # post, no article index listing); Cool Planet
    # Energy Systems (no website in the corpus to
    # verify a first-party listing against); Coop
    # Records (cooprecords.xyz is now an events site
    # with no blog/news listing; its writing lives on
    # third-party paragraph.com).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'convex-news', 'name': 'Convex',
     'url': 'https://news.convex.dev/'},
    {'id': 'coplay-news', 'name': 'Coplay',
     'url': 'https://coplay.dev/blog'},
    # Eightieth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cortea's blog listing (cortea.ai/blog) is its
    # dated first-party article index, leading with
    # 10 Dec 2026 'ETL rolls out Cortea's AI agents
    # to all audit teams', 25 Nov 2026 'PSP Munich
    # and Cortea enter partnership' and 16 Jun 2026
    # 'Cortea raises \u20ac12M to transform audit
    # quality with AI'. Cotool's blog listing
    # (cotool.ai/blog) is its dated first-party
    # article index, leading with 26 Oct 2026
    # 'Jevons for Cybersecurity', 29 Jul 2026
    # 'Introducing Cotool Router' and 5 Mar 2026
    # 'Announcing our $7.4m seed fundraising'.
    # Checked in this pass and deliberately not
    # added: Copper (CRM) (copper.com/press is a
    # press-kit page with no dated article listing);
    # Coram AI (dated /news/ articles exist but
    # coram.ai/news 404s and its blog categories are
    # SEO guides, no news index); Cord, Cord
    # Project, Corduro, CoreOS, Corrily (no website
    # in the corpus); Core Loop, Cortexa, Cortisonic,
    # Corvus AI, Cosmart, Cosmos, Cota Robotics and
    # Cotiss (no dated first-party listing found on
    # the corpus domain).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cortea-news', 'name': 'Cortea',
     'url': 'https://cortea.ai/blog'},
    {'id': 'cotool-news', 'name': 'Cotool',
     'url': 'https://www.cotool.ai/blog'},
    # Eighty-first #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Counsel Health's newsroom listing
    # (counselhealth.com/newsroom) is its dated
    # first-party press index, leading with 17 Nov
    # 2026 'Rethinking the economics of AI-native
    # primary care: An ROI analysis', 10 Nov 2026
    # 'Oura to acquire Counsel Health' and 27 Oct
    # 2026 GLP-1 weight management launch. Courier's
    # product-news listing
    # (courier.com/blog/tag/product-news) is its
    # dated first-party release index (48 articles;
    # the main /blog mixes SEO guides, cf. Contentful
    # news category slice 77), leading with 10 Dec
    # 2026 'Holiday product updates', 2 Dec 2026
    # 'Direct Connect for WhatsApp' and 19 Nov 2026
    # 'Feedback API'.
    # Checked in this pass and deliberately not
    # added: Cotopaxi (Common Thread archive is
    # undated consumer stories; UK subdomain
    # blogs/news is regional gift guides — no dated
    # first-party news listing on the corpus
    # domain); CounterCurrent (no news/blog listing
    # found; coverage is third-party/LinkedIn);
    # Couple, Coupleness (no website in the corpus).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'counsel-health-news', 'name': 'Counsel Health',
     'url': 'https://www.counselhealth.com/newsroom'},
    {'id': 'courier-news', 'name': 'Courier',
     'url': 'https://www.courier.com/blog/tag/product-news'},
    # Eighty-second #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Covalent's blog (covalenthq.com/blog) is its
    # dated first-party listing, leading with 18 Nov
    # 2026 'Following the money onchain with GoldRush
    # Fund Flow Tracer', 11 Nov 2026 'Backtest a
    # Hyperliquid Strategy by Describing It' and 4 Nov
    # 2026 'Hyperliquid Trader Tracker: PnL Cohorts
    # and Wallet Profiles'. Covalent Networks' blog
    # (covalentnetworks.com/blog) is its dated
    # first-party company-news/product-updates index,
    # leading with 8 Sep 2026 'From Navy Nuke to
    # Aerospace Leader', 4 Sep 2026 'Class Scheduling'
    # and 'Covalent supports SCORM'. Both were the
    # immediate alphabetical successors to Courier in
    # the corpus, so no candidates were checked and
    # skipped in this pass.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'covalent-news', 'name': 'Covalent',
     'url': 'https://www.covalenthq.com/blog'},
    {'id': 'covalent-networks-news', 'name': 'Covalent Networks',
     'url': 'https://www.covalentnetworks.com/blog'},
    # Eighty-third #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cover Genius's blog
    # (covergenius.com/resources/blog/) is its dated
    # first-party listing, leading with 9 Dec 2026
    # 'Gig Economy Insurance: The Coverage Gap and
    # How Platforms Are Closing It', 3 Dec 2026
    # 'After the FAA Ground Stop' and 1 Dec 2026
    # 'Parametric Insurance Solutions'. Covera
    # Health's news page (coverahealth.com/news.html)
    # is its dated first-party news index, leading
    # with 9 Dec 2026 'AT&T and Covera Health
    # Collaborate', 2 Nov 2026 leadership
    # appointments and 6 Jul 2026 chief clinical
    # officer appointment. Checked and not added:
    # Covariant (no updates since Aug 2024 Amazon
    # deal), Covenant (no first-party news listing
    # found), CovenantIQ (resources listing is
    # undated), Cover and CoverWallet (no corpus
    # website).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cover-genius-news', 'name': 'Cover Genius',
     'url': 'https://covergenius.com/resources/blog/'},
    {'id': 'covera-health-news', 'name': 'Covera Health',
     'url': 'https://www.coverahealth.com/news.html'},
    # Eighty-fourth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cowboy Space Corporation's news listing
    # (cowboyspace.com/news) is its dated first-party
    # index, leading with 26 Oct 2026 'Introducing
    # Big Iron', 20 Oct 2026 'Getting Satellite Data
    # to Earth Faster with NOAA', 1 Oct 2026 'Our
    # First Mission Takes Flight' and 11 May 2026
    # 'Introducing Cowboy Space: A $275 Million
    # Series B'. Crash Override's blog listing
    # (crashoverride.com/blog/) is its dated
    # first-party article index, leading with 17 Nov
    # 2026 'Lines of Code Is a Terrible Productivity
    # Metric', 20 Sep 2026 'Don't Outsource Your
    # Judgment' and 28 Apr 2026 'Easily track Linux
    # binary provenance with Chalk'. Checked and not
    # added: Coverbase (content-library listing cards
    # are undated), Coverstar (no first-party
    # news/blog listing on coverstar.app), CoverWallet
    # and Covestor (no corpus website), Coviu (blog
    # listing undated and stale; press page ends Mar
    # 2024), Cowboy (press room is an undated
    # press-kit/about page), Cozy (property
    # management) (no corpus website), Cozy Finance
    # and Crabi (no dated first-party listing found;
    # coverage is third-party), Cradle (blog listing
    # cards are undated).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cowboy-space-corporation-news',
     'name': 'Cowboy Space Corporation',
     'url': 'https://www.cowboyspace.com/news'},
    {'id': 'crash-override-news', 'name': 'Crash Override',
     'url': 'https://crashoverride.com/blog/'},
    # Eighty-fifth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # CREATE Medicines has no /news page (404); its
    # nav 'News' points to the dated press-release
    # listing on its homepage
    # (createmedicines.com/#news), leading with
    # 6 Nov 2026 Jefferies meetings, 27 Oct 2026
    # APLAR workshop and 28 Aug 2026 WestGene
    # collaboration. Creatio's News and Events
    # listing (creatio.com/company/news) is its
    # dated first-party index, leading with 10 Dec
    # 2026 AI Summit New York, 9 Dec 2026 GITEX
    # Global and 9 Dec 2026 QKS Group Leader.
    # Checked and not added: Crater Studios (press
    # page is a static press kit, no dated listing),
    # Createra, Creative Juice and CreativeLive
    # (no corpus website).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'create-medicines-news',
     'name': 'CREATE Medicines',
     'url': 'https://createmedicines.com/#news'},
    {'id': 'creatio-news', 'name': 'Creatio',
     'url': 'https://www.creatio.com/company/news'},
    # Eighty-sixth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Crediflow AI's blog listing (crediflow.ai/blog)
    # is its dated first-party index, leading with
    # 27 Oct 2026 'AI Tools for Private Credit and
    # Direct Lenders', 7 Oct 2026 Flow Credit Memo
    # launch and 16 Sep 2026 Finance Connect
    # membership. Credit Benchmark's News & Press
    # listing (creditbenchmark.com/research/
    # in-the-press/) is its dated first-party index,
    # leading with 3 Dec 2026 Novellus collaboration,
    # 25 Nov 2026 Risk.net award and 19 Nov 2026
    # 2027 default-risk outlook. Checked and not
    # added: CreatorDAO (homepage only, no dated
    # first-party listing).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'crediflow-ai-news', 'name': 'Crediflow AI',
     'url': 'https://www.crediflow.ai/blog'},
    {'id': 'credit-benchmark-news',
     'name': 'Credit Benchmark',
     'url': 'https://www.creditbenchmark.com/research/in-the-press/'},
    # Eighty-seventh #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Credit Karma's press-releases archive
    # (creditkarma.com/about/releases) is its dated
    # first-party index, leading with 20 Oct 2026
    # Credit Karma Tax launch, 23 Jul 2026 debt
    # clarity and 7 May 2026 financial invisibility.
    # Cresta's press-releases listing
    # (cresta.com/press) is its dated first-party
    # index, leading with 8 Dec 2026 Cresta Wave
    # products, 12 Nov 2026 Journey Intelligence and
    # 11 Nov 2026 Japan launch. Checked and not
    # added: CreditBook (only stale 2023/Mar 2024
    # MSME index posts, no dated listing), Creditop
    # (no own-domain listing), Credora (blog now on
    # credora.network, not corpus credora.io, after
    # RedStone acquisition), Credyt (SEO guide blog,
    # no company news).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'credit-karma-news', 'name': 'Credit Karma',
     'url': 'https://www.creditkarma.com/about/releases'},
    {'id': 'cresta-news', 'name': 'Cresta',
     'url': 'https://cresta.com/press'},
    # Eighty-eighth #82 expansion, verified live on
    # 2026-12-14 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cribl's press-releases listing (cribl.io/news/)
    # is its dated first-party index, leading with
    # 17 Nov 2026 Gartner Magic Quadrant Leader,
    # 12 Nov 2026 AI 100 and 10 Nov 2026 Tero
    # acquisition. Criteo's News listing
    # (criteo.com/news/) is its dated first-party
    # index, leading with 16 Nov 2026 Adam Marki
    # appointment, 12 Nov 2026 MSCI inclusion and
    # 10 Nov 2026 Adore Beauty retail media. Checked
    # and not added: Crew (recruiting CRM, crew.work
    # hiring guide only, no dated listing), Crewpoint
    # (no own-domain listing), Crews by CORE (no
    # corpus website), Crexi (blog index renders
    # sample placeholder content, no dated listing).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cribl-news', 'name': 'Cribl',
     'url': 'https://cribl.io/news/'},
    {'id': 'criteo-news', 'name': 'Criteo',
     'url': 'https://www.criteo.com/news/'},
    # Eighty-ninth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cross River Bank's newsroom
    # (crossriver.com/newsroom) is its dated
    # first-party press-release index, leading with
    # the 10 Dec 2026 Skyfire Know Your Agent pilot
    # and the 23 Nov 2026 LendingUSA Bitcoin-secured
    # loans launch. Crossmint's resources listing
    # (crossmint.com/resources) is its dated
    # first-party announcement index, leading with
    # 8 Dec 2026 post-quantum readiness, 2 Dec 2026
    # quorum signers and 18 Nov 2026 Menta launch.
    # Checked and not added: Crossbeam (press page
    # stale since Nov 2024), CrossCourtAI (insights
    # is a market newsletter, not company news),
    # Crossing Minds (team joined OpenAI; no longer
    # operating independently).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cross-river-bank-news',
     'name': 'Cross River Bank',
     'url': 'https://www.crossriver.com/newsroom'},
    {'id': 'crossmint-news', 'name': 'Crossmint',
     'url': 'https://www.crossmint.com/resources'},
    # Ninetieth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Crusoe Energy's newsroom
    # (crusoe.ai/resources/newsroom) is its dated
    # first-party announcement index, leading with
    # 8 Dec 2026 United Way of Abilene housing
    # partnership, 2 Dec 2026 Waabi autonomous-truck
    # partnership and 23 Nov 2026 Abilene STEM
    # scholarships. CUR8's blog (cur8.earth/blog)
    # is its dated first-party announcement index,
    # leading with 19 Nov 2026 voluntary carbon
    # market, 12 Nov 2026 Carbon at Risk and 2 Nov
    # 2026 Navigate launch, and carrying its funding
    # announcements (2 Mar 2026 Acario investment,
    # 22 Sep 2025 Airbus Ventures seed).
    # Checked and not added: Crowd Cow (press kit
    # stale, latest releases 2018-2019), Crux (blog
    # is undated insights/analysis, no dated
    # announcement index), CryptoQuant (blog is
    # on-chain research, media page is third-party
    # citations), Cuenca (no own-domain news
    # listing found), Culture Amp (already
    # registered), CUR8 news page (undated
    # third-party coverage), Currencycloud (own
    # press archive stale under Visa), Current
    # (press resources off corpus domain, undated
    # in-the-news list), Cursor (rebranded).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'crusoe-energy-news',
     'name': 'Crusoe Energy',
     'url': 'https://www.crusoe.ai/resources/newsroom'},
    {'id': 'cur8-news', 'name': 'CUR8',
     'url': 'https://www.cur8.earth/blog'},
    # Ninety-first #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Custodia Bank's press page
    # (custodiabank.com/press/) is its dated
    # first-party press-release index, leading with
    # 19 Oct 2026 Participate & Hazel tokenized-deposit
    # loan payment, then the Hazel unified-token
    # infrastructure release and its tokenized-deposit
    # launch releases. CX2's newsroom
    # (cx2.com/newsroom) is its first-party
    # announcement index, leading with 30 Oct 2026
    # ACS counter-drone partnership and 1 Oct 2026
    # Vadris SDR launch, and carrying its $31m
    # Series A announcement.
    # Checked and not added: Curie.Bio (no own-domain
    # news listing found), Curio/Curv (no website in
    # corpus), Curtsy (blog is fashion editorial),
    # Curve Health (press page mixes undated
    # third-party coverage, blog stale May 2024),
    # Cut+Dry (success stories/insights, no dated
    # announcement index), Cutover (blog-and-news
    # leads with insights/guides), Cutr/Cuttable
    # (no dated announcement index found).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'custodia-bank-news', 'name': 'Custodia Bank',
     'url': 'https://custodiabank.com/press/'},
    {'id': 'cx2-news', 'name': 'CX2',
     'url': 'https://www.cx2.com/newsroom'},
    # Ninety-second #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # CYGNVS's press-releases index
    # (cygnvs.com/resource-type/press-releases/) is
    # its first-party press-release listing, with
    # dated releases including 8 Dec 2026 Winter 2026
    # Intellyx Digital Innovator, 3 Dec 2026 CRN
    # Stellar Startup and 19 Nov 2026 Outage
    # Communications Hub. Cyera's press-releases
    # index (cyera.com/press-releases) is its
    # first-party company-announcements listing,
    # with dated releases including 30 Nov 2026
    # AWS strategic collaboration agreement and
    # 10 Nov 2026 platform expansion at datasecAI.
    # Checked and not added: Cyber (formerly
    # CyberConnect) blog mixes ecosystem/editorial
    # posts and its latest announcement is Feb 2026,
    # CyberGRX (no website in corpus), Cyble
    # (already registered earlier in the registry).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cygnvs-news', 'name': 'CYGNVS',
     'url': 'https://cygnvs.com/resource-type/press-releases/'},
    {'id': 'cyera-news', 'name': 'Cyera',
     'url': 'https://www.cyera.com/press-releases'},
    # Ninety-third #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cymbal's blog (cymbal.co/blog) is its dated
    # first-party announcement index, leading with
    # 31 Oct 2026 1015 Folsom customer story, 20 Oct
    # 2026 Cymbal Agent private beta, 23 Sep 2026
    # Instagram DMs and 2 Sep 2026 Cymbal MCP beta.
    # Cyngn's press-releases index (cyngn.com/pr) is
    # its first-party press-release listing, with
    # dated releases including 26 Oct 2026 SOC 2
    # Type II examination, 12 Oct 2026 DriveMod
    # EasyLaunch and 9 Oct 2026 autonomous fleet
    # footprint expansion.
    # Checked and not added: Cymbal (blockchain
    # explorer) (no website in corpus).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cymbal-news', 'name': 'Cymbal',
     'url': 'https://cymbal.co/blog'},
    {'id': 'cyngn-news', 'name': 'Cyngn',
     'url': 'https://www.cyngn.com/pr'},
    # Ninety-fourth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Cypress's Company blog category
    # (cypress.io/blog/category/Company) is its
    # first-party company-announcement index, leading
    # with its Cypress Cloud systems post, the
    # Aug 2026 security-incident record and the
    # Cypress Cloud MCP general-availability post,
    # and carrying its $40M Series B announcement.
    # Cytely's news index (cytely.io/resources/news)
    # is its first-party announcement listing,
    # leading with its Science Exchange verified-
    # supplier and SLAS2027 Innovation AveNEW posts,
    # and carrying its Oct 2025 funding announcement.
    # Checked and not added: Cypher (crypto neobank)
    # (blog stale, acquired by Nium/wound down),
    # Cypherock (SEO blog), Cyphort (no website in
    # corpus), D2G Oncology and D3 Global (no
    # own-domain news listing found).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'cypress-news', 'name': 'Cypress',
     'url': 'https://www.cypress.io/blog/category/Company'},
    {'id': 'cytely-news', 'name': 'Cytely',
     'url': 'https://www.cytely.io/resources/news'},
    # Ninety-fifth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Daffy's What's New category
    # (daffy.org/resources/categories/whats-new-on-daffy)
    # is its first-party company-announcement index,
    # leading with its DAF to DAF, Daffy + Frec and
    # Daffy Turns 5 ($2B charitable assets) posts.
    # Dagger's blog (dagger.io/blog/) is its dated
    # first-party announcement index, leading with
    # 10 Nov 2026 Dagger for GitLab, 4 Nov 2026
    # Dagger for Entire, 29 Oct 2026 Dagger for
    # GitHub and 23 Oct 2026 Dagger 1.0 beta, and
    # carrying its $20M Series A announcement.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'daffy-news', 'name': 'Daffy',
     'url': 'https://www.daffy.org/resources/categories/whats-new-on-daffy'},
    {'id': 'dagger-news', 'name': 'Dagger',
     'url': 'https://dagger.io/blog/'},
    # Ninety-sixth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Dagster Labs' blog (dagster.io/blog) is its
    # dated first-party announcement index, leading
    # with 11 Dec 2026 How to Test Data Pipelines in
    # Python, 7 Dec 2026 Airflow 3 comparison and
    # 19 Nov 2026 Snowflake Marketplace post, and
    # carrying the 13 Jul 2026 Prefect acquisition
    # letter; the brand and blog remain active after
    # that acquisition. Daily's blog (daily.co/blog)
    # is its first-party announcement index, leading
    # with the Deepgram acquisition announcement
    # (29 Oct 2026) and 15 Oct 2026 PhoneLLM Alpha 2,
    # with the service continuing under Deepgram.
    # Both are the immediate alphabetical successors
    # to Dagger; none skipped.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'dagster-labs-news', 'name': 'Dagster Labs',
     'url': 'https://dagster.io/blog'},
    {'id': 'daily-news', 'name': 'Daily',
     'url': 'https://www.daily.co/blog'},
    # Ninety-seventh #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Damora Therapeutics' investor-relations News
    # Releases index (ir.damoratx.com/news-and-events/
    # news-releases) is its dated first-party release
    # index, leading with 1 Dec 2026 and 5 Nov 2026
    # inducement-grant releases and the 4 Nov 2026
    # third-quarter results release. Dandelion
    # Energy's post archive (dandelionenergy.com/
    # category/post) is its dated first-party index,
    # leading with the 1 Oct 2026 Vermont Gas
    # geothermal partnership and 23 Sep 2026 Virginia
    # post, and carrying its $40M Series C close.
    # Daily Harvest was checked and not added: its
    # blog is recipe/nutrition SEO content, with
    # announcements issued via PR Newswire. Both
    # additions are the next alphabetical successors
    # to Daily after that skip.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'damora-therapeutics-news',
     'name': 'Damora Therapeutics',
     'url': 'https://ir.damoratx.com/news-and-events/news-releases'},
    {'id': 'dandelion-energy-news',
     'name': 'Dandelion Energy',
     'url': 'https://dandelionenergy.com/category/post'},
    # Ninety-eighth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Darwinbox's newsroom Press Release index
    # (newsroom.darwinbox.com/press-release) is its
    # dated first-party release index, leading with
    # the 11 Nov 2026 Claude Connector launch and
    # carrying its US$40M Teachers' Venture Growth
    # (14 Aug 2025) and $140M Partners Group/KKR
    # (5 Mar 2025) releases. DataHub's News index
    # (datahub.com/news, "Latest News and Press
    # Releases") is its dated first-party index,
    # leading with the 12 Nov 2026 BigID partnership
    # and carrying its $35M Series B announcement
    # (20 May 2025). Dare Drop was checked and not
    # added: its blog is influencer-marketing
    # guides/lessons, not company announcements.
    # Darwin Homes was checked and not added:
    # blog.darwinhomes.com serves its homepage with
    # no post index, and announcements issue via
    # Pagaya/Business Wire since its 2023
    # acquisition. Darwinium is already registered
    # from an earlier expansion. Dashbird was
    # checked and not added: its Updates archive
    # stops in 2021. Both additions are the next
    # alphabetical successors to Dandelion Energy
    # after those skips (Dapper Labs and DarcMatter
    # were already skipped in slice 97).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'darwinbox-news', 'name': 'Darwinbox',
     'url': 'https://newsroom.darwinbox.com/press-release'},
    {'id': 'datahub-news', 'name': 'DataHub (Acryl Data)',
     'url': 'https://datahub.com/news/'},
    # Ninety-ninth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Databricks' News blog-tag index
    # (databricks.com/blog/tag/news) is its dated
    # first-party announcement index, leading with
    # the 10 Dec 2026 Genie for Financial Services
    # post and carrying the 8 Dec 2026 UAE office
    # expansion and 30 Nov 2026 Databricks Ventures
    # investment in Empirical Security. Dataiku's
    # Newsroom (dataiku.com/company/news) is its
    # dated first-party index, leading with the
    # 23 Nov 2026 IDC MarketScape Leader release
    # and carrying the 27 Oct 2026 Headless launch.
    # Databricks is a backfill: it sits immediately
    # before Datacoral, DataFleets and DataGravity
    # (none with a website in the research file)
    # and DataHub in research-file order, and was
    # missed by slice 98. Dataiku is the next
    # alphabetical successor to DataHub.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'databricks-news', 'name': 'Databricks',
     'url': 'https://www.databricks.com/blog/tag/news'},
    {'id': 'dataiku-news', 'name': 'Dataiku',
     'url': 'https://www.dataiku.com/company/news'},
    # One-hundredth #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # DataRobot's Press Releases index
    # (datarobot.com/newsroom/press/) is its dated
    # first-party announcement index, leading with
    # the 17 Nov 2026 Dell Technologies sovereign
    # agentic AI release and carrying the 13 Oct
    # 2026 Etisalat UAE partnership and 22 Jul 2026
    # AI control release. dbt Labs' Blog
    # (getdbt.com/blog) is its dated first-party
    # index, leading with What's new in dbt:
    # November 2026 (17 Nov 2026) and carrying the
    # 20 Oct 2026 dbt State free-plan post. Between
    # Dataiku and DataRobot in research-file order:
    # Dataleap (undated docs changelog only),
    # Dataline Labs (no news listing), Datanomik
    # and Datanyze (SEO guide blogs, no dated
    # announcement index), DataPad (no website).
    # Between DataRobot and dbt Labs: DataSnipper
    # (undated resource-centre listing), DataStax,
    # Datorama, Datos IO, Datrium, Datum Source
    # and Daze (no website), Datum (no news
    # listing on datum.co), Daydream (announcements
    # via LinkedIn/Substack, no own-domain index).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'datarobot-news', 'name': 'DataRobot',
     'url': 'https://www.datarobot.com/newsroom/press/'},
    {'id': 'dbt-labs-news', 'name': 'dbt Labs',
     'url': 'https://www.getdbt.com/blog'},
    # One-hundred-first #82 expansion, verified live on
    # 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Dealpath's News category
    # (dealpath.com/resources/resources-categories/news/)
    # is its dated first-party milestones/media index,
    # leading with CRE's Aspiring Leaders of 2026
    # (GlobeSt, 2 Jun 2026) and carrying the Avison Young
    # Dealpath Connect release (6 May 2026) and the
    # Cushman & Wakefield partnership (6 Mar 2026).
    # Decagon's Blog (decagon.ai/blog) is its dated
    # first-party index, leading with How we built
    # adherence-bench (11 Dec 2026) and carrying the
    # Arcus launch (3 Dec 2026) and Missions (12 Nov
    # 2026). Between dbt Labs and Dealpath in
    # research-file order: Dealops (pricing-guide blog
    # posts only, no dated announcement index). Between
    # Dealpath and Decagon: DeBank (no own-domain news
    # or blog index; announcements via its Stream
    # social layer).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'dealpath-news', 'name': 'Dealpath',
     'url': 'https://www.dealpath.com/resources/resources-categories/news/'},
    {'id': 'decagon-news', 'name': 'Decagon',
     'url': 'https://decagon.ai/blog'},
    # One-hundred-second #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Decentraland's Blog (decentraland.org/blog) is its
    # dated first-party announcements index, leading
    # with the Creator Fund launch (11 Nov 2026) and
    # carrying Halloweeks 2026 (5 Oct 2026) and the
    # Epic Games Store launch (30 Mar 2026). Deck's Blog
    # (deck.co/blog) is its dated first-party index,
    # carrying the Routines announcement (3 Dec 2026)
    # and its $12M Series A post (22 Apr 2025) alongside
    # knowledge-base posts. Between Decentraland and
    # Deck in research-file order: Decibel Therapeutics
    # and Decide (no website), Decima2 (decima.co.uk
    # blog is marketing-approach content, no
    # announcement index), Decisionly (no own-domain
    # blog or news index; announcements via LinkedIn
    # and trade press).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'decentraland-news', 'name': 'Decentraland',
     'url': 'https://decentraland.org/blog'},
    {'id': 'deck-news', 'name': 'Deck',
     'url': 'https://deck.co/blog'},
    # One-hundred-third #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Deepcell's Blog (deepcell.com/blog) is its dated
    # first-party index, leading with The midden and
    # the medical record (3 Dec 2026) and carrying
    # A nose for cancer (28 Jul 2026) and Shape of
    # My Cell (1 Apr 2026). DeepL's Blog
    # (app.deepl.com/en/blog) is its dated first-party
    # index, leading with Building for Europe's
    # sovereignty needs (6 Oct 2026) and carrying its
    # MCP availability post (22 Sep 2026) and DeepL
    # Voice post (15 Sep 2026). Between Deck and
    # Deepcell in research-file order: Decodable
    # (blog stale Jan 2025, now part of Redis), Deel
    # (resource-hub cards undated), Deep Sentinel
    # (SEO guide blog). Between Deepcell and DeepL:
    # deepdots (no dated index; scattered posts),
    # DeepFlow (ML reading-group blog, no dated
    # announcement index), Deepgram (announcements
    # index cards undated).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'deepcell-news', 'name': 'Deepcell',
     'url': 'https://www.deepcell.com/blog'},
    {'id': 'deepl-news', 'name': 'DeepL',
     'url': 'https://app.deepl.com/en/blog'},
    # One-hundred-fourth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Deepnote's Blog (deepnote.com/blog) is its dated
    # first-party index, leading with Meet agentic
    # apps (updated 19 Nov 2026) and carrying How data
    # teams are actually building the context layer
    # (updated 1 Sep 2026). deepset's News
    # (deepset.ai/news) is its dated first-party press
    # index, leading with its govdigital framework
    # contract post (30 Nov 2026) and carrying its
    # NVIDIA reference architecture post (21 Oct
    # 2026). Between DeepL and Deepnote in
    # research-file order: Deeplify (no own-domain
    # blog/news index), DeepMap (no website). Between
    # Deepnote and deepset: DeepScribe (news index
    # cards undated).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'deepnote-news', 'name': 'Deepnote',
     'url': 'https://deepnote.com/blog'},
    {'id': 'deepset-news', 'name': 'deepset',
     'url': 'https://www.deepset.ai/news'},
    # One-hundred-fifth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Defense Unicorns' Latest News
    # (defenseunicorns.com/news/) is its dated
    # first-party index, leading with a December 2026
    # item and carrying its CMMC solution launch
    # (October 2026) and $350M IDIQ award
    # (September 2026). Defined Networking's Blog
    # (defined.net/blog/) is its dated first-party
    # index, leading with Enroll a whole fleet with
    # one join key (3 Dec 2026) and carrying its
    # Nebula system-DNS post (12 Nov 2026). Between
    # deepset and Defense Unicorns in research-file
    # order: DeepTrust (no own-domain blog/news
    # index), Deeptune (joining Mercor; homepage
    # links out, no blog index), Deepr (no blog/news
    # index), Deeto (marketing blog now on
    # deeto.com, not its research-file website).
    # Between Defense Unicorns and Defined
    # Networking: Deferred (eng-blog and resource
    # posts undated, no dated index).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'defense-unicorns-news', 'name': 'Defense Unicorns',
     'url': 'https://defenseunicorns.com/news/'},
    {'id': 'defined-networking-news', 'name': 'Defined Networking',
     'url': 'https://www.defined.net/blog/'},
    # One-hundred-sixth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Definitive's Blog (definitive.fi/blog) is its
    # dated first-party index, carrying How Moonshot
    # Built Auto Sell on Definitive Flash (Dec 2026),
    # the Night Desk Flash item (Oct 2026) and the
    # Matcha Flash case study (Sep 2026). Degreed's
    # Newsroom (degreed.com/experience/newsroom/) is
    # its dated first-party index, leading with
    # Degreed Agents (6 Oct 2026) and carrying its
    # Chief Product Officer appointment (27 May 2026).
    # Between Definitive and Degreed in research-file
    # order: Deft Robotics (no own-domain blog/news
    # index found; site carries product and careers
    # pages only).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'definitive-news', 'name': 'Definitive',
     'url': 'https://www.definitive.fi/blog'},
    {'id': 'degreed-news', 'name': 'Degreed',
     'url': 'https://degreed.com/experience/newsroom/'},
    # One-hundred-seventh #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Deliveroo's News and Insights index
    # (merchants.deliveroo.com/news-and-insights) is its
    # dated first-party index, carrying dated Deliveroo
    # news items including its FIFA World Cup
    # Tournament Supporter item (17 Nov 2025) and
    # What's new on Deliveroo: September 2025
    # (28 Sep 2025). Delve Bio's Newsroom
    # (delve.bio/company/newsroom/) is its dated
    # first-party index, leading with the Quest
    # Diagnostics item (14 Dec 2026) and the Delve
    # Detect Plasma launch (14 Oct 2026).
    # Between Degreed and Delve Bio in research-file
    # order, checked and not added: dejavu and
    # Delicious (no website), Delabs Games (no
    # own-domain blog/news index found), Delighted
    # and Deliverr (no website), Delivus (no
    # own-domain blog/news index found), Delphia
    # Therapeutics (news index cards undated),
    # Delphix (no website).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'deliveroo-news', 'name': 'Deliveroo',
     'url': 'https://merchants.deliveroo.com/news-and-insights'},
    {'id': 'delve-bio-news', 'name': 'Delve Bio',
     'url': 'https://www.delve.bio/company/newsroom/'},
    # One-hundred-eighth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Demand-Genius's blog (demand-genius.com/blog) is
    # its dated first-party index, leading with the
    # GEO partner red-flags post (9 Dec 2026) and
    # carrying its Funding Announcement (27 Mar 2025).
    # Dentio's blog (dentio.com/en/blog/) is its dated
    # first-party index, leading with the Black Week
    # item (23 Nov 2026) and the Entteri partnership
    # (18 Nov 2026), and carrying the Andreessen
    # Horowitz pre-seed announcement (27 Jan 2026).
    # Between Delve Bio and Dentio in research-file
    # order, checked and not added: Demox Labs (no
    # own-domain blog/news index found), Denali
    # Therapeutics (investor news index returns 403
    # to the fetcher).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'demand-genius-news', 'name': 'Demand-Genius',
     'url': 'https://demand-genius.com/blog'},
    {'id': 'dentio-news', 'name': 'Dentio',
     'url': 'https://dentio.com/en/blog/'},
    # One-hundred-ninth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # Depict's Updates index (www.depict.ai/updates) is
    # its dated first-party index, leading with the
    # Actionable Insights release (11 Dec 2026) and
    # carrying its Q4 2026 / Q1 2027 roadmap item
    # (12 Nov 2026). Deputy's newsroom
    # (news.deputy.com/gb) is its dated first-party
    # press index, leading with the founders' return
    # as interim co-CEOs (13 Nov 2026) and carrying
    # the 1 Billion Shifts milestone (24 Mar 2026).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'depict-news', 'name': 'Depict',
     'url': 'https://www.depict.ai/updates'},
    {'id': 'deputy-news', 'name': 'Deputy',
     'url': 'https://news.deputy.com/gb'},
    # One-hundred-tenth #82 expansion, verified live
    # on 2026-12-15 (UTC) on the companies' own domains
    # (matching data/startup-research.json websites):
    # DerivaDEX Learn (learn.derivadex.com) is its
    # dated first-party updates index, leading with
    # 'What a Transaction Must Mean on a Derivatives
    # Exchange' (4 Jun 2026) and carrying the
    # Proposal #13 Guarded Launch II announcement
    # (23 Jan 2026). Descope's newsroom
    # (www.descope.com/newsroom) is its dated
    # first-party press index, leading with the
    # nine 2026 Top Workplaces awards (18 Nov 2026)
    # and carrying the Envoy delegated sign-in
    # announcement (4 Nov 2026). DermaScan was
    # checked and not added: no own-domain blog/news
    # index found. Candidates from these sources
    # stay review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'derivadex-news', 'name': 'DerivaDEX',
     'url': 'https://learn.derivadex.com/'},
    {'id': 'descope-news', 'name': 'Descope',
     'url': 'https://www.descope.com/newsroom'},
    # One-hundred-eleventh #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Descript's blog index
    # (www.descript.com/blog/articles) is its dated
    # first-party articles index, carrying the
    # product-update post 'Descript updates: Animate
    # text, layouts, search, and skills' (published
    # 3 Nov 2026). DevZero's blog (www.devzero.io/blog)
    # is its dated first-party index, carrying
    # 'DevZero Doesn't Tax Your Savings' (3 Aug 2026)
    # and the resilience/autoscaler post (8 May 2026).
    # Checked and not added: Design.com (SEO maker/tag
    # pages, no blog/news index), Desmos (Des-blog
    # stale, latest posts 2024), Deteqt and DevAI
    # (no own-domain blog/news index; press-wire
    # only), Determined AI (no website), Devoted
    # Health (resources index is undated wellness
    # content; press releases have no dated index).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'descript-news', 'name': 'Descript',
     'url': 'https://www.descript.com/blog/articles'},
    {'id': 'devzero-news', 'name': 'DevZero',
     'url': 'https://www.devzero.io/blog'},
    # One-hundred-twelfth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Dexterity's blog (dexterity.ai/blog)
    # is its dated first-party index, carrying the
    # FedEx Hagerstown deployment post (30 Jul 2026)
    # and 'Introducing Instinct' (14 Apr 2026). DFNS's
    # blog (dfns.co/blog) is its dated first-party
    # index, carrying 'Policies for Initiators'
    # (15 Dec 2026) and 'Welcome Kevin Blackwell'
    # (14 Dec 2026). Checked and not added: DFINITY
    # Foundation (no own-domain blog/news index
    # found; announcements via third parties/social),
    # DFlow (blog articles exist but no dated index
    # verified). Candidates from these sources stay
    # review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'dexterity-news', 'name': 'Dexterity',
     'url': 'https://dexterity.ai/blog'},
    {'id': 'dfns-news', 'name': 'DFNS',
     'url': 'https://dfns.co/blog'},
    # One-hundred-thirteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Dialogue's News and releases index
    # (nowdialogue.com/news.html) is its dated
    # first-party release index, carrying 'One theme,
    # or all of them' (16 Nov 2026) and 'The AI
    # Shopping Assistant is live' (3 Nov 2026).
    # Digital Diagnostics' Insights index
    # (www.digitaldiagnostics.com/resources/insights/)
    # is its dated first-party index, carrying the
    # TIME World's Top HealthTech Companies of 2026
    # post (18 Sep 2026). Checked and not added:
    # Dgraph Labs and Dharma and Digit (no website),
    # DHI-AI (no own-domain blog/news index), Dia&Co
    # (fashion style/SEO blog), Dialog (SEO comparison
    # guides), Dialpad (announcements index cards
    # undated), Diem (updates stale, wound down
    # Jan 2022), Digg (no own-domain blog/news index).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'dialogue-news', 'name': 'Dialogue',
     'url': 'https://nowdialogue.com/news.html'},
    {'id': 'digital-diagnostics-news',
     'name': 'Digital Diagnostics',
     'url': 'https://www.digitaldiagnostics.com/resources/insights/'},
    # One-hundred-fourteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): DigitalOcean's blog
    # (www.digitalocean.com/blog) is its dated
    # first-party index, carrying 'Build, ship, and
    # debug apps with DigitalOcean Harness Runtime
    # and App Platform' (published 9 Dec 2026).
    # Digits' blog (digits.com/blog/) is its dated
    # first-party index, carrying 'Meet your
    # digits—the first accounting agents you can
    # count on' (published 7 Dec 2026). Checked and
    # not added: Digital Metal, Inc. (only an undated
    # DFM guide under /blog/, no dated blog/news
    # index), Digital Surgery (no website).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'digitalocean-news', 'name': 'DigitalOcean',
     'url': 'https://www.digitalocean.com/blog'},
    {'id': 'digits-news', 'name': 'Digits',
     'url': 'https://digits.com/blog/'},
    # One-hundred-fifteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Disco's Press & News index
    # (disconetwork.com/press) is its dated
    # first-party announcement index, leading with
    # the 1 Oct 2026 CommentSold DiscoBeat partner
    # release and the 28 Jul 2026 leadership-team
    # expansion. Discord's blog (discord.com/blog)
    # is its first-party index, leading with the
    # 2026 Checkpoint post and carrying dated
    # entries including 'Discord Patch Notes:
    # November 9, 2026' and 'Discord Update:
    # October 22, 2026'. Checked and not added:
    # DimensionalOS (homepage links only GitHub,
    # Discord and docs; no blog/news index), DIMO
    # (resources listing is SEO how-to guides, no
    # company news), Diode (blog root redirects to
    # the latest article; undated nav, no dated
    # index). Diraq is already in the registry.
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'disco-news',
     'name': 'Disco (commerce media network)',
     'url': 'https://disconetwork.com/press'},
    {'id': 'discord-news', 'name': 'Discord',
     'url': 'https://discord.com/blog'},
    # One-hundred-sixteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Distance Technologies' news index
    # (distance.tech/news) is its dated first-party
    # announcement index, leading with two
    # 14 Dec 2026 releases (AGC Automotive Europe
    # hybrid windshield HUD and the SENOP
    # computational optics collaboration) and
    # carrying dated entries back to its 2024
    # launch. District's blog (blog.district.net)
    # is its first-party news index, leading with
    # the 16 Nov 2026 Android Seller App livestream
    # update and carrying dated entries including
    # the 28 May 2026 Gary Vaynerchuk partnership
    # and the 6 May 2026 GA launch with $14.7M seed
    # announcement. Checked and not added:
    # Dishpatch (The Feed latest dated entry
    # 24 Mar 2025, stale), Dispatch (robotics) and
    # Distelli (no website), Distributional (blog
    # is a selected archive; product sunset in the
    # Jul 2026 pivot to Talaria Scientific).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'distance-technologies-news',
     'name': 'Distance Technologies',
     'url': 'https://distance.tech/news'},
    {'id': 'district-news', 'name': 'District',
     'url': 'https://blog.district.net/'},
    # One-hundred-seventeenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Distyl AI's blog (distyl.ai/blog) is
    # its dated first-party news index, leading with
    # the 1 Dec 2026 Self-Improvement Without
    # Gradients post and carrying dated entries
    # including the 17 Nov 2026 Context Views post;
    # its news category carries the Google Cloud
    # partnership announcement. Docker's blog
    # (docker.com/blog) is its dated first-party news
    # index, leading with the 9 Dec 2026 Ito.ai
    # joining Docker announcement and the 1 Dec 2026
    # Docker VMM GA announcement. Checked and not
    # added: Diverge Health (no own-domain news/blog
    # index), District Cover (blog is four category
    # landing pages dated Feb 2026, no article
    # index), Divibank (blog carries only an old
    # intern post), Divide and Divvy Homes (no
    # website), DIY.org (parent-guide SEO blog),
    # DLDB (no blog/news index), DNAnexus (press
    # index leads with Jul 2025 featured items; the
    # Dec 2026 releases are not listed on it), Do
    # (no website). Candidates from these sources
    # stay review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'distyl-ai-news', 'name': 'Distyl AI',
     'url': 'https://www.distyl.ai/blog'},
    {'id': 'docker-news', 'name': 'Docker, Inc.',
     'url': 'https://www.docker.com/blog/'},
    # One-hundred-eighteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): DoorDash's news index
    # (about.doordash.com/en-us/news) is its dated
    # first-party announcement index, leading with
    # the 15 Dec 2026 American Airlines AAdvantage
    # benefit announcement and carrying dated
    # entries including the 14 Dec 2026 Perry Ellis
    # partnership and the 7 Dec 2026 Wing drone
    # delivery expansion. Doppel's blog
    # (doppel.com/blog) is its dated first-party
    # news index, leading with the 11 Dec 2026
    # phishing-lure research post and carrying
    # dated Company entries including the 2 Dec
    # 2026 Agentic Investigations launch. Checked
    # and not added: Doctor On Demand and Doctronic
    # (health/medication SEO guide blogs),
    # DayOneDream (DOD) (no own-domain blog/news
    # index), DODO Exchange (blog stale, latest
    # Feb 2025), Doeat, DogVacay and Donde Search
    # (no website), Dollar Shave Club (grooming
    # guide blog), Dolly Card (card-payment guide
    # blog, no company announcements), Dolomite
    # (no own-domain blog/news index), Domino Data
    # Lab (blog and press index cards undated),
    # Domo (acquired by Progress Software; sale
    # completed and company renamed), DoNotPay
    # (no own-domain blog/news index), Doppler
    # (secrets management) (blog index cards
    # undated, SEO guides), Doorstead (rental
    # market guide blog), dope.security
    # (competitor comparison/outage SEO blog).
    # Candidates from these sources stay review-only
    # and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'doordash-news', 'name': 'DoorDash',
     'url': 'https://about.doordash.com/en-us/news'},
    {'id': 'doppel-news', 'name': 'Doppel',
     'url': 'https://www.doppel.com/blog'},
    # One-hundred-nineteenth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): DOSS's news index
    # (doss.com/company/news) is its dated
    # first-party announcement index, leading with
    # the 14 Oct 2026 next-generation platform
    # announcement and carrying dated entries
    # including the 24 Mar 2026 $55M raise. Dotfile's
    # blog (dotfile.com/resources) is its dated
    # first-party news index, carrying the 8 Dec
    # 2026 $12 million raise announcement and dated
    # partnership and product entries. Checked and
    # not added: Dorado Motorsports (no own-domain
    # blog/news index), Dorsia (no own-domain
    # blog/news index), DotProduct (blog index
    # cards undated, latest entries from the Dot3D
    # 6.0 era). Candidates from these sources stay
    # review-only and unattributed until article
    # evidence matches, per the existing frontier
    # tests.
    {'id': 'doss-news', 'name': 'DOSS',
     'url': 'https://www.doss.com/company/news'},
    {'id': 'dotfile-news', 'name': 'Dotfile',
     'url': 'https://www.dotfile.com/resources'},
    # One-hundred-twentieth #82 expansion, verified
    # live on 2026-12-15 (UTC) on the companies' own
    # domains (matching data/startup-research.json
    # websites): Doubleword's blog
    # (blog.doubleword.ai) is its dated first-party
    # news index, leading with the 2 Dec 2026
    # Sovereign Token Service contract announcement
    # and carrying dated entries through Nov 2026.
    # Dovetail's blog (dovetail.com/blog) is its
    # dated first-party news index, leading with
    # 10 Dec 2026 and 4 Dec 2026 entries and the
    # 6 Nov 2026 Dovetail One launch. Checked and
    # not added: Dots (Playdots), Dotty (Dottyland)
    # and DoubleClick (no website), Double
    # (formerly Keeper) (no own-domain blog/news
    # index found), Double Robotics (press stories
    # stale, latest 2023). Candidates from these
    # sources stay review-only and unattributed
    # until article evidence matches, per the
    # existing frontier tests.
    {'id': 'doubleword-news', 'name': 'Doubleword',
     'url': 'https://blog.doubleword.ai/'},
    {'id': 'dovetail-news', 'name': 'Dovetail',
     'url': 'https://dovetail.com/blog/'},
    # One-hundred-twenty-first #82 expansion,
    # verified live on 2026-12-15 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # DraftWise's blog (draftwise.com/blog) is its
    # dated first-party news index, leading with
    # 17 Nov 2026 and 12 Nov 2026 entries and the
    # 26 Oct 2026 Jones Day partnership
    # announcement. Drata's newsroom
    # (drata.com/about/news) is its dated
    # first-party press-release index, leading
    # with the 16 Sep 2026 agentic third-party
    # risk management announcement and carrying
    # dated releases through 2026. Checked and
    # not added: Draftboard and Draper (SEO guide
    # blogs), Drakula (no website). Candidates
    # from these sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'draftwise-news', 'name': 'DraftWise',
     'url': 'https://www.draftwise.com/blog'},
    {'id': 'drata-news', 'name': 'Drata',
     'url': 'https://drata.com/about/news'},
    # One-hundred-twenty-second #82 expansion,
    # verified live on 2026-12-15 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Dren Bio's news page (drenbio.com/news.html)
    # is its dated first-party press-release
    # index, leading with the 29 Oct 2026
    # $350 million financing announcement and
    # carrying dated releases through 2025.
    # Dropzone AI's press-releases page
    # (dropzone.ai/newsroom/press-releases) is
    # its dated first-party press-release index,
    # leading with 2 Nov 2026 and 29 Jul 2026
    # entries and carrying dated releases
    # through 2026. Checked and not added:
    # Dream Games, Dream Technologies, DreamPark,
    # Doctor Now and Drill Creative (no
    # own-domain blog/news index found),
    # Dreambound (SEO guide blog), DreamForge
    # (no own-domain news index), Driver AI
    # (undated blog), Dream Voyage Inc., Dremio,
    # DRiP (Drip Labs), Drishti and DroneDeploy
    # (no website). Candidates from these
    # sources stay review-only and unattributed
    # until article evidence matches, per the
    # existing frontier tests.
    {'id': 'dren-bio-news', 'name': 'Dren Bio',
     'url': 'https://www.drenbio.com/news.html'},
    {'id': 'dropzone-ai-news', 'name': 'Dropzone AI',
     'url': 'https://www.dropzone.ai/newsroom/press-releases'},
    # One-hundred-twenty-third #82 expansion,
    # verified live on 2026-12-15 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # DualEntry's blog (dualentry.com/blog) is
    # its dated first-party index, leading with
    # a Company & Product Airwallex announcement
    # and dated entries through Dec 2026.
    # Duffel's blog (duffel.com/blog) is its
    # dated first-party index, leading with
    # Nov 2026 (Katanox), Oct 2026 (Robinhood)
    # and Sep 2026 announcements. Checked and
    # not added: DSRV (no own-domain blog/news
    # index found), DuckDuckGo (official blog
    # on spreadprivacy.com, not its listed
    # duckduckgo.com domain), DueDeal
    # (operations guide blog). Candidates from
    # these sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'dualentry-news', 'name': 'DualEntry',
     'url': 'https://www.dualentry.com/blog'},
    {'id': 'duffel-news', 'name': 'Duffel',
     'url': 'https://duffel.com/blog'},
    # One-hundred-twenty-fourth #82 expansion,
    # verified live on 2026-12-15 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Duna's newsroom (duna.com/news) is its
    # first-party index, leading with two
    # 9 Dec 2026 entries (RegTech100 for 2027,
    # Future of Compliance podcast) ahead of
    # Oct 2026 announcements. Dune Analytics'
    # blog (dune.com/blog) is its dated
    # first-party index, leading with Nov 2026
    # market-data and SOC 2 entries and dated
    # NEWS entries through 2026. Checked and
    # not added: Antidote (formerly Duku AI)
    # (listed website duku.ai now resolves to
    # getantidote.com, no blog/news index on
    # the listed domain). Candidates from
    # these sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'duna-news', 'name': 'Duna',
     'url': 'https://duna.com/news'},
    {'id': 'dune-analytics-news',
     'name': 'Dune Analytics',
     'url': 'https://dune.com/blog'},
    # One-hundred-twenty-fifth #82 expansion,
    # verified live on 2026-12-15 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Duo Security's blog (duo.com/blog) is its
    # dated first-party index, leading with
    # 2 Dec 2026 and 1 Dec 2026 entries ahead
    # of Nov 2026 product and industry-news
    # posts. Duolingo's announcements hub
    # (blog.duolingo.com/hub/announcements/,
    # a subdomain of its listed duolingo.com
    # website) is its dated first-party index,
    # leading with the 9 Dec 2026 learning
    # trends and highlights entry ahead of
    # Oct, Aug and Jul 2026 announcements.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'duo-security-news',
     'name': 'Duo Security',
     'url': 'https://duo.com/blog'},
    {'id': 'duolingo-news', 'name': 'Duolingo',
     'url': 'https://blog.duolingo.com/hub/announcements/'},
    # One-hundred-twenty-sixth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Duvo AI's blog (duvo.ai/blog) is its
    # dated first-party index, leading with
    # 10 Dec 2026 and 9 Dec 2026 entries ahead
    # of Nov and Oct 2026 company posts
    # (Morrisons partnership, $32M Series A).
    # Dwolla's company-news index
    # (dwolla.com/updates/tag/company-news)
    # is its first-party index, leading with
    # Q3 2026 and Q1 & Q2 2026 release notes
    # ahead of the NMI acquisition entry.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'duvo-ai-news', 'name': 'Duvo AI',
     'url': 'https://www.duvo.ai/blog'},
    {'id': 'dwolla-news', 'name': 'Dwolla',
     'url': 'https://www.dwolla.com/updates/tag/company-news'},
    # One-hundred-twenty-seventh #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Dyno Therapeutics' news index
    # (dynotx.com/news) is its dated
    # first-party index, leading with two
    # 18 Nov 2026 GATC announcements ahead of
    # 27 Oct and 5 Oct 2026 congress entries.
    # E-Pal's official blog (blog.epal.gg) is
    # its dated first-party index, leading
    # with a 23 Sep 2026 entry ahead of
    # 18 Jun and 11 Jun 2026 company posts.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'dyno-therapeutics-news',
     'name': 'Dyno Therapeutics',
     'url': 'https://www.dynotx.com/news'},
    {'id': 'e-pal-news', 'name': 'E-Pal',
     'url': 'https://blog.epal.gg/'},
    # One-hundred-twenty-eighth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Earendil's posts index
    # (earendil.com/posts/) is its dated
    # first-party index, leading with a
    # 10 Dec 2026 entry ahead of 16 Oct and
    # 9 Oct 2026 entries. Echodyne's newsroom
    # (echodyne.com/newsroom) is its dated
    # first-party press-release index, leading
    # with 15 Dec 2026 ahead of 10 Nov and
    # 5 Nov 2026 releases. Checked and not
    # added: Earli (undated third-party
    # clippings), Earlybird/Earlywork/
    # EarnBetter/Easel AI/eBrands (no company
    # news index), Earn.com/Eaze (no website),
    # Earnest/EasyPost (undated listing),
    # EarnIn (dormant third-party coverage),
    # Earth AI/Earthflow AI (third-party only),
    # Easol (undated editorial magazine),
    # Easy Expense/eBest (shopping-guide blog).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'earendil-news', 'name': 'Earendil',
     'url': 'https://earendil.com/posts/'},
    {'id': 'echodyne-news', 'name': 'Echodyne',
     'url': 'https://www.echodyne.com/newsroom'},
    # One-hundred-twenty-ninth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Eco's blog (eco.com/blog) is its dated
    # first-party index, leading with a
    # 15 Dec 2026 entry. Editas Medicine's
    # newsroom (editasmedicine.com/newsroom/)
    # is its dated first-party index, with
    # press releases dated 9 Nov, 14 Oct and
    # 8 Oct 2026. Checked and not added:
    # Eclypsium (undated third-party mentions),
    # ecton (no company news index), Eden Brew
    # and Eden Workplace (undated/dormant
    # editorial blog), Edgar/EdgeSpring/Edmodo
    # (no website).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'eco-news', 'name': 'Eco',
     'url': 'https://eco.com/blog'},
    {'id': 'editas-medicine-news',
     'name': 'Editas Medicine',
     'url': 'https://www.editasmedicine.com/newsroom/'},
    # One-hundred-thirtieth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Edra's news index (edra.ai/news) is its
    # dated first-party announcements index,
    # leading with 16 Nov 2026 ahead of
    # 18 Mar 2026. Efficient Computer's
    # newsroom (efficient.computer/newsroom)
    # is its dated first-party index, leading
    # with 8 Dec 2026 ahead of 2 Nov and
    # 29 Sep 2026 entries. Checked and not
    # added: Edrolo (no company news index;
    # undated blog posts only), eesel AI
    # (comparison-guide blog), Effectiv
    # (no website).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'edra-news', 'name': 'Edra',
     'url': 'https://www.edra.ai/news'},
    {'id': 'efficient-computer-news',
     'name': 'Efficient Computer',
     'url': 'https://www.efficient.computer/newsroom'},
    # One-hundred-thirty-first #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # eHealth's press-releases index
    # (news.ehealthinsurance.com/news-releases)
    # is its dated first-party index, leading
    # with 9 Dec 2026 ahead of 19 Nov and
    # 4 Nov 2026 entries. Elastic's blog
    # (elastic.co/blog) is its dated
    # first-party index, with 15 Dec, 10 Dec
    # and 30 Nov 2026 posts among its latest
    # entries. Checked and not added: Eigen
    # Technologies (no website), EigenLayer
    # (blog rehomed off its recorded domain;
    # blog.eigencloud.xyz redirects to
    # eigenlabs.org/blog), Eightfold AI
    # (undated blog index), Eisen (undated
    # guide blog), Eka Robotics (single
    # undated blog post, no index), El Dorado
    # (undated guide blog).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'ehealth-news', 'name': 'eHealth',
     'url': 'https://news.ehealthinsurance.com/news-releases'},
    {'id': 'elastic-news', 'name': 'Elastic',
     'url': 'https://www.elastic.co/blog'},
    # One-hundred-thirty-second #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Elementor's blog (elementor.com/blog) is
    # its dated first-party index, leading with
    # 9 Dec 2026 product posts ahead of 7 Dec
    # and 6 Dec 2026 entries. ElevenLabs' blog
    # (elevenlabs.io/blog) is its dated
    # first-party index, with 15 Dec, 14 Dec
    # and 11 Dec 2026 announcement posts among
    # its latest entries. Checked and not
    # added: ElasticBox and Elastifile (no
    # website), Elba (no own-domain blog/news
    # index; comparison SEO pages only),
    # Electio (no website), ElectraLith
    # (news-and-media index stale, latest
    # Jan 2025), Electroflow (no blog/news
    # index), Elegen (news index stale, latest
    # 5 Dec 2025), DELV (formerly Element
    # Finance) (no website), Elementary (no
    # own-domain blog/news index), Elevaate
    # (no website), Elementum (SEO guide and
    # weekly enterprise-AI digest blog), Tilly
    # Therapy (no own-domain blog/news index),
    # Elevate Labs (no own-domain blog/news
    # index).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'elementor-news', 'name': 'Elementor',
     'url': 'https://elementor.com/blog/'},
    {'id': 'elevenlabs-news', 'name': 'ElevenLabs',
     'url': 'https://elevenlabs.io/blog'},
    # One-hundred-thirty-third #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # EliseAI's blog (eliseai.com/blog) is its
    # dated first-party index, leading with
    # 2 Dec 2026 company posts ahead of
    # 12 Oct and 9 Oct 2026 entries. Emburse's
    # blog (emburse.com/blog) is its dated
    # first-party index, with 10 Dec, 23 Nov
    # and 17 Nov 2026 posts among its latest
    # entries. Checked and not added: Elevio
    # (blog stale, latest Jun 2022), Eligible
    # (blog fetch blocked, unverifiable),
    # Elio Labs, Elroy Air and Elwood
    # Technologies (no /blog index), Elyos
    # (undated thin blog index), Embark
    # Veterinary (blog stale, latest
    # Feb 2025).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'eliseai-news', 'name': 'EliseAI',
     'url': 'https://www.eliseai.com/blog'},
    {'id': 'emburse-news', 'name': 'Emburse',
     'url': 'https://www.emburse.com/blog'},
    # One-hundred-thirty-fourth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Enclave's blog (enclave.ai/blog) is its
    # dated first-party index, leading with
    # 9 Dec, 8 Dec and 6 Dec 2026 company and
    # news posts. Endor Labs' blog
    # (endorlabs.com/blog) is its dated
    # first-party index, leading with 9 Nov,
    # 6 Nov and 5 Nov 2026 entries. Checked
    # and not added: EmCasa (blog index empty,
    # no entries), Empathy (undated blog
    # index), Employment Hero (undated HR
    # guide blog), Enable (undated resources
    # hub), Enam Inc (no blog index),
    # Endaoment (no blog index; /blog serves
    # the app shell), Endowus (no /blog index,
    # 404).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'enclave-news', 'name': 'Enclave',
     'url': 'https://enclave.ai/blog'},
    {'id': 'endor-labs-news', 'name': 'Endor Labs',
     'url': 'https://www.endorlabs.com/blog'},
    # One-hundred-thirty-fifth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Endra's news page (endra.ai/news, titled
    # "News | Endra AI") is its dated
    # first-party index of 7 articles, leading
    # with 24 Nov, 15 Sep and 15 Sep 2026
    # entries. EngFlow's blog
    # (blog.engflow.com) is its first-party
    # index, leading with Dec 2026 BazelCon
    # and meetup posts (latest image dated
    # 2026-12-15). Checked and not added:
    # EnergyBank (no own-domain blog/news
    # index found).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'endra-news', 'name': 'Endra',
     'url': 'https://www.endra.ai/news'},
    {'id': 'engflow-news', 'name': 'EngFlow',
     'url': 'https://blog.engflow.com/'},
    # One-hundred-thirty-sixth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Enrich's blog (joinenrich.com/blog) is
    # its dated first-party index, leading
    # with 20 Nov and 10 Nov 2026 entries.
    # Epirus's newsroom
    # (epirusinc.com/newsroom) is its dated
    # first-party press-release index,
    # leading with 15 Dec and 9 Dec 2026
    # releases. Checked and not added:
    # Enhance Labs (no own-domain blog/news
    # index found), Enlaza Therapeutics
    # (press releases listed on homepage
    # only, latest Sep 2025).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'enrich-news', 'name': 'Enrich',
     'url': 'https://www.joinenrich.com/blog'},
    {'id': 'epirus-news', 'name': 'Epirus',
     'url': 'https://www.epirusinc.com/newsroom'},
    # One-hundred-thirty-seventh #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # ePropulsion's All News index
    # (fr.epropulsion.com/news-media/all-news)
    # is its dated first-party press-release
    # and blog index, leading with 30 Nov
    # and 17 Nov 2026 entries. EQL's news
    # index (eql.com/news) is its dated
    # first-party index, leading with 9 Oct
    # and 8 Oct 2026 entries. Checked and
    # not added: Equals (blog now on
    # equalsmoney.com, not the recorded
    # equals.com website).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'epropulsion-news', 'name': 'ePropulsion',
     'url': 'https://fr.epropulsion.com/news-media/all-news'},
    {'id': 'eql-news', 'name': 'EQL',
     'url': 'https://www.eql.com/news'},
    # One-hundred-thirty-eighth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # EthonAI's company news index
    # (ethon.com/company-news) is its dated
    # first-party index, leading with 15 Oct
    # and 25 Aug 2026 entries. Euler Finance's
    # blog index (euler.finance/blog) is its
    # dated first-party index, leading with
    # 24 Nov and 11 Jun 2026 entries. Checked
    # and not added: Era/Erebor Bank/Espresso
    # Systems (no own-domain dated index
    # found), Erasca (/news/ 404), Estimote/
    # Etherscan (no blog index found), Ethic
    # (press stale 2022), Etleap (undated
    # blog index), Ethos Technologies (press
    # stale 2022), Eucalyptus (blog stale
    # 2024).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'ethonai-news', 'name': 'EthonAI',
     'url': 'https://www.ethon.com/company-news'},
    {'id': 'euler-finance-news', 'name': 'Euler Finance',
     'url': 'https://euler.finance/blog'},
    # One-hundred-thirty-ninth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Everlab's blog index
    # (everlab.com.au/blog) is its dated
    # first-party index, leading with 9 Dec
    # and 20 Nov 2026 entries. Everlaw's
    # blog index (everlaw.com/blog) is its
    # dated first-party index, leading with
    # 15 Dec and 5 Nov 2026 entries. Checked
    # and not added: Evatto/Eventus/Everlane
    # (no /blog index, 404), Eve (/blog
    # redirects to a report page), EvenUp
    # and Evernote (undated blog indexes).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'everlab-news', 'name': 'Everlab',
     'url': 'https://www.everlab.com.au/blog'},
    {'id': 'everlaw-news', 'name': 'Everlaw',
     'url': 'https://www.everlaw.com/blog'},
    # One-hundred-fortieth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Evervault's blog index
    # (evervault.com/blog) is its dated
    # first-party index, leading with 3 Dec
    # and 30 Nov 2026 entries. Exa's blog
    # index (exa.ai/blog) is its dated
    # first-party index, leading with Dec
    # and Nov 2026 entries. Checked and not
    # added: Everyrealm (journal stale since
    # Aug 2023), Evokoa (no own-domain index;
    # blog on polygres.com). Candidates from
    # these sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier
    # tests.
    {'id': 'evervault-news', 'name': 'Evervault',
     'url': 'https://evervault.com/blog'},
    {'id': 'exa-news', 'name': 'Exa',
     'url': 'https://exa.ai/blog'},
    # One-hundred-forty-first #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Expel's blog index (expel.com/blog/)
    # is its dated first-party index, leading
    # with 15 and 9 Dec 2026 entries.
    # ezCater's news index
    # (ezcater.com/company/news) is its
    # dated first-party index, leading with
    # 8 Dec and 12 Nov 2026 press releases.
    # Checked and not added: Exabeam (blog
    # index undated), ExactTarget, Expert360,
    # Extensity, Extra, Extraordinary Money
    # (no website), Excellent (posts stale
    # since 2023), Exergenics (no index),
    # Exowatt (news page thin), Expedock
    # (blog latest Jun 2026), Experiment
    # (press stale since 2014), explaino
    # (no own-domain index), Exponent Energy
    # (blog latest Apr 2026), Exposure (user
    # stories, no company index), Eyecandy
    # Robotics, Eyecue Insights (no index).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'expel-news', 'name': 'Expel',
     'url': 'https://expel.com/blog/'},
    {'id': 'ezcater-news', 'name': 'ezCater',
     'url': 'https://www.ezcater.com/company/news'},
    # One-hundred-forty-second #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Facet's press index (facet.com/press)
    # is its dated first-party index, leading
    # with 20 and 18 Nov 2026 entries.
    # Factor's insights index
    # (usefactor.com/insights) is its dated
    # first-party index, leading with 9 and
    # 7 Oct 2026 entries. Checked and not
    # added: Ezra AI Labs, Fab.com, Facefeed,
    # FaceU (no website), Ezra Climate (blog
    # on ezra.fi, not its research website
    # domain), Fable Food (insights latest
    # Jun 2026), Fabrion, Facet Amtech (no
    # index), Facere AI (single homepage
    # announcement, no dated index).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'facet-news',
     'name': 'Facet (financial planning)',
     'url': 'https://facet.com/press'},
    {'id': 'factor-news',
     'name': 'Factor (energy pricing)',
     'url': 'https://www.usefactor.com/insights'},
    # One-hundred-forty-third #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Factor House's blog index
    # (factorhouse.io/blog/) is its dated
    # first-party index, leading with 2 Dec
    # and 23 Nov 2026 entries. Fair Supply's
    # resources index (fairsupply.com/resources)
    # is its dated first-party index, leading
    # with 11 Dec and 3 Sep 2026 entries.
    # Checked and not added: Factory
    # Intelligence (no own-domain blog/news
    # index found), FairClaims (ceased
    # operations 27 Feb 2026, no dated index).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'factor-house-news',
     'name': 'Factor House',
     'url': 'https://www.factorhouse.io/blog/'},
    {'id': 'fair-supply-news',
     'name': 'Fair Supply',
     'url': 'https://www.fairsupply.com/resources'},
    # One-hundred-forty-fourth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Faire's newsroom index (faire.com/news)
    # is its dated first-party index, leading
    # with 4 Dec and 20 Nov 2026 entries.
    # FalconX's newsroom index
    # (falconx.io/newsroom) is its dated
    # first-party index, leading with 19 Aug
    # and 15 Jul 2026 entries. Checked and
    # not added: Fairground (blog index
    # exists but empty, "coming soon", no
    # dated entries), fal (blog.fal.ai index
    # cards undated). Candidates from these
    # sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier
    # tests.
    {'id': 'faire-news',
     'name': 'Faire',
     'url': 'https://www.faire.com/news'},
    {'id': 'falconx-news',
     'name': 'FalconX',
     'url': 'https://www.falconx.io/newsroom'},
    # One-hundred-forty-fifth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Falkin's blog index (falkin.com/blog)
    # is its dated first-party index, leading
    # with 5 Oct 2026 entries. Fanatics'
    # media room (fanaticsinc.com/media-room)
    # is its dated first-party index, leading
    # with 2 and 1 Dec 2026 entries. Checked
    # and not added: Fan Controlled Football
    # (no website in the research file).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'falkin-news',
     'name': 'Falkin',
     'url': 'https://falkin.com/blog'},
    {'id': 'fanatics-news',
     'name': 'Fanatics',
     'url': 'https://www.fanaticsinc.com/media-room'},
    # One-hundred-forty-sixth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Farther's resources index
    # (farther.com/resources) is its dated
    # first-party index, leading with 11 and
    # 9 Dec 2026 entries. Federato's blog
    # index (federato.ai/blog) is its dated
    # first-party index, leading with 23 and
    # 19 Nov 2026 entries. Checked and not
    # added: FanCraze (blog index cards dated
    # month/day only, no year), Fanhouse,
    # Farcaster, Fashionara and Fathom (AI
    # meeting notetaker) (no website in the
    # research file), Fantom Foundation (blog
    # migrated to Sonic Labs, no longer in
    # use), Faraday Loop and Faraway (no
    # first-party dated index found),
    # FarmRaise (blog index shows no dated
    # entries in fetched text), Fashivly and
    # Feathery (blog index cards undated),
    # Fathom (medical coding) (insights index
    # mixes third-party in-the-news coverage),
    # Favorited (support centre only), Fearn
    # (patent news about other companies, not
    # issuer news). Candidates from these
    # sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier
    # tests.
    {'id': 'farther-news',
     'name': 'Farther',
     'url': 'https://www.farther.com/resources'},
    {'id': 'federato-news',
     'name': 'Federato',
     'url': 'https://www.federato.ai/blog'},
    # One-hundred-forty-seventh #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Feedzai's press-releases index
    # (feedzai.com/press-releases/) is its
    # dated first-party index, leading with
    # 8 Oct and 24 Sep 2026 entries (its blog
    # index cards are undated). Felt's blog
    # index (felt.com/blog) is its dated
    # first-party index, leading with 13 Oct
    # 2026 entries. Checked and not added:
    # FeedBurner and Fei Labs (no website in
    # the research file), Feedplan, Feeld and
    # Felk (no first-party dated index found).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'feedzai-news',
     'name': 'Feedzai',
     'url': 'https://www.feedzai.com/press-releases/'},
    {'id': 'felt-news',
     'name': 'Felt',
     'url': 'https://felt.com/blog'},
    # One-hundred-forty-eighth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Fenris Creations' news index
    # (fenris.com/news) is its dated
    # first-party index, leading with 12 and
    # 10 Nov 2026 entries. Fiddler AI's blog
    # index (fiddler.ai/blog) is its dated
    # first-party index, leading with 18 and
    # 16 Nov 2026 entries. Checked and not
    # added: Ferry Health, Fetch (pet
    # insurance) and Fi (no first-party dated
    # index found), Fetcher (no website in
    # the research file). Candidates from
    # these sources stay review-only and
    # unattributed until article evidence
    # matches, per the existing frontier
    # tests.
    {'id': 'fenris-creations-news',
     'name': 'Fenris Creations',
     'url': 'https://fenris.com/news'},
    {'id': 'fiddler-ai-news',
     'name': 'Fiddler AI',
     'url': 'https://www.fiddler.ai/blog'},
    # One-hundred-forty-ninth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Figma's blog index
    # (figma.com/blog/everything/) is its dated
    # first-party index, leading with 9 and
    # 1 Dec 2026 entries. Finaloop's blog
    # index (finaloop.com/blog) is its dated
    # first-party index, leading with 29 Nov
    # 2026 entries. Checked and not added:
    # FidoCure and Filmhub (blog index cards
    # undated), Fidu, Fig.1 Beauty, Figure 1
    # and Filiz (no first-party dated index
    # found), Fieldbook, FiftyThree and Fig
    # (no website in the research file),
    # Fieldguide (blog on fieldguide.com,
    # recorded website fieldguide.io).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'figma-news',
     'name': 'Figma',
     'url': 'https://www.figma.com/blog/everything/'},
    {'id': 'finaloop-news',
     'name': 'Finaloop',
     'url': 'https://www.finaloop.com/blog'},
    # One-hundred-fiftieth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Finix's resources index
    # (finix.com/resources) is its dated
    # first-party index, leading with 8 Dec
    # 2026 entries. FIOR's resources index
    # (fior.group/resources/) is its dated
    # first-party index, leading with 8 Dec
    # and 27 Nov 2026 entries. Checked and not
    # added: Finnadvance, Finschia and Firebase
    # (no website in the research file),
    # FinVolution Group (press releases via
    # PR Newswire; no first-party dated index
    # found on its recorded IR domain).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'finix-news',
     'name': 'Finix',
     'url': 'https://finix.com/resources'},
    {'id': 'fior-news',
     'name': 'FIOR',
     'url': 'https://fior.group/resources/'},
    # One-hundred-fifty-first #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Fireworks AI's blog index
    # (fireworks.ai/blog) is its dated
    # first-party index, leading with 15 and
    # 14 Dec 2026 entries. First AML's
    # resources index
    # (www.firstaml.com/resources/) is its
    # dated first-party index, leading with
    # 15 and 11 Dec 2026 entries. Checked and
    # not added: Firebolt, Firefly Health and
    # Fireglass (no website in the research
    # file), Fireblocks (blog index cards
    # undated), Firmable (news index on
    # firmable.ai, recorded website
    # firmable.com).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fireworks-ai-news',
     'name': 'Fireworks AI',
     'url': 'https://fireworks.ai/blog'},
    {'id': 'first-aml-news',
     'name': 'First AML',
     'url': 'https://www.firstaml.com/resources/'},
    # One-hundred-fifty-second #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # First Resonance's blog index
    # (www.firstresonance.io/blog) is its dated
    # first-party index, with 9 Nov and 9 Sep
    # 2026 entries. Fitogether's resources
    # index (www.fitogether.com/resources) is
    # its dated first-party index, leading with
    # 5 Aug 2026 and 27 Oct 2025 entries.
    # Checked and not added: First Day
    # Entertainment and Fitbit (no website in
    # the research file), First Person Labs
    # (blog on 2.computer, recorded website
    # fpl.company), Firstbase (guide/SEO blog,
    # latest Jan 2026), Fishtail (no first-party
    # dated index found), Fitbod (blog index
    # cards undated, training/nutrition
    # magazine).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'first-resonance-news',
     'name': 'First Resonance',
     'url': 'https://www.firstresonance.io/blog'},
    {'id': 'fitogether-news',
     'name': 'Fitogether',
     'url': 'https://www.fitogether.com/resources'},
    # One-hundred-fifty-third #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Fiveable's What's New index
    # (fiveable.me/whats-new) is its dated
    # first-party index, leading with 14 and
    # 7 Dec 2026 entries. Fivecast's blog index
    # (www.fivecast.com/blog/) is its dated
    # first-party index, leading with 16 Dec
    # and 31 Oct 2026 entries. Checked and not
    # added: Five9 (deferred; its newsroom
    # mixes third-party coverage and was not
    # verified as a clean dated first-party
    # index in this pass).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fiveable-news',
     'name': 'Fiveable',
     'url': 'https://fiveable.me/whats-new'},
    {'id': 'fivecast-news',
     'name': 'Fivecast',
     'url': 'https://www.fivecast.com/blog/'},
    # One-hundred-fifty-fourth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Flashbots' Writings index
    # (writings.flashbots.net) is its dated
    # first-party index, leading with 9 Aug
    # and 12 Apr 2026 entries. flatfair's
    # blog index (blog.flatfair.co.uk) is its
    # dated first-party index, leading with
    # 11 and 5 Nov 2026 entries. Checked and
    # not added: Fiverr (blog index stale and
    # undated), Fivestars/Fixed/Flagship (no
    # website), Fivetran (blog index cards
    # undated), Fixably (blog stale), Fizz
    # (blog on fizz.social, recorded website
    # fizzsocial.app), FL0 (SEO/comparison
    # journal, latest Apr 2026), FlashHoops
    # (no first-party dated index found).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'flashbots-news',
     'name': 'Flashbots',
     'url': 'https://writings.flashbots.net/'},
    {'id': 'flatfair-news',
     'name': 'flatfair',
     'url': 'https://blog.flatfair.co.uk/'},
    # One-hundred-fifty-fifth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Flatiron Health's press-release index
    # (resources.flatiron.com/press) is its
    # dated first-party index, leading with
    # December and November 2026 entries.
    # Flatpay's Press & Media newsroom
    # (flatpay.com/press-media) is its dated
    # first-party index, leading with 1 Sep
    # and 25 Jun 2026 press releases. Checked
    # and not added: Flatfile (renamed
    # Obvious, blog stale).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'flatiron-health-news',
     'name': 'Flatiron Health',
     'url': 'https://resources.flatiron.com/press'},
    {'id': 'flatpay-news',
     'name': 'Flatpay',
     'url': 'https://www.flatpay.com/press-media'},
    # One-hundred-fifty-sixth #82 expansion,
    # verified live on 2026-12-16 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Fleet Space Technologies' newsroom
    # (fleetspace.com/newsroom) is its dated
    # first-party index, leading with 30 and
    # 13 Nov 2026 entries. Flexport's blog
    # (flexport.com/blog/) is its dated
    # first-party index, leading with 15 and
    # 14 Dec 2026 articles. Checked and not
    # added: flavrs (no blog index, acquired
    # by CookUnity), Flax Health (blog posts
    # undated), Fleek (blog index undated),
    # Fleex and Flexity (no own-domain dated
    # index found).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fleet-space-technologies-news',
     'name': 'Fleet Space Technologies',
     'url': 'https://www.fleetspace.com/newsroom'},
    {'id': 'flexport-news',
     'name': 'Flexport',
     'url': 'https://www.flexport.com/blog/'},
    # One-hundred-fifty-seventh #82 expansion,
    # verified live on 2026-12-17 (UTC) on the
    # companies' own domains (matching
    # data/startup-research.json websites):
    # Flipboard's Inside Flipboard index
    # (about.flipboard.com/blog/inside-flipboard)
    # is its dated first-party index, leading
    # with 24 Nov and 27 Oct 2026 entries.
    # Flock Safety's blog
    # (flocksafety.com/blog) is its dated
    # first-party index, leading with 16 and
    # 11 Dec 2026 articles. Checked and not
    # added: FlickPlay and Flipcash (no
    # own-domain dated index found), Flightfox
    # (blog stale since Feb 2024), Flip (no
    # blog index), Flock Homes (insights posts
    # dated only in metadata, no dated index).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'flipboard-news',
     'name': 'Flipboard',
     'url': 'https://about.flipboard.com/blog/inside-flipboard'},
    {'id': 'flock-safety-news',
     'name': 'Flock Safety',
     'url': 'https://www.flocksafety.com/blog'},
    # Slice 158 (#82): FlowX.AI's blog
    # (flowx.ai/blog) is its dated
    # first-party index, leading with 10 and
    # 7 Dec 2026 entries. Flowhaven's
    # resources index (flowhaven.com/
    # resources/) is its dated first-party
    # index, with blog entries dated
    # 19 Nov and 22 Oct 2026. Checked and
    # not added: Flockjay and FloodMapp
    # (blog index cards undated), Floobits
    # (no website), Flossy (no first-party
    # dated index), Flow (no own-domain
    # dated index), Flow Specialty (blog
    # stale, latest Nov 2025), Flow.bio
    # (no blog index), FlowGo (blog latest
    # Aug 2026), Flowcarbon (news index
    # mixes third-party coverage).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'flowx-ai-news',
     'name': 'FlowX.AI',
     'url': 'https://www.flowx.ai/blog'},
    {'id': 'flowhaven-news',
     'name': 'Flowhaven',
     'url': 'https://flowhaven.com/resources/'},
    # Slice 159 (#82): Fluency's blog
    # (usefluency.com/blog) is its dated
    # first-party index, leading with 2 and
    # 1 Dec 2026 entries. Flux (PCB
    # design)'s company-news index
    # (flux.ai/p/company-news) is its dated
    # first-party index, leading with 14
    # and 11 Dec 2026 entries. Checked and
    # not added: Flurry (blog index
    # undated and stale); Flowstate and
    # Fluid are not tracked startups in
    # data/startup-research.json.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fluency-news',
     'name': 'Fluency',
     'url': 'https://usefluency.com/blog'},
    {'id': 'flux-news',
     'name': 'Flux (PCB design)',
     'url': 'https://www.flux.ai/p/company-news'},
    # Slice 160 (#82): Fonoa's blog
    # (fonoa.com/resources/blog) is its
    # dated first-party index, leading
    # with 16 and 8 Dec 2026 entries.
    # Formal's blog (formal.ai/blog/) is
    # its dated first-party index, with
    # 27 and 9 Nov 2026 entries. Checked
    # and not added: Fly.io (blog index
    # undated; changelog is not a news
    # index), Flyhomes/Flyway Health/
    # Forage/Forethought (no dated
    # first-party index found), Flywheel
    # (news index stale, latest May
    # 2026), Folio/Forma (index cards
    # undated), Folks Finance (Medium
    # only); Flybits and Flybuys are not
    # tracked startups in
    # data/startup-research.json.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fonoa-news',
     'name': 'Fonoa',
     'url': 'https://www.fonoa.com/resources/blog'},
    {'id': 'formal-news',
     'name': 'Formal',
     'url': 'https://www.formal.ai/blog/'},
    # Slice 161 (#82): Formation Bio's
    # pressroom (formation.bio/blog/
    # category/pressroom) is its dated
    # first-party index, leading with
    # 28 Oct and 22 Jul 2026 entries.
    # Fourthwall's blog (fourthwall.com/
    # blog) is its dated first-party
    # index, leading with 16 and 15 Dec
    # 2026 entries. Checked and not
    # added: Formation (blog index cards
    # undated), Formative/Forty Seven
    # (no website), Formidable/Forta
    # Network/Forte Global/Forte Labs/
    # Fortify Education/Found/Foundry
    # Lab/Foursquare (no dated
    # first-party index found),
    # Foundation (platform offline).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'formation-bio-news',
     'name': 'Formation Bio',
     'url': 'https://www.formation.bio/blog/category/pressroom'},
    {'id': 'fourthwall-news',
     'name': 'Fourthwall',
     'url': 'https://fourthwall.com/blog'},
    # Slice 162 (#82): Fragment's blog
    # (fragment.ai/blog) is its dated
    # first-party index, leading with
    # 18 Nov and 30 Jun 2026 entries.
    # Framer's Updates page
    # (framer.com/updates) is its dated
    # first-party index, leading with
    # 14 and 8 Dec 2026 entries.
    # Checked and not added: Foxy
    # (homepage fetch failed), Fractal
    # (no website), Fractal Software/
    # Fragmetric/Frame Security (no
    # dated first-party index verified).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fragment-news',
     'name': 'Fragment (fragment.ai)',
     'url': 'https://fragment.ai/blog'},
    {'id': 'framer-news',
     'name': 'Framer',
     'url': 'https://www.framer.com/updates'},
    # Slice 163 (#82): FrankieOne's blog
    # (frankieone.com/frankieone-blog) is
    # its dated first-party index, leading
    # with 15 Dec and 27 Nov 2026 entries.
    # Freespira's press page
    # (freespira.com/press/) is its dated
    # first-party index, leading with
    # 10 Feb and 04 Dec entries.
    # Checked and not added: Francium/
    # Frank/Freatic (no website), FREE NOW
    # (press index undated in text),
    # Freeflow/Freely Payments/Freenome
    # (no dated first-party index
    # verified).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'frankieone-news',
     'name': 'FrankieOne',
     'url': 'https://frankieone.com/frankieone-blog'},
    {'id': 'freespira-news',
     'name': 'Freespira',
     'url': 'https://freespira.com/press/'},
    # Slice 164 (#82): FreeWill's product
    # updates index
    # (lp.freewill.com/product-updates) is
    # its dated first-party index, leading
    # with 10 Nov and 28 Oct 2026 entries.
    # FullContact's blog
    # (fullcontact.com/blog/) is its dated
    # first-party index, leading with
    # 10 Dec and 1 Dec 2026 entries.
    # Checked and not added: Freight Tiger
    # (blog stale Aug 2022), FreightWaves
    # (trade press, third-party coverage),
    # FreshCut/frnt/Frubana (no website),
    # FreshMenu/Front/Frontera Health/
    # Friends With Benefits/Fudo/Fullcast
    # (no dated first-party index
    # verified).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'freewill-news',
     'name': 'FreeWill',
     'url': 'https://lp.freewill.com/product-updates'},
    {'id': 'fullcontact-news',
     'name': 'FullContact',
     'url': 'https://www.fullcontact.com/blog/'},
    # Slice 165 (#82): Fullview's blog
    # (fullview.io/blog) is its dated
    # first-party index, leading with
    # 12 Sep 2026 and 28 Jan 2026 entries.
    # Fundin's blog (blog.fundin.ai) is its
    # dated first-party index, leading with
    # 10 Dec and 27 Nov 2026 entries.
    # Checked and not added: Function
    # Health (PRNewswire only), Function
    # Oncology/Fundboard (no website),
    # Fundamental Research Labs (dated
    # index on fundamentalresearch.ai,
    # not its Atlas website domain),
    # FundersClub (blog undated/stale).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'fullview-news',
     'name': 'Fullview',
     'url': 'https://www.fullview.io/blog'},
    {'id': 'fundin-news',
     'name': 'Fundin',
     'url': 'https://blog.fundin.ai/'},
    # Slice 166 (#82): Funding Circle's
    # UK news index
    # (fundingcircle.com/uk/resources/news/)
    # is its dated first-party index,
    # leading with 3 Dec and 2 Dec 2026
    # entries. FurtherAI's blog
    # (furtherai.com/blog) is its
    # first-party index, with dated
    # articles including the 2 Dec 2026
    # Policy Servicing launch.
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'funding-circle-news',
     'name': 'Funding Circle',
     'url': 'https://www.fundingcircle.com/uk/resources/news/'},
    {'id': 'furtherai-news',
     'name': 'FurtherAI',
     'url': 'https://www.furtherai.com/blog'},
    # Slice 167 (#82): GAIB's news index
    # (blog.gaib.ai/tag/news/) is its
    # first-party index, leading with
    # dated articles published 26 Oct and
    # 27 Jul 2026. Gainsight's blog
    # (gainsight.com/blog/) is its dated
    # first-party index, leading with
    # 15 Dec and 8 Dec 2026 entries.
    # Checked and not added: Fusion Books
    # (site now serves Canva), Future
    # Primitive/Future Nostalgia Studios/
    # Fyto/Felix Pago (no dated
    # first-party index verified), Gabber
    # (blog index cards undated),
    # Fusion-io/Future Kitchen/
    # Futurestream.tv/Futureverse/g8keep/
    # Gainspeed/Galileo Technology/
    # Gallant/Garrison/Gatsby, Inc.
    # (no website).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gaib-news',
     'name': 'GAIB',
     'url': 'https://blog.gaib.ai/tag/news/'},
    {'id': 'gainsight-news',
     'name': 'Gainsight',
     'url': 'https://www.gainsight.com/blog/'},
    # Slice 168 (#82): Galileo Health's
    # blog (galileo.io/resources/blog) is
    # its dated first-party index, leading
    # with 28 Oct and 27 Oct 2026 entries.
    # Gallatin AI's newsroom
    # (gallatin.ai/news) is its dated
    # first-party index, leading with
    # 16 Dec and 22 Oct 2026 entries.
    # Checked and not added: Galadyne
    # (Substack only, no dated first-party
    # index on galadyne.io), Galileo
    # Technology/Gallant (no website),
    # Galvant (no dated first-party index
    # verified), Galxe (winding down,
    # site read-only from 15 Dec 2026).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'galileo-health-news',
     'name': 'Galileo Health',
     'url': 'https://galileo.io/resources/blog'},
    {'id': 'gallatin-ai-news',
     'name': 'Gallatin AI',
     'url': 'https://www.gallatin.ai/news'},
    # Slice 169 (#82): Gamebeast's news
    # room (gamebeast.gg/news) is its
    # dated first-party index, leading
    # with 3 Jun 2025 and 13 Feb 2025
    # entries. Garner Health's blog
    # (garnerhealth.com/blog) is its
    # dated first-party index, leading
    # with 3 Dec and 13 Nov 2026 entries.
    # Checked and not added: Galxyz,
    # Gama Space and GamerXSociety (no
    # dated first-party index verified),
    # Gamma (changelog fetched undated),
    # Gardens Interactive (blog index
    # fetched undated).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gamebeast-news',
     'name': 'Gamebeast',
     'url': 'https://gamebeast.gg/news'},
    {'id': 'garner-health-news',
     'name': 'Garner Health',
     'url': 'https://garnerhealth.com/blog'},
    # Slice 170 (#82): Gate Bioscience's
    # news page (gatebio.com/news) is its
    # dated first-party press-release
    # index, leading with 5 Oct 2026 and
    # 13 Nov 2025 entries. Gather Town's
    # blog (gather.town/blog) is its dated
    # first-party index, leading with
    # 9 Dec and 3 Dec 2026 entries.
    # Checked and not added this slice:
    # Garrison (no website on record).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gate-bioscience-news',
     'name': 'Gate Bioscience',
     'url': 'https://www.gatebio.com/news'},
    {'id': 'gather-town-news',
     'name': 'Gather Town',
     'url': 'https://www.gather.town/blog'},
    # Slice 171 (#82): GatherHQ's blog
    # (gatherhq.com/blog) is its dated
    # first-party index, leading with
    # 16 Dec and 14 Dec 2026 entries.
    # Gaya's blog (blog.gaya.ai/blog/) is
    # its dated first-party index, leading
    # with 24 Sep and 13 Apr 2026 entries.
    # Checked and not added this slice:
    # Gatsby Labs (no dated blog index
    # found), Gatsby, Inc. (no website),
    # Gauntlet (no dated first-party index
    # verified on gauntlet.xyz).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gatherhq-news',
     'name': 'GatherHQ',
     'url': 'https://www.gatherhq.com/blog'},
    {'id': 'gaya-news',
     'name': 'Gaya',
     'url': 'https://blog.gaya.ai/blog/'},
    # Slice 172 (#82): Geckoboard's blog
    # (geckoboard.com/blog/) is its dated
    # first-party index, leading with
    # 15 Dec and 8 Dec 2026 entries
    # (verified live in browser).
    # Gelato's GelatoConnect blog
    # (gelato.com/connect/blog) is its
    # dated first-party index, leading
    # with 20 Nov and 27 Oct 2026 entries.
    # Checked and not added this slice:
    # GC Therapeutics (no dedicated news
    # index; homepage section mixes
    # third-party coverage), Gel
    # (shutting down, team joining Vercel).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'geckoboard-news',
     'name': 'Geckoboard',
     'url': 'https://www.geckoboard.com/blog/'},
    {'id': 'gelato-news',
     'name': 'Gelato',
     'url': 'https://www.gelato.com/connect/blog'},
    # Slice 173 (#82): General Compute's blog
    # (generalcompute.com/blog) is its dated
    # first-party index, leading with
    # 27 Oct and 20 Oct 2026 entries
    # (verified live). General Translation's
    # blog (generaltranslation.com/en-US/blog)
    # is its dated first-party index, leading
    # with 2 Dec and 23 Nov 2026 entries.
    # Checked and not added this slice:
    # Gem (blog index carries no dates),
    # Gem Security (no website on record).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'general-compute-news',
     'name': 'General Compute Inc',
     'url': 'https://www.generalcompute.com/blog'},
    {'id': 'general-translation-news',
     'name': 'General Translation',
     'url': 'https://generaltranslation.com/en-US/blog'},
    # Slice 174 (#82): Generalist AI's blog
    # (generalistai.com/blog) is its dated
    # first-party index, leading with
    # 8 Dec and 19 Aug 2026 entries
    # (verified live). Genesis Global's
    # newsroom (genesis.global/about/newsroom/)
    # is its dated first-party index, leading
    # with 14 Oct and 12 Jun 2026 entries.
    # Checked and not added this slice:
    # Genesis AI (blog/news indexes are
    # JS-rendered with no verifiable dates
    # in fetched text).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'generalist-ai-news',
     'name': 'Generalist AI',
     'url': 'https://generalistai.com/blog'},
    {'id': 'genesis-global-news',
     'name': 'Genesis Global',
     'url': 'https://genesis.global/about/newsroom/'},
    # Slice 175 (#82): Genesis Molecular AI's
    # news index (www.genesis.ml/news) is its
    # dated first-party index, leading with
    # 2 Dec and 20 Nov 2026 entries
    # (verified live). Genie AI's blog
    # (www.genieai.co/blog) is its dated
    # first-party index, leading with
    # 7 Dec and 29 Nov 2026 entries.
    # Checked and not added this slice:
    # Genie and Genie Mobility (no website
    # on record), Geniebook (blog index
    # undated in fetched text).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'genesis-molecular-ai-news',
     'name': 'Genesis Molecular AI',
     'url': 'https://www.genesis.ml/news'},
    {'id': 'genie-ai-news',
     'name': 'Genie AI',
     'url': 'https://www.genieai.co/blog'},
    # Slice 176 (#82): Gifted's blog
    # (gifted.co/blog) is its dated
    # first-party index, leading with
    # 26 Oct and 19 Oct 2026 entries.
    # Gimlet Labs' blog (gimletlabs.ai/blog)
    # is its dated first-party index,
    # leading with 1 Dec and 19 Nov 2026
    # entries.
    # Checked and not added this slice:
    # Genies, Genome Medical and Gensyn
    # (indexes undated live), Genius,
    # Genki Robotics, Genre.ai, GetHarley,
    # GetMega and Ghost (no dated
    # first-party index found), Gheorg (no dates
    # shown on live index), Gigster (blog
    # index undated in fetched text),
    # Gilmour Space (source-use hold,
    # #213), and Genomics Medicine
    # Ireland, Genoox, Geologie,
    # Getable, GetGloby, GetGlue, GetGoing
    # and Gfycat (no website on record).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gifted-news',
     'name': 'Gifted',
     'url': 'https://gifted.co/blog'},
    {'id': 'gimlet-labs-news',
     'name': 'Gimlet Labs',
     'url': 'https://gimletlabs.ai/blog'},
    # Slice 177 (#82): GitButler's blog
    # (blog.gitbutler.com) is its dated
    # first-party index, leading with
    # 28 Oct and 1 Oct 2026 entries.
    # GitGuardian's blog
    # (blog.gitguardian.com) is its dated
    # first-party index, leading with
    # 16 Dec and 15 Dec 2026 entries.
    # Checked and not added this slice:
    # Giphy (no dated first-party index
    # found; /blog and /press resolve to
    # GIF explore pages) and Girlboss
    # (blog index undated in fetched
    # text).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gitbutler-news',
     'name': 'GitButler',
     'url': 'https://blog.gitbutler.com/'},
    {'id': 'gitguardian-news',
     'name': 'GitGuardian',
     'url': 'https://blog.gitguardian.com/'},
    # Slice 178 (#82): Gensyn's research
    # index (www.gensyn.ai/research) is its
    # dated first-party index, leading with
    # 17 Dec and 25 Nov 2026 entries
    # (verified live). Slice 176 held
    # Gensyn as undated on the index then
    # checked; the /research index carries
    # dates in fetched text.
    # Checked and not added this slice:
    # Glean (press index shows no dates in
    # fetched text; blog index shows a
    # single dated entry), Giza and
    # GlamCorner (no dated first-party
    # index found), GitHub and GitLab
    # (platforms, not portfolio startups'
    # own newsrooms), and Glafos (no
    # website on record).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'gensyn-news',
     'name': 'Gensyn',
     'url': 'https://www.gensyn.ai/research'},
    # Slice 179 (#82): Glim's blog
    # (www.getglim.com/blog) is its dated
    # first-party index, leading with
    # 16 Dec and 15 Apr 2026 entries
    # (verified live).
    # Checked and not added this slice:
    # Glass (G-Commerce) and Glass Imaging
    # (no dated first-party index found),
    # Glide and Glimpse (blog indexes
    # undated in fetched text), Glider and
    # Glidian (no blog index; /blog 404),
    # GLO Pharma (Ourself blog index
    # undated in fetched text), GlobalBees
    # (blog index not verifiable, 403),
    # and Glow Security and Glossbird
    # (no blog index; /blog 404).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'glim-news',
     'name': 'Glim',
     'url': 'https://www.getglim.com/blog'},
    # Slice 180 (#82): Glorify's blog
    # (glorify-app.com/blog) is its dated
    # first-party index, leading with
    # 27 Nov and 28 Oct 2026 entries
    # (verified live).
    # Checked and not added this slice:
    # Global Citizens and GlobalFair
    # (no blog index; /blog 404),
    # Glossier (blog index undated in
    # fetched text), Glow (women's
    # health; /blog serves its app
    # homepage, no dated index), and
    # GOAT Group (/news 404).
    # Candidates from these sources stay
    # review-only and unattributed until
    # article evidence matches, per the
    # existing frontier tests.
    {'id': 'glorify-news',
     'name': 'Glorify',
     'url': 'https://glorify-app.com/blog'},
    # Slice 181 (#82), verified live on 2026-12-28 (UTC) on the
    # companies' own domains (matching data/startup-research.json
    # websites): Good Eggs' press index on its blog subdomain is
    # titled "Good Eggs Press: News Coverage and Media Mentions"
    # and leads with dated entries (18 Dec and 11 Dec 2026);
    # Granola's blog is titled "Blog - News and product insights
    # from Granola HQ", leads with a 1 Dec 2026 entry and carries
    # its own funding announcements, including "Granola raises
    # $125M to put your company's context to work" (25 Mar 2026).
    # Checked and not added this slice: GoCardless and Gobble
    # (press/updates listings undated in fetched text), Goldbelly
    # (press page lists coverage without dates; its blog is food
    # content), Goldfinch (no first-party blog or news index
    # found), Goodfire (blog index renders no entries in fetched
    # text), Gorgias (only an undated product changelog on its
    # updates subdomain), goTenna (news now published by its
    # acquirer Forterra; no first-party index on gotenna.com),
    # Goterra (in liquidation since Jul 2026; its news archive
    # sits on an alternate domain and is stale since 2021), Grab
    # (press split across country press centres, no single
    # global listing) and Graphite (blog serves on graphite.com
    # while its recorded website is graphite.dev). Candidates
    # from these sources stay review-only and unattributed until
    # article evidence matches, per the existing frontier tests.
    {'id': 'good-eggs-news',
     'name': 'Good Eggs',
     'url': 'https://blog.goodeggs.com/press'},
    {'id': 'granola-news',
     'name': 'Granola',
     'url': 'https://www.granola.ai/blog'},
    # Slice 182 (#82), verified live on 2026-12-28 (UTC) on the
    # companies' own domains (matching data/startup-research.json
    # websites): Graphlit's blog is titled "Graphlit Blog", leads
    # with dated entries (28 May 2026, 20 May 2026) and carries its
    # own product announcements; Gravis Robotics' news index is
    # titled "News / Latest News", leads with its own funding
    # announcement "Gravis Robotics Raises $200M for Construction
    # Autonomy" (17 Aug 2026) and a dated $23M raise (28 Nov 2025).
    # Checked and not added this slice: Granular (granular.ag/news
    # yielded no extractable text — unverified, not asserted
    # absent), Graphite (already held in slice 181: blog serves on
    # graphite.com while its recorded website is graphite.dev).
    # Candidates from these sources stay review-only and
    # unattributed until article evidence matches, per the existing
    # frontier tests.
    {'id': 'graphlit-news',
     'name': 'Graphlit',
     'url': 'https://www.graphlit.com/blog'},
    {'id': 'gravis-robotics-news',
     'name': 'Gravis Robotics',
     'url': 'https://gravisrobotics.com/news'},
    # Slice 183 (#82), verified live on 2026-12-28 (UTC) on the
    # companies' own domains (matching data/startup-research.json
    # websites): Greatly Health's blog is titled "Blog — Greatly
    # Health" and leads with dated entries (18 Sep 2025, 15 Sep
    # 2025, 1 Aug 2025); Green Labs' English newsroom at
    # greenlabs.co.kr/en/news is titled "뉴스룸 | GREEN LABS"
    # (Newsroom) and carries dated entries (latest extractable
    # 12 Mar 2024) — /news on the same host 404s, so the /en/news
    # index is the canonical listing. Checked and not added this
    # slice: Gremlin (blog index fetched but its entries render
    # as undated template placeholders in fetched text — not
    # verified, not asserted absent). Candidates from these
    # sources stay review-only and unattributed until article
    # evidence matches, per the existing frontier tests.
    {'id': 'greatly-health-news',
     'name': 'Greatly Health',
     'url': 'https://www.greatlyhealth.com/blog'},
    {'id': 'green-labs-news',
     'name': 'Green Labs',
     'url': 'https://greenlabs.co.kr/en/news'},
    # Slice 183 (#82) continued, verified live on 2026-12-28
    # (UTC): Greenlight's press index is titled "In the News |
    # Greenlight", headed "Newsroom", and leads with dated
    # entries (9 Dec 2026, 8 Dec 2026, 25 Nov 2026).
    {'id': 'greenlight-news',
     'name': 'Greenlight',
     'url': 'https://greenlight.com/press'},
    # Slice 184 (#82), verified live on 2026-12-29 (UTC) on the
    # companies' own domains (matching data/startup-research.json
    # websites): Grepr's blog is titled "Blog & Resources | Grepr"
    # and leads with dated entries (18 Dec 2026), with an
    # Announcements category carrying its own launches (3 Nov
    # 2026); Gridraven's resources index is titled "Resources -
    # Gridraven" and carries Press-tagged entries including its
    # own "Gridraven Expands to the United States and Secures
    # €4 Million Funding" announcement; Gushwork's announcements
    # index is titled "Announcements" and leads with dated
    # entries including its own $9M seed announcement (26 Feb
    # 2026); Hadrian's press index is titled "Press" and leads
    # with its own "Hadrian Raises $260M to Build AI-Powered
    # Factories for America" release (17 Jul 2025) above dated
    # third-party coverage. Checked and not added this slice:
    # Gremlin (blog index still renders as undated template
    # placeholders in fetched text, as in slice 183 — not
    # verified, not asserted absent), Groma (its blog is hosted
    # on groma.substack.com, not on its recorded groma.com
    # domain), Guideline (no newsroom found on its domain; the
    # company joined Gusto in Nov 2025 and its announcements now
    # run through Gusto). Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'grepr-news',
     'name': 'Grepr',
     'url': 'https://www.grepr.ai/blog'},
    {'id': 'gridraven-news',
     'name': 'Gridraven',
     'url': 'https://www.gridraven.com/resources/news'},
    {'id': 'gushwork-news',
     'name': 'Gushwork',
     'url': 'https://www.gushwork.ai/announcement'},
    {'id': 'hadrian-news',
     'name': 'Hadrian',
     'url': 'https://www.hadrian.co/press'},
    # Slice 185 (#82) — the one-hundred-eighty-fifth #82
    # expansion, verified live on 2026-12-29 UTC on the
    # companies' own domains (matching data/startup-research.json
    # websites): Anthropic's news listing carries its own
    # funding announcements including its Series G post; Chime's
    # newsroom page is titled 'Chime Newsroom: Company News,
    # Announcements & Product Launches' and lists its company
    # announcements. GitLab was checked and deliberately not
    # added: no single press-release listing on its own domain
    # was verified (releases surface via Business Wire/IR
    # syndication). Candidates from these sources stay
    # review-only and unattributed until article evidence
    # matches, per the existing frontier tests.
    {'id': 'anthropic-news',
     'name': 'Anthropic',
     'url': 'https://www.anthropic.com/news'},
    {'id': 'chime-news',
     'name': 'Chime',
     'url': 'https://www.chime.com/newsroom/company-news/'},
]
TRADE_PRESS = [
    {'id': 'startup-daily-funding', 'name': 'Startup Daily',
     'url': 'https://www.startupdaily.net/topic/funding/'},
    {'id': 'smartcompany-startupsmart', 'name': 'SmartCompany',
     'url': 'https://www.smartcompany.com.au/startupsmart/'},
    {'id': 'innovationaus-news', 'name': 'InnovationAus',
     'url': 'https://www.innovationaus.com/'},
    {'id': 'overnight-success-capital-raise', 'name': 'Overnight Success',
     'url': 'https://www.overnightsuccess.vc/t/capital-raise'},
]


class RegistryShapeTests(unittest.TestCase):
    def test_registry_is_the_file_the_collector_reads(self):
        self.assertEqual(crawl.STARTUP_NEWS_SOURCES,
                         ROOT / 'data/startup-news-sources.json')

    def test_entries_follow_the_existing_declaration_shape(self):
        self.assertEqual(set(REGISTRY), {'updated', 'sources'})
        ids = [entry['id'] for entry in REGISTRY['sources']]
        self.assertEqual(len(ids), len(set(ids)))
        for entry in REGISTRY['sources']:
            with self.subTest(id=entry['id']):
                self.assertEqual(set(entry), {'id', 'name', 'url'})
                self.assertTrue(entry['name'])
                parts = urlsplit(entry['url'])
                self.assertEqual(parts.scheme, 'https')
                self.assertTrue(parts.hostname)

    def test_original_newsrooms_are_unchanged(self):
        by_id = {entry['id']: entry for entry in REGISTRY['sources']}
        for entry in NEWSROOMS:
            self.assertEqual(by_id[entry['id']], entry)

    def test_trade_press_sources_are_in_the_frontier(self):
        by_id = {entry['id']: entry for entry in REGISTRY['sources']}
        for entry in TRADE_PRESS:
            with self.subTest(id=entry['id']):
                self.assertEqual(by_id[entry['id']], entry)
        self.assertEqual(len(REGISTRY['sources']),
                         len(NEWSROOMS) + len(ADDED_NEWSROOMS)
                         + len(TRADE_PRESS))

    def test_added_company_newsrooms_are_in_the_frontier(self):
        by_id = {entry['id']: entry for entry in REGISTRY['sources']}
        for entry in ADDED_NEWSROOMS:
            with self.subTest(id=entry['id']):
                self.assertEqual(by_id[entry['id']], entry)


# Companies on source-use holds in #213 (bounded review, 2026-11-18):
# Morse Micro's terms explicitly prohibit automated acquisition,
# Gilmour Space requires prior written permission for copying, and
# Quantum Brilliance's rights review is inconclusive. None may be an
# active crawl source — neither a news-frontier entry nor an approved
# company-profile seed — until applicable permission evidence exists.
SOURCE_USE_HOLDS = [
    ('Morse Micro', 'morsemicro.com'),
    ('Gilmour Space', 'gspace.com'),
    ('Quantum Brilliance', 'quantumbrilliance.com'),
    # #926 applies to the website address, not only the profile queue.
    ('Askable', 'askable.com'),
    ('Blinq', 'blinq.me'),
    ('Brighte', 'brighte.com.au'),
    ('Beam', 'ridebeam.com'),
    ('Daybreak Health', 'daybreakhealth.com'),
    # #816 documented the hold before #1139 reintroduced this host in news.
    ('FlowGo', 'flowgoai.com'),
    # Public website Terms of Use §3(ix) forbids automated extraction.
    ('Coram AI', 'coram.ai'),
]


def _matches_held_host(candidate, held):
    host = (candidate or '').rstrip('.').lower()
    return host == held or host.endswith('.' + held)


class SourceUseHoldTests(unittest.TestCase):
    def test_held_companies_have_no_news_frontier_source(self):
        for name, host in SOURCE_USE_HOLDS:
            with self.subTest(company=name):
                for entry in REGISTRY['sources']:
                    self.assertFalse(_matches_held_host(urlsplit(entry['url']).hostname, host),
                                     entry['url'])

    def test_held_companies_are_not_approved_profile_seeds(self):
        import csv
        with open(ROOT / 'data/company-profile-seeds.csv', newline='') as handle:
            rows = list(csv.DictReader(handle))
        active = [r for r in rows if (r['approved'] or '').strip().lower() in ('yes', 'true', '1')]
        for name, host in SOURCE_USE_HOLDS:
            with self.subTest(company=name):
                self.assertEqual([r['approved'] for r in rows if r['partner'] == name], ['no'])
                # Catch a quiet re-entry through an alias, alternate
                # subdomain or asset host, not just the canonical name.
                for row in active:
                    hosts = [urlsplit(row['official_website']).hostname]
                    hosts.extend(h.strip() for h in (row.get('asset_hosts') or '').split('|'))
                    self.assertFalse(any(_matches_held_host(candidate, host) for candidate in hosts),
                                     row['partner'])

    def test_domain_hold_matches_alias_hosts_without_matching_unrelated_sites(self):
        for candidate in ('WWW.CORAM.AI.', 'cdn.coram.ai', 'coram.ai'):
            self.assertTrue(_matches_held_host(candidate, 'coram.ai'))
        for candidate in ('notcoram.ai', 'coram.ai.example', 'chroniclehq.com'):
            self.assertFalse(_matches_held_host(candidate, 'coram.ai'))


class FrontierTransport:
    """Serve every registry listing the same shaped page.

    Each listing carries one same-host funding article link, one
    off-host funding link and one same-host non-funding link, so the
    recorded calls prove which links the collector follows.
    """

    def __init__(self):
        self.calls = []

    def request(self, url, allowed_host=None, **kwargs):
        self.calls.append((url, allowed_host))
        parts = urlsplit(url)
        self.assert_host = parts.hostname
        if url.endswith('/article/acme-raises'):
            body = (b'<title>Acme raises AUD $2 million seed round</title>'
                    b'<p>Acme raised AUD $2 million in a seed round.</p>')
        else:
            article = f'{parts.scheme}://{parts.netloc}/article/acme-raises'
            body = (f'<a href="{article}">Acme raises $2 million seed round</a>'
                    f'<a href="https://elsewhere.example/funding">Other raises funding</a>'
                    f'<a href="{parts.scheme}://{parts.netloc}/about">About us</a>'
                    ).encode()
        return 200, {'Content-Type': 'text/html'}, body, url


class TradePressTraversalTests(unittest.TestCase):
    def run_frontier(self):
        transport = FrontierTransport()
        args = types.SimpleNamespace(only=[], limit=0, follow=1)
        out = crawl.crawl_startup_news(REGISTRY, args, transport)
        return out, transport

    def test_every_source_is_traversed_on_its_own_host(self):
        _, transport = self.run_frontier()
        listings = [url for url, _ in transport.calls
                    if not url.endswith('/article/acme-raises')]
        self.assertEqual(listings,
                         [entry['url'] for entry in REGISTRY['sources']])
        for url, allowed_host in transport.calls:
            self.assertEqual(allowed_host, urlsplit(url).hostname)

    def test_daybreak_source_use_hold_keeps_adjacent_issuer(self):
        transport = FrontierTransport()
        args = types.SimpleNamespace(only=['daybreak-health-news', 'atticus-news'], limit=0, follow=1)
        out = crawl.crawl_startup_news(REGISTRY, args, transport)
        self.assertEqual(transport.calls, [
            ('https://www.atticus.tech/blog', 'www.atticus.tech'),
            ('https://www.atticus.tech/article/acme-raises', 'www.atticus.tech'),
        ])
        candidate, = out['candidates']
        self.assertEqual(candidate['source_id'], 'atticus-news')
        self.assertTrue(candidate['review_required'])

    def test_beam_source_use_hold_blocks_requests_but_keeps_chronicle(self):
        transport = FrontierTransport()
        args = types.SimpleNamespace(only=['beam-news', 'chronicle-news'], limit=0, follow=1)
        out = crawl.crawl_startup_news(REGISTRY, args, transport)
        self.assertEqual(transport.calls, [
            ('https://chroniclehq.com/blog', 'chroniclehq.com'),
            ('https://chroniclehq.com/article/acme-raises', 'chroniclehq.com'),
        ])
        candidate, = out['candidates']
        self.assertEqual(candidate['source_id'], 'chronicle-news')
        self.assertTrue(candidate['review_required'])

    def test_flowgo_source_use_hold_keeps_adjacent_axelia(self):
        transport = FrontierTransport()
        args = types.SimpleNamespace(only=['flowgo-news', 'axelia-oncology-news'],
                                     limit=0, follow=1)
        out = crawl.crawl_startup_news(REGISTRY, args, transport)
        self.assertEqual(transport.calls, [
            ('https://axeliaoncology.com/news', 'axeliaoncology.com'),
            ('https://axeliaoncology.com/article/acme-raises', 'axeliaoncology.com'),
        ])
        candidate, = out['candidates']
        self.assertEqual(candidate['source_id'], 'axelia-oncology-news')
        self.assertTrue(candidate['review_required'])

    def test_coram_source_use_hold_keeps_adjacent_cedar(self):
        transport = FrontierTransport()
        args = types.SimpleNamespace(only=['coram-ai-news', 'cedar-news'], limit=0, follow=1)
        out = crawl.crawl_startup_news(REGISTRY, args, transport)
        self.assertEqual(transport.calls, [
            ('https://www.cedar.com/press', 'www.cedar.com'),
            ('https://www.cedar.com/article/acme-raises', 'www.cedar.com'),
        ])
        candidate, = out['candidates']
        self.assertEqual(candidate['source_id'], 'cedar-news')
        self.assertTrue(candidate['review_required'])

    def test_trade_press_listings_yield_unreviewed_candidates(self):
        out, _ = self.run_frontier()
        by_source = {c['source_name']: c for c in out['candidates']}
        for entry in TRADE_PRESS:
            with self.subTest(id=entry['id']):
                candidate = by_source[entry['name']]
                self.assertTrue(candidate['review_required'])
                self.assertEqual(candidate['discovered_from'], entry['url'])
                self.assertTrue(candidate['amount_mentions'])
                # F6: the fixture article is about "Acme", which Atlas
                # does not track, so the candidate is unattributed —
                # the publication is recorded as its source, never
                # stamped as its subject.
                self.assertIsNone(candidate['startup'])
                self.assertEqual(candidate['attribution'], 'unattributed')
                self.assertEqual(candidate['source_id'], entry['id'])
        coverage = {row['source']: row for row in out['coverage']['sources']}
        for entry in TRADE_PRESS:
            self.assertEqual(coverage[entry['name']]['status'], 'ok')
            self.assertGreaterEqual(coverage[entry['name']]['rows'], 1)

    def test_off_host_and_non_funding_links_are_never_followed(self):
        _, transport = self.run_frontier()
        fetched = [url for url, _ in transport.calls]
        self.assertFalse(any('elsewhere.example' in url for url in fetched))
        self.assertFalse(any(url.endswith('/about') for url in fetched))


TRADE_REGISTRY = {'sources': [
    {'id': 'startup-daily-funding', 'name': 'Startup Daily',
     'url': 'https://www.startupdaily.net/topic/funding/'}]}
NEWSROOM_REGISTRY = {'sources': [
    {'id': 'canva-news', 'name': 'Canva',
     'url': 'https://www.canva.com/newsroom/news/'}]}
NUMERIC_NEWSROOM_REGISTRY = {'sources': [
    {'id': '100-news', 'name': '100',
     'url': 'https://www.get100.com/newsroom/'}]}
TRACKED = [
    {'name': 'Alloovium', 'website': 'https://alloovium.com/'},
    {'name': 'Canva', 'website': 'https://www.canva.com/'},
]
TRACKED_WITH_NUMERIC = TRACKED + [
    {'name': '100', 'website': 'https://www.get100.com/'}]
PROCORE_REGISTRY = {'sources': [
    {'id': 'procore-news', 'name': 'Procore',
     'url': 'https://www.procore.com/press'}]}
TRACKED_WITH_COMMON_WORD = TRACKED + [
    {'name': 'Around', 'website': 'https://around.co/'}]


class ArticleTransport:
    """Serve one listing whose links lead to shaped articles.

    ``articles`` maps slug -> (title, paragraph); the listing links to
    each article under its title, on the listing's own host.
    """

    def __init__(self, articles):
        self.articles = articles

    def request(self, url, allowed_host=None, **kwargs):
        parts = urlsplit(url)
        for slug, (title, paragraph) in self.articles.items():
            if url.endswith('/' + slug):
                body = (f'<title>{title}</title>'
                        f'<p>{paragraph}</p>').encode()
                return 200, {'Content-Type': 'text/html'}, body, url
        links = ''.join(
            f'<a href="{parts.scheme}://{parts.netloc}/article/{slug}">'
            f'{title}</a>'
            for slug, (title, _) in self.articles.items())
        return 200, {'Content-Type': 'text/html'}, links.encode(), url


class AttributionTests(unittest.TestCase):
    """F6: a news candidate's subject is the startup the article is
    about — never the publication that carried it."""

    def run_news(self, registry, articles, startups=TRACKED):
        args = types.SimpleNamespace(only=[], limit=0, follow=4)
        return crawl.crawl_startup_news(
            registry, args, ArticleTransport(articles), startups=startups)

    def test_trade_press_article_attributed_by_title(self):
        out = self.run_news(TRADE_REGISTRY, {
            'alloovium-raises': (
                'Alloovium raises $500,000 seed round',
                'Alloovium will use the funds to grow its team.')})
        self.assertEqual(len(out['candidates']), 1)
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], 'Alloovium')
        self.assertEqual(candidate['attribution'], 'article-title')
        self.assertEqual(candidate['source_name'], 'Startup Daily')
        self.assertEqual(candidate['source_id'], 'startup-daily-funding')

    def test_trade_press_article_attributed_by_evidence(self):
        out = self.run_news(TRADE_REGISTRY, {
            'sydney-startup-raises': (
                'Sydney startup raises $2 million seed round',
                'Alloovium has raised $2 million in seed funding to '
                'expand its hiring platform.')})
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], 'Alloovium')
        self.assertEqual(candidate['attribution'], 'article-evidence')

    def test_unattributable_article_queues_without_a_subject(self):
        out = self.run_news(TRADE_REGISTRY, {
            'zephyr-raises': (
                'Zephyr Labs raises $3 million seed round',
                'Zephyr Labs raised $3 million to build its product.')})
        candidate = out['candidates'][0]
        self.assertIsNone(candidate['startup'])
        self.assertEqual(candidate['attribution'], 'unattributed')
        self.assertEqual(candidate['source_name'], 'Startup Daily')

    def test_article_naming_two_tracked_startups_is_unattributed(self):
        out = self.run_news(TRADE_REGISTRY, {
            'two-raises': (
                'Canva and Alloovium raise new funding rounds',
                'Canva and Alloovium both announced raises this week.')})
        candidate = out['candidates'][0]
        self.assertIsNone(candidate['startup'])
        self.assertEqual(candidate['attribution'], 'unattributed')

    def test_numeric_name_is_not_attributed_by_title_or_evidence(self):
        # #1254: "100" is a real tracked startup (get100.com), but the
        # number in "$100 million" / "100 companies" is not that
        # company — a trade-press article naming no other tracked
        # startup stays unattributed instead of going to "100".
        out = self.run_news(TRADE_REGISTRY, {
            'procore-raises': (
                'Procore raises $100 million in new funding',
                'Procore raised $100 million; 100 companies joined '
                'the roundtable announcing the raise.')},
            startups=TRACKED_WITH_NUMERIC)
        candidate = out['candidates'][0]
        self.assertIsNone(candidate['startup'])
        self.assertEqual(candidate['attribution'], 'unattributed')

    def test_numeric_name_in_evidence_does_not_steal_attribution(self):
        # #1254: evidence mentioning the number 100 alongside another
        # tracked company attributes to that company, never to "100".
        out = self.run_news(TRADE_REGISTRY, {
            'sydney-startup-raises': (
                'Sydney startup raises $2 million seed round',
                'Alloovium was named among 100 companies raising '
                'this week and has raised $2 million in seed '
                'funding.')},
            startups=TRACKED_WITH_NUMERIC)
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], 'Alloovium')
        self.assertEqual(candidate['attribution'], 'article-evidence')

    def test_numeric_name_attributes_via_its_own_newsroom(self):
        # #1254: the numeric name is excluded only from text
        # matching; its own site's newsroom (name + host match for
        # get100.com) still attributes to the company.
        out = self.run_news(NUMERIC_NEWSROOM_REGISTRY, {
            'renter-network-funding': (
                'Renter network announces $5 million in seed funding',
                'The verified renter network will support renters '
                'in more cities.')},
            startups=TRACKED_WITH_NUMERIC)
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], '100')
        self.assertEqual(candidate['attribution'], 'source-newsroom')

    def test_common_word_name_is_not_attributed_by_lowercase_prose(self):
        # #1441: "Around" is a real tracked startup, but lowercase
        # "around" in evidence prose is grammar — Procore's $75M
        # press release was attributed to Around that way.
        out = self.run_news(TRADE_REGISTRY, {
            'procore-closes': (
                'Procore Closes $75 Million Funding Round',
                'Procore closed a $75 million round valuing the '
                'company at around $3 billion.')},
            startups=TRACKED_WITH_COMMON_WORD)
        candidate = out['candidates'][0]
        self.assertIsNone(candidate['startup'])
        self.assertEqual(candidate['attribution'], 'unattributed')

    def test_common_word_name_attributes_in_exact_brand_form(self):
        # #1441: the capitalised brand form still attributes.
        out = self.run_news(TRADE_REGISTRY, {
            'around-raises': (
                'Around raises $5 million seed round',
                'Around will use the funds to grow its team.')},
            startups=TRACKED_WITH_COMMON_WORD)
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], 'Around')
        self.assertEqual(candidate['attribution'], 'article-title')

    def test_untracked_source_announcing_itself_is_unattributed(self):
        # #1441: a source whose title announces itself ("Procore
        # Closes...") is about that source; Atlas does not track
        # Procore, so its round must not be stamped onto a tracked
        # name mentioned in the body.
        out = self.run_news(PROCORE_REGISTRY, {
            'procore-closes-75m-funding': (
                'Procore Closes $75 Million Funding Round Led By '
                'Tiger Global Management',
                'Alloovium was among the companies named in the '
                'release, which valued Procore at around $3 '
                'billion.')},
            startups=TRACKED_WITH_COMMON_WORD)
        candidate = out['candidates'][0]
        self.assertIsNone(candidate['startup'])
        self.assertEqual(candidate['attribution'], 'unattributed')
        self.assertEqual(candidate['source_name'], 'Procore')

    def test_company_newsroom_attributes_to_the_company(self):
        # The article names no tracked startup at all; the source IS
        # the company's own newsroom (name + host match), so the
        # company is the subject.
        out = self.run_news(NEWSROOM_REGISTRY, {
            'creator-fund': (
                'Creator fund announces $10 million in grants',
                'The fund will support creators worldwide.')})
        candidate = out['candidates'][0]
        self.assertEqual(candidate['startup'], 'Canva')
        self.assertEqual(candidate['attribution'], 'source-newsroom')
        self.assertEqual(candidate['source_name'], 'Canva')


class RecordedDedupeTests(unittest.TestCase):
    """Issue #82: a candidate whose URL is already recorded in
    startup-research.json (as an article or as a funding round's
    source) is flagged already_recorded, so review never duplicates
    an existing round. The candidate still queues for review."""

    def run_news(self, articles, startups):
        args = types.SimpleNamespace(only=[], limit=0, follow=4)
        return crawl.crawl_startup_news(
            TRADE_REGISTRY, args, ArticleTransport(articles),
            startups=startups)

    def test_candidate_matching_a_recorded_article_is_flagged(self):
        startups = [{'name': 'Alloovium', 'website': 'https://alloovium.com/',
                     'articles': [{'title': 'Alloovium raises seed',
                                   # No www, trailing slash: the recorded
                                   # spelling differs from the fetched URL.
                                   'url': 'https://startupdaily.net/article/alloovium-raises/'}],
                     'funding_rounds': []}]
        out = self.run_news({
            'alloovium-raises': (
                'Alloovium raises $500,000 seed round',
                'Alloovium will use the funds to grow its team.')}, startups)
        candidate = out['candidates'][0]
        self.assertTrue(candidate['already_recorded'])
        self.assertEqual(candidate['already_recorded_as'], 'article')
        self.assertEqual(candidate['already_recorded_for'], 'Alloovium')
        self.assertTrue(candidate['review_required'])
        self.assertEqual(out['already_recorded_candidates'], 1)

    def test_candidate_matching_a_round_source_is_flagged(self):
        startups = [{'name': 'Alloovium', 'website': 'https://alloovium.com/',
                     'articles': [],
                     'funding_rounds': [{'id': 'alloovium-seed',
                                         'source': 'https://www.startupdaily.net/article/alloovium-raises#announcement'}]}]
        out = self.run_news({
            'alloovium-raises': (
                'Alloovium raises $500,000 seed round',
                'Alloovium will use the funds to grow its team.')}, startups)
        candidate = out['candidates'][0]
        self.assertTrue(candidate['already_recorded'])
        self.assertEqual(candidate['already_recorded_as'],
                         'funding-round-source')
        self.assertEqual(candidate['already_recorded_for'], 'Alloovium')

    def test_new_candidate_is_not_flagged(self):
        startups = [{'name': 'Alloovium', 'website': 'https://alloovium.com/',
                     'articles': [{'title': 'Older story',
                                   'url': 'https://www.startupdaily.net/article/alloovium-launch'}],
                     'funding_rounds': []}]
        out = self.run_news({
            'alloovium-raises': (
                'Alloovium raises $500,000 seed round',
                'Alloovium will use the funds to grow its team.')}, startups)
        candidate = out['candidates'][0]
        self.assertFalse(candidate['already_recorded'])
        self.assertNotIn('already_recorded_as', candidate)
        self.assertEqual(out['already_recorded_candidates'], 0)



class AidocWebPageDateReplayTests(unittest.TestCase):
    # Reduced evidence from run 47202935179, latest-news.json. The issuer
    # publishes datePublished on WebPage rather than NewsArticle. Its
    # matching newsroom card also displays April 29, 2026.
    home = 'https://www.aidoc.com/about/news/'
    article = home + 'aidoc-raises-150-million-series-e-led-by-goldman-sachs-to-scale-clinical-ai-for-earlier-safer-diagnoses/'

    def packet(self, *, page_url=None, canonical=None, final=None,
               structured_day='2026-04-29T13:01:44+00:00', meta_day=None,
               og_type='article', startup_url='https://www.aidoc.com/',
               source_id='aidoc-news'):
        page_url = page_url or self.article
        canonical = canonical or self.article
        final = final or self.article
        structured = json.dumps({'@context': 'https://schema.org',
                                 '@type': 'WebPage', '@id': page_url,
                                 'url': page_url, 'datePublished': structured_day})
        om = (f'<meta property="article:published_time" content="{meta_day}">'
              if meta_day else '')
        body = (f'<html><head><title>Aidoc raises $150 million in Series E</title>'
                f'<link rel="canonical" href="{canonical}">'
                f'<meta property="og:type" content="{og_type}">'
                f'<meta property="og:url" content="{self.article}">'
                f'{om}<meta property="article:modified_time" content="2026-10-10">'
                f'<script type="application/ld+json">{structured}</script></head></html>').encode()
        listing = (f'<a href="{self.article}">news April 29, 2026 '
                   'Aidoc Raises $150 Million Series E</a>').encode()
        calls = []
        home = self.home

        class Offline:
            def request(self, url, allowed_host=None, **kwargs):
                calls.append(url)
                if url == home:
                    return 200, {'Content-Type': 'text/html'}, listing, url
                return 200, {'Content-Type': 'text/html'}, body, final

        out = crawl.crawl_startup_news(
            {'sources': [{'id': source_id, 'name': 'Aidoc', 'url': home}]},
            types.SimpleNamespace(only=[], limit=0, follow=2), Offline(),
            startups=[{'name': 'Aidoc', 'website': startup_url,
                       'funding_rounds': [{'id': 'aidoc-e', 'source': self.article}]}])
        self.assertEqual(calls, [self.home, self.article])
        [item] = out['candidates']
        self.assertTrue(item['review_required'])
        return item

    def test_reads_exact_issuer_article_webpage_date(self):
        item = self.packet()
        self.assertEqual(item['published_hint'], '2026-04-29')
        self.assertEqual(item['publication_date_state'], 'reported')
        self.assertTrue(item['already_recorded'])

    def test_other_sources_and_unbound_or_invalid_markup_remain_missing(self):
        for kwargs in ({'page_url': self.home}, {'canonical': self.home},
                       {'og_type': 'website'}, {'startup_url': 'https://example.com/'},
                       {'source_id': 'another-news-source'},
                       {'final': self.home + 'a-different-article/'},
                       {'structured_day': '2026-02-30'}):
            with self.subTest(kwargs=kwargs):
                item = self.packet(**kwargs)
                self.assertEqual((item['published_hint'], item['publication_date_state']),
                                 ('', 'missing'))

    def test_conflicting_bound_assertions_withhold_date(self):
        item = self.packet(meta_day='2026-04-30')
        self.assertEqual((item['published_hint'], item['publication_date_state']),
                         ('', 'conflict'))

    def test_valid_explicit_date_remains_available(self):
        item = self.packet(meta_day='2026-04-29', page_url=self.home)
        self.assertEqual((item['published_hint'], item['publication_date_state']),
                         ('2026-04-29', 'reported'))


class AivenVisibleNewsDateReplayTests(unittest.TestCase):
    # Reduced parsed observations from saved startup news run 61. The
    # September date belongs to the issuer page, not the March financing.
    home = 'https://aiven.io/press'
    url = home + '/aiven-raises-usd100m-series-c-to-expand-global-open-source-innovation'
    heading = 'Aiven raises $100M Series C to expand global open source innovation'
    display = 'Sep 28, 2021'

    def packets(self):
        entry = {'id': 'aiven-news', 'name': 'Aiven', 'url': self.home}
        index = {'aiven': ('Aiven', 'aiven.io')}
        listing = {'url': self.home, 'final_url': self.home, 'status': 'ok', 'http_status': 200,
                   'links': [{'url': self.url, 'text': self.heading + ' Read more',
                              'context': f'{self.display} {self.heading} Read more'}]}
        article = {'url': self.url, 'final_url': self.url, 'status': 'ok', 'http_status': 200,
                   'headings': [{'level': 'h1', 'text': self.heading}],
                   'article_markup': {'canonical_hint': self.url, 'date_evidence': []},
                   'evidence': {'funding_stage': [{'source': self.url,
                                                   'text': f'{self.display} — {self.heading}'}]}}
        return entry, index, listing, article

    def test_visible_day_requires_exact_issuer_and_matching_article_and_list_card(self):
        hint = crawl.issuer_news_publication_hint
        self.assertEqual(hint(*self.packets()), ('2021-09-28', 'reported'))
        for name in ('issuer', 'website', 'listing redirect', 'article redirect', 'canonical',
                     'related link', 'related article', 'foreign observation', 'invalid calendar',
                     'ambiguous heading', 'truncated'):
            with self.subTest(name=name):
                entry, index, listing, article = self.packets()
                observation = article['evidence']['funding_stage'][0]
                if name == 'issuer': entry['id'] = 'other-news'
                if name == 'website': index['aiven'] = ('Aiven', 'example.com')
                if name == 'listing redirect': listing['url'] += '/'
                if name == 'article redirect': article['url'] += '-old'
                if name == 'canonical': article['article_markup']['canonical_hint'] = self.home
                if name == 'related link': listing['links'][0]['url'] += '-other'
                if name == 'related article': observation['text'] += ' extension'
                if name == 'foreign observation': observation['source'] += '-other'
                if name == 'invalid calendar': observation['text'] = f'Feb 29, 2021 — {self.heading}'
                if name == 'ambiguous heading': article['headings'].append({'level': 'h1', 'text': 'Other'})
                if name == 'truncated': article['article_markup']['truncated'] = True
                expected = 'incomplete' if name == 'truncated' else 'missing'
                self.assertEqual(hint(entry, index, listing, article), ('', expected))

    def test_date_disagreement_and_standard_metadata_control(self):
        hint = crawl.issuer_news_publication_hint
        for name in ('card differs', 'two article dates', 'standard metadata differs', 'standard agrees'):
            with self.subTest(name=name):
                entry, index, listing, article = self.packets()
                if name == 'card differs':
                    listing['links'][0]['context'] = f'Sep 29, 2021 {self.heading} Read more'
                if name == 'two article dates':
                    article['evidence']['funding_stage'].append(
                        {'source': self.url, 'text': f'Sep 29, 2021 — {self.heading}'})
                if name.startswith('standard'):
                    article['article_markup']['date_evidence'].append(
                        {'value': '2021-09-29' if name.endswith('differs') else '2021-09-28'})
                result = ('2021-09-28', 'reported') if name == 'standard agrees' else ('', 'conflict')
                self.assertEqual(hint(entry, index, listing, article), result)
        entry, index, listing, article = self.packets()
        listing['links'] = []
        article['article_markup']['date_evidence'] = [{'value': '2021-09-29'}]
        self.assertEqual(hint(entry, index, listing, article), ('2021-09-29', 'reported'))


class AugustRoboticsVisibleNewsReplayTests(unittest.TestCase):
    # Reduced parsed evidence from startup news archives 60 and 61.
    home = 'https://augustrobotics.com/news'
    url = home + '/august-robotics-raises-30m-series-b-to-accelerate-autonomous-construction-robotics'
    heading = 'August Robotics raises $30m Series B to accelerate autonomous construction robotics'
    browser_title = 'August Robotics | News'
    card = '21 May 2026 August Robotics has raised a US$30 million Series B round led by Big Pi Ventures'

    def packets(self):
        entry = {'id': 'august-robotics-news', 'name': 'August Robotics', 'url': self.home}
        idx = {'august robotics': ('August Robotics', 'augustrobotics.com')}
        listing = {'url': self.home, 'final_url': self.home, 'status': 'ok',
                   'profile_links': [{'url': self.url, 'text': self.card}]}
        article = {'url': self.url, 'final_url': self.url, 'status': 'ok', 'title': self.browser_title,
                   'article_markup': {'canonical_hint': None, 'date_evidence': [], 'truncated': False},
                   'headings': [{'level': 'h1', 'text': self.heading}, {'level': 'h3', 'text': '21 May 2026'},
                                {'level': 'h1', 'text': 'Heading 1'}],
                   'evidence': {'funding_stage': [{'text': self.heading + ' — 21 May 2026', 'source': self.url}]}}
        return entry, idx, listing, article

    def test_generic_title_and_missing_date_use_same_issuer_card(self):
        self.assertEqual(crawl.issuer_news_fields(*self.packets()), (self.heading, '2026-05-21', 'reported'))

    def test_unbound_or_unrelated_evidence_does_not_change_fields(self):
        for case in ('issuer', 'identity', 'listing redirect', 'article redirect', 'partial status',
                     'listing unchanged', 'canonical', 'truncated', 'heading order', 'card URL',
                     'card stage', 'foreign observation', 'wrong paragraph', 'invalid date', 'DEWALT'):
            with self.subTest(case=case):
                entry, idx, listing, article = self.packets()
                card = listing['profile_links'][0]
                evidence = article['evidence']['funding_stage'][0]
                if case == 'issuer': entry['id'] = 'other-news'
                if case == 'identity': idx['august robotics'] = ('August Robotics', 'other.example')
                if case == 'listing redirect': listing['final_url'] += '/'
                if case == 'article redirect': article['url'] += '-redirect'
                if case == 'partial status': article['http_status'] = 206
                if case == 'listing unchanged': listing['not_modified'] = True
                if case == 'canonical': article['article_markup']['canonical_hint'] = self.home
                if case == 'truncated': article['article_markup']['truncated'] = True
                if case == 'heading order': article['headings'] = article['headings'][::-1]
                if case == 'card URL': card['url'] += '-neighbor'
                if case == 'card stage': card['text'] = self.card.replace('Series B', 'Series C')
                if case == 'foreign observation': evidence['source'] += '-neighbor'
                if case == 'wrong paragraph': evidence['text'] = 'A different heading — 21 May 2026'
                if case == 'invalid date': card['text'] = self.card.replace('21 May', '30 Feb')
                if case == 'DEWALT':
                    url = self.home + '/dewalt-r-unveils-the-worlds-first-downward-drilling-fleet-capable-robot'
                    article['url'] = article['final_url'] = card['url'] = url
                    article['headings'][0]['text'] = 'DEWALT unveils fleet-capable drilling robot'
                    article['headings'][1]['text'] = '20 January 2026'
                    card['text'] = '20 January 2026 DEWALT in collaboration with August Robotics announces a new robot'
                state = 'incomplete' if case == 'truncated' else 'missing'
                self.assertEqual(crawl.issuer_news_fields(entry, idx, listing, article),
                                 (self.browser_title, '', state))

    def test_title_and_date_provenance_respects_standard_metadata(self):
        for case in ('dated card disagrees', 'second dated card disagrees', 'structured date disagrees', 'agrees'):
            with self.subTest(case=case):
                entry, idx, listing, article = self.packets()
                if case == 'dated card disagrees':
                    listing['profile_links'][0]['text'] = self.card.replace('21 May', '22 May')
                if case == 'second dated card disagrees':
                    listing['profile_links'].append({'url': self.url, 'text': self.card.replace('21 May', '22 May')})
                if case in ('structured date disagrees', 'agrees'):
                    article['article_markup']['date_evidence'] = [
                        {'value': '2026-05-21' if case == 'agrees' else '2026-05-22'}]
                article['title'] = 'Already a substantive headline'
                fields = crawl.issuer_news_fields(entry, idx, listing, article)
                self.assertEqual(fields, (article['title'], '2026-05-21', 'reported')
                                 if case == 'agrees' else (article['title'], '', 'conflict'))
        entry, idx, listing, article = self.packets()
        listing['profile_links'] = []
        article['article_markup']['date_evidence'] = [{'value': '2026-05-22'}]
        self.assertEqual(crawl.issuer_news_fields(entry, idx, listing, article),
                         (self.browser_title, '2026-05-22', 'reported'))


class CardlessPublicationDateReplayTests(unittest.TestCase):
    # Reduced parsed evidence from archived startup news runs 60 and 61.
    home = 'https://www.cardless.com/blog'
    url = home + '/series-c'
    headline = 'Announcing our Series C'
    title = 'Cardless Blog - ' + headline
    label = headline + ' Announcement · Sep 22, 2025'

    def packets(self):
        entry = {'id': 'cardless-news', 'name': 'Cardless', 'url': self.home}
        idx = {'cardless': ('Cardless', 'cardless.com')}
        listing = {'url': self.home, 'final_url': self.home, 'status': 'ok',
                   'article_markup': {'canonical_hint': self.home},
                   'profile_links': [{'url': self.url, 'text': self.label}]}
        article = {'url': self.url, 'final_url': self.url, 'status': 'ok', 'title': self.title,
                   'article_markup': {'canonical_hint': self.url},
                   'headings': [{'level': 'h1', 'text': self.headline}]}
        return entry, idx, listing, article

    def test_issuer_index_repairs_missing_publication_date_only(self):
        self.assertEqual(crawl.issuer_news_fields(*self.packets()),
                         (self.title, '2025-09-22', 'reported'))

    def test_unbound_malformed_and_unrelated_cards_stay_missing(self):
        for case in ('source id', 'issuer website', 'index redirect', 'index canonical',
                     'index truncated', 'article redirect', 'article partial', 'article canonical',
                     'article heading', 'multiple headings', 'article title', 'link URL', 'link stage',
                     'wrong date', 'fetch date only', 'index unchanged', 'product launch'):
            with self.subTest(case=case):
                entry, idx, listing, article = self.packets()
                card = listing['profile_links'][0]
                if case == 'source id': entry['id'] = 'unregistered-cardless'
                if case == 'issuer website': idx['cardless'] = ('Cardless', 'elsewhere.example')
                if case == 'index redirect': listing['final_url'] += '/'
                if case == 'index canonical': listing['article_markup']['canonical_hint'] = None
                if case == 'index truncated': listing['article_markup']['truncated'] = True
                if case == 'article redirect': article['url'] += '-neighbor'
                if case == 'article partial': article['http_status'] = 206
                if case == 'article canonical': article['article_markup']['canonical_hint'] = self.home
                if case == 'article heading': article['headings'][0]['text'] = 'Announcing our Series B'
                if case == 'multiple headings': article['headings'].append(article['headings'][0])
                if case == 'article title': article['title'] += ' and other news'
                if case == 'link URL': card['url'] += '?campaign=next'
                if case == 'link stage': card['text'] = self.label.replace('Series C', 'Series B')
                if case == 'wrong date': card['text'] = self.label.replace('Sep 22', 'Feb 30')
                if case == 'fetch date only':
                    card['text'] = self.headline
                    article['checked_at'] = '2026-12-06T00:00:00Z'
                if case == 'index unchanged':
                    listing.update(http_status=304, not_modified=True)
                if case == 'product launch':
                    url = self.home + '/cardless-and-simon-launch-premium-retail-credit-card-on-american-express-network'
                    article.update(url=url, final_url=url, title='Cardless Blog - Cardless and Simon® Launch Premium Retail Credit Card on American Express Network')
                    article['article_markup']['canonical_hint'] = card['url'] = url
                    card['text'] = 'Cardless and Simon® Launch Premium Retail Credit Card on American Express Network Announcement · Jul 30, 2025'
                    article['headings'][0]['text'] = card['text'].split(' Announcement · ')[0]
                self.assertEqual(crawl.issuer_news_fields(entry, idx, listing, article),
                                 (article['title'], '', 'missing'))

    def test_offline_crawl_preserves_recorded_round_and_follow_budget(self):
        calls = []
        product = self.home + '/cardless-and-simon-launch-premium-retail-credit-card-on-american-express-network'
        # Reduced HTML equivalent of the saved listing and primary article.
        bodies = {
            self.home: f'<head><link rel="canonical" href="{self.home}"></head><a href="{self.url}">{self.label}</a>'
                       f'<a href="{product}">Cardless and Simon launch a credit card</a>',
            self.url: f'<head><link rel="canonical" href="{self.url}"><title>{self.title}</title></head>'
                      f'<h1>{self.headline}</h1><p>Cardless announces its $60 million Series C.</p>',
        }

        class Offline:
            def request(self, url, host, **kwargs):
                calls.append((url, host))
                return 200, {'Content-Type': 'text/html'}, bodies[url].encode(), url

        result = crawl.crawl_startup_news(
            {'sources': [self.packets()[0]]},
            types.SimpleNamespace(only=[], limit=1, follow=1), Offline(),
            startups=[{'name': 'Cardless', 'website': 'https://www.cardless.com',
                       'funding_rounds': [{'source': self.url}]}])
        self.assertEqual(calls, [(self.home, 'www.cardless.com'), (self.url, 'www.cardless.com')])
        [candidate] = result['candidates']
        self.assertEqual(candidate['startup'], 'Cardless')
        self.assertEqual(candidate['published_hint'], '2025-09-22')
        self.assertEqual(candidate['publication_date_state'], 'reported')
        self.assertTrue(candidate['review_required'])
        self.assertTrue(candidate['already_recorded'])
        self.assertEqual(candidate['already_recorded_as'], 'funding-round-source')

    def test_standard_markup_can_agree_conflict_or_work_without_index_card(self):
        for card_date, markup_date, outcome in (
            (self.label, '2025-09-22', ('2025-09-22', 'reported')),
            (self.label, '2025-09-23', ('', 'conflict')),
            (self.headline, '2025-09-23', ('2025-09-23', 'reported')),
        ):
            with self.subTest(card_date=card_date, markup_date=markup_date):
                entry, idx, listing, article = self.packets()
                article['article_markup']['date_evidence'] = [{'value': markup_date}]
                listing['profile_links'][0]['text'] = card_date
                self.assertEqual(crawl.issuer_news_fields(entry, idx, listing, article),
                                 (self.title, *outcome))


class UluuNewswireReplayTests(unittest.TestCase):
    def test_exact_series_link_keeps_a_slot_under_normal_two_article_budget(self):
        # Reduced replay of the issuer's press archive (2026-12-01).
        # The older Series A label says "attracts"; the stage is in its href.
        home = 'https://www.uluu.com.au/press'
        listing = b"""<html><main>
          <a href="/press/good-citizens">Uluu and Good Citizens launch sunglasses</a>
          <a href="/press/industry-growth">Uluu awarded $2.1 million in Australian Government funding</a>
          <a href="/press/carbon-innovation">Uluu awarded $1.5 million in grant funding</a>
          <a href="/press/series-a">Uluu attracts $16m to scale world-first plastic alternative</a>
          <a href="/press/series-awards">Uluu funding awards series</a>
          <a href="https://news.example.com/series-a">Uluu Series A elsewhere</a>
        </main></html>"""
        existing = home + '/series-a'
        calls = []
        class Offline:
            def request(self, url, allowed_host=None, **kwargs):
                calls.append(url)
                if url == home:
                    return 200, {'Content-Type': 'text/html'}, listing, url
                if url == existing:
                    # This test deliberately does not invent an announcement
                    # date in markup; the date needs review against the archive.
                    return 200, {'Content-Type': 'text/html'}, b'<title>Uluu Series A</title><p>Uluu raised $16 million in Series A funding.</p>', url
                return 200, {'Content-Type': 'text/html'}, b'<title>Uluu awarded government funding</title>', url

        result = crawl.crawl_startup_news(
            {'sources': [{'id': 'uluu-news', 'name': 'ULUU', 'url': home}]},
            types.SimpleNamespace(only=[], limit=0, follow=2), Offline(),
            startups=[{'name': 'ULUU', 'website': 'https://www.uluu.com.au/',
                       'funding_rounds': [{'id': 'uluu-series-a-official-announcement', 'source': existing}]}])
        self.assertEqual(calls, [home, existing, home + '/industry-growth'])
        first, second = result['candidates']
        self.assertEqual(first['startup'], 'ULUU')
        self.assertEqual(first['attribution'], 'source-newsroom')
        self.assertTrue(first['already_recorded'])
        self.assertTrue(first['review_required'])
        self.assertEqual(first['publication_date_state'], 'missing')
        self.assertEqual(second['url'], home + '/industry-growth')


class MgaThermalNewsroomReplayTests(unittest.TestCase):
    def test_corrected_newsroom_recovers_issuer_funding_release(self):
        # Reduced public-read fixture, 2026-12-02. The retired route really
        # returned 404; this transport replays observations without I/O.
        old = 'https://mgathermal.com/news'
        listing = 'https://mgathermal.com/newsroom/all'
        funding = ('https://mgathermal.com/newsroom-posts/'
                   'energy-storage-innovator-mga-thermal-secures-aud-17m-to-accelerate-decarbonisation-of-heavy-industry')
        listing_body = (
            '<a href="/newsroom-posts/website">New company website</a>'
            f'<a href="{funding}">MGA Thermal announces A$17 million funding</a>'
            '<a href="https://external.example/funding">MGA Thermal funding</a>'
        ).encode()
        release = (b'<title>MGA Thermal announces A$17 million funding</title>'
                   b'<p>MGA Thermal secured AUD $17 million in new investment.</p>')

        def replay(registry):
            calls = []
            class Offline:
                def request(self, url, host):
                    calls.append((url, host))
                    fixtures = {old: (404, b''), listing: (200, listing_body),
                                funding: (200, release)}
                    status, body = fixtures[url]
                    return status, {'Content-Type': 'text/html'}, body, url

            outcome = crawl.crawl_startup_news(
                registry, types.SimpleNamespace(only=['mga-thermal-news'], limit=1, follow=1),
                Offline(), startups=[{'name': 'MGA Thermal', 'website': 'https://mgathermal.com/'}])
            return outcome, calls

        prior, calls = replay({'sources': [{'id': 'mga-thermal-news', 'name': 'MGA Thermal', 'url': old}]})
        self.assertEqual(calls, [(old, 'mgathermal.com')])
        self.assertEqual(prior['coverage']['fetch_status'], 'none_succeeded')
        self.assertEqual(prior['candidates'], [])
        revised, calls = replay(REGISTRY)
        self.assertEqual(calls, [(listing, 'mgathermal.com'), (funding, 'mgathermal.com')])
        [candidate] = revised['candidates']
        self.assertEqual(candidate['url'], funding)
        self.assertEqual(candidate['startup'], 'MGA Thermal')
        self.assertEqual(candidate['attribution'], 'source-newsroom')
        self.assertTrue(candidate['review_required'])


class BarajaArchiveReplayTests(unittest.TestCase):
    root = 'https://www.baraja.com'
    archive = root + '/en/blog'
    a = '/en/blog/baraja-maker-of-lidar--closes-series-a-32-million'
    b = '/en/blog/lidar-innovator-baraja-raises-audusd40m-to-enable-autonomous-vehicles-sooner'
    veoneer = '/en/blog/press-release-baraja-receives-investment-from-veoneer-on-the-heels-of-the-advanced-development'

    def index(self, supplement='', *, block_type='application/json', path='blog'):
        posts = [
            {'path': self.veoneer, 'title': 'Baraja receives investment from Veoneer'},
            {'path': self.a, 'title': 'Baraja closes Series A with $32 million'},
            {'path': self.a, 'title': 'Baraja closes Series A with $32 million'},
            {'path': self.b, 'title': 'Baraja raises AUD$40m'},
            {'path': '//outside.example/en/blog/other', 'title': 'Baraja raises Series C'},
            {'path': '/en/blog/x/../secret', 'title': 'Baraja raises Series C'},
            {'path': '/en/blog/x?token=private', 'title': 'Baraja raises Series C'},
            {'path': '/en/blog/fundamental-flaw', 'title': 'Baraja discusses a fundamental flaw'},
            {'path': '/en/blog/other-company', 'title': 'OtherCo raises a Series C with Baraja as a customer'},
            {'path': '/en/blog/raises-the-bar', 'title': 'Baraja raises the bar for road safety'},
        ]
        doc = {'page': '/[lang]/[...path]', 'query': {'lang': 'en', 'path': [path]},
               'props': {'pageProps': {'content': [{'_type': 'recentBlogPosts', 'posts': posts}]}}}
        return (f'<a href="{self.veoneer}">Learn more</a><button>2</button>'
                f'<script id="__NEXT_DATA__" type="{block_type}">{json.dumps(doc)}</script>'
                + supplement).encode()

    def replay(self, body, *, entry_id='baraja-news', final=None):
        calls = []
        case = self
        class Offline:
            def request(self, url, host):
                calls.append((url, host))
                if url == case.archive:
                    return 200, {'Content-Type': 'text/html'}, body, final or case.archive
                assert url == case.root + case.veoneer
                return 200, {'Content-Type': 'text/html'}, b'<title>Baraja receives investment from Veoneer</title>', url

        args = types.SimpleNamespace(only=[], limit=1, follow=2)
        registry = {'sources': [{'id': entry_id, 'name': 'Baraja', 'url': self.archive}]}
        startups = [{'name': 'Baraja', 'website': self.root,
                     'funding_rounds': [{'source': self.root + self.a}]}]
        out = crawl.crawl_startup_news(registry, args, Offline(), startups=startups)
        return out, calls

    def test_retains_page_one_and_extracts_older_embedded_links_without_following_them(self):
        out, calls = self.replay(self.index())
        self.assertEqual(calls, [(self.archive, 'www.baraja.com'),
                                 (self.root + self.veoneer, 'www.baraja.com')])
        self.assertEqual([c['url'] for c in out['candidates']], [self.root + self.veoneer])
        leads = out['archive_review_leads']
        self.assertEqual([c['url'] for c in leads], [self.root + self.a, self.root + self.b])
        self.assertEqual([c['already_recorded'] for c in leads], [True, False])
        self.assertTrue(all(c['review_required'] and c['discovered_from'] == self.archive for c in leads))
        self.assertTrue(all('published_hint' not in c and 'amount_mentions' not in c for c in leads))

    def test_fails_closed_for_wrong_route_schema_and_extra_blocks(self):
        cases = [
            (self.index(), {'entry_id': 'other-source'}),
            (self.index(), {'final': self.archive + '?mode=preview'}),
            (self.index(block_type='text/javascript'), {}),
            (self.index(path='products'), {}),
            (self.index(self.index().decode()), {}),
            (b'<script id="__NEXT_DATA__" type="application/json">' + b'[' * 1500 + b'</script>', {}),
            (b'<template>' + self.index() + b'</template>', {}),
            (b' ' * (256 * 1024) + self.index(), {}),
        ]
        for body, kwargs in cases:
            with self.subTest(kwargs=kwargs, body=body[:75]):
                out, _ = self.replay(body, **kwargs)
                self.assertEqual(out['archive_review_leads'], [])


class AgriDigitalNewsroomReplayTests(unittest.TestCase):
    def test_news_category_recovers_mixed_financing_without_increasing_follow_limit(self):
        # Reduced issuer HTML replay, 2026-12-03. Both listing routes returned
        # 200. /news had section navigation, not usable article links.
        host = 'www.agridigital.io'
        root = 'https://' + host
        old = root + '/news'
        new = root + '/blog-categories/news'
        financing = root + '/post/agridigitial-raises-25m-to-grow-the-value-of-grain'
        integration = root + '/post/agridigital-and-geora-launch-integration'
        fixtures = {
            old: b'<a href="/news/media-releases">Media Releases</a>',
            new: (f'<a href="{financing}">AgriDigital Raises $25M</a>'
                  f'<a href="{financing}">AgriDigital Raises $25M</a>'
                  f'<a href="{integration}">AgriDigital and Geora launch integration</a>'
                  '<a href="https://news.example/raises">AgriDigital raises capital</a>').encode(),
            financing: b'<title>AgriDigital Raises $25M</title><p>The round combines debt and equity.</p>',
            integration: b'<title>AgriDigital and Geora launch integration</title><p>A software integration.</p>',
        }
        calls = []

        class Offline:
            def request(self, url, allowed_host):
                calls.append((url, allowed_host))
                return 200, {'Content-Type': 'text/html'}, fixtures[url], url

        args = types.SimpleNamespace(only=['agridigital-news'], limit=1, follow=2)
        startups = [{'name': 'AgriDigital', 'website': 'https://agridigital.io/',
                     'articles': [{'url': financing}]}]
        entry = next(s for s in REGISTRY['sources'] if s['id'] == 'agridigital-news')
        prior = crawl.crawl_startup_news({'sources': [{**entry, 'url': old}]},
                                        args, Offline(), startups=startups)
        self.assertEqual(prior['candidates'], [])
        self.assertEqual(calls, [(old, host)])
        calls.clear()
        result = crawl.crawl_startup_news(REGISTRY, args, Offline(), startups=startups)
        self.assertEqual(calls, [(new, host), (financing, host), (integration, host)])
        first, second = result['candidates']
        self.assertEqual((first['startup'], first['already_recorded_as']),
                         ('AgriDigital', 'article'))
        self.assertEqual(second['url'], integration)
        self.assertFalse(second['already_recorded'])
        self.assertTrue(all(row['review_required'] for row in result['candidates']))

if __name__ == '__main__':
    unittest.main()


class ArlulaNewsroomReplayTests(unittest.TestCase):
    def test_pinned_www_seed_recovers_current_round_without_following_old_redirect(self):
        entry = next(x for x in REGISTRY['sources'] if x['id'] == 'arlula-news')
        old = 'https://arlula.com/news'
        root = 'https://www.arlula.com/news'
        url = root + '/arlula-raises-3-4m-as-defence-and-ai-demands-reshape-satellite-data-infrastructure'
        self.assertEqual(entry['url'], root)
        # Minimise the captured redirect and listing to their operative
        # structure. The other links are controls, not funding evidence.
        responses = {
            old: (301, {'Location': root}, b''),
            root: (200, {}, b'<a href="/news/product-update">Product update</a>'
                            b'<a href="https://example.org/news/funding">Funding story</a>'
                            + f'<a href="{url}">Arlula raises $3.4m</a>'.encode()),
            url: (200, {}, b'<title>Arlula raises $3.4m</title>'
                           b'<p>March 25, 2026: Arlula announced a $3.4 million capital raise.</p>'),
        }
        args = types.SimpleNamespace(only=[], limit=1, follow=2)
        startups = [{'name': 'Arlula', 'website': 'https://www.arlula.com/'}]
        for source in ({**entry, 'url': old}, entry):
            calls = []
            transport = crawl.Transport()

            def open_response(request, **_):
                calls.append(request.full_url)
                status, headers, body = responses[request.full_url]
                res = io.BytesIO(body)
                res.status = status
                res.headers = {'Content-Type': 'text/html', **headers}
                return res

            with patch.object(transport.opener, 'open', side_effect=open_response), \
                 patch.object(crawl.socket, 'getaddrinfo',
                              return_value=[(2, 1, 6, '', ('8.8.8.8', 443))]), \
                 patch.object(crawl.time, 'sleep'):
                result = crawl.crawl_startup_news({'sources': [source]}, args, transport, startups=startups)
            if source['url'] == old:
                self.assertEqual(calls, [old])
                self.assertEqual(result['results'][0]['pages'][0]['reason'],
                                 'redirect leaves the approved HTTPS host')
                self.assertEqual(result['candidates'], [])
            else:
                self.assertEqual(calls, [root, url])
                self.assertEqual([(x['startup'], x['url'], x['review_required'])
                                  for x in result['candidates']], [('Arlula', url, True)])


class AbridgeSitemapReplayTests(unittest.TestCase):
    origin = 'https://www.abridge.com'
    listing = origin + '/blog?type=press'
    sitemap = origin + '/sitemap.xml'
    c = origin + '/press-release/series-c-150'
    d = origin + '/press-release/series-d'
    e = origin + '/blog/series-e'
    a1 = origin + '/press-release/abridge-secures-12-5m-in-funding'
    b = origin + '/press-release/abridge-raises-30m-to-accelerate-adoption-of-its-proven-generative-ai-solution-across-u-s-healthcare-systems'

    def xml(self, urls):
        return ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
                ''.join(f'<url><loc>{url}</loc><lastmod>2026-12-02</lastmod></url>' for url in urls) +
                '</urlset>').encode()

    def replay(self, xml, *, follow=2, source_id='abridge-news',
               website=None, listing_body=b'<h1>Recent announcements</h1>',
               listing_final=None, sitemap_final=None, content_type='application/xml; charset=utf-8',
               redirect=None):
        calls = []
        case = self
        class Offline:
            def request(self, url, host, **kwargs):
                calls.append((url, host))
                if url == case.listing:
                    return 200, {'Content-Type': 'text/html'}, listing_body, listing_final or url
                if url == case.sitemap:
                    assert kwargs['accept'] == 'application/xml,text/xml'
                    if redirect:
                        kwargs['redirect_guard'](redirect)
                    return 200, {'Content-Type': content_type}, xml, sitemap_final or url
                assert url == case.c
                return 200, {'Content-Type': 'text/html'}, b'<title>Abridge raises a Series C</title>', url
        out = crawl.crawl_startup_news(
            {'sources':[{'id':source_id,'name':'Abridge','url':self.listing}]},
            types.SimpleNamespace(only=[], limit=1, follow=follow), Offline(),
            startups=[{'name':'Abridge','website':website or self.origin,
                       'funding_rounds':[{'source':self.e}]}])
        return out, calls

    def test_archive_uses_unused_slot_and_keeps_only_unvisited_finance_urls(self):
        noise = [
            self.e, self.e + '-media-recap', self.origin + '/blog/beckers-series-e',
            self.origin + '/blog/abridge-raises-30m-for-charity',
            self.origin + '/press-release/otherco-raises-30m-in-funding',
            self.origin + '/press-release/series-z',
            'https://evil.example/press-release/series-f', self.origin + '/platform/series-f',
            self.origin + '/blog/series-f?preview=true', self.origin + '/blog/%73eries-f',
            self.origin + '/blog/series-f#more', self.origin + '/blog/../series-f',
        ]
        result, calls = self.replay(self.xml([self.a1,self.b,self.c,self.d,self.e]+noise),follow=1)
        self.assertEqual(calls, [(self.listing, 'www.abridge.com'), (self.sitemap, 'www.abridge.com')])
        self.assertEqual(result['candidates'], [])
        self.assertEqual(result['results'][0]['archive_sitemap']['lead_count'], 5)
        leads = result['archive_review_leads']
        self.assertEqual([c['url'] for c in leads], [self.a1,self.b,self.c,self.d,self.e])
        self.assertEqual([c['already_recorded'] for c in leads], [False,False,False,False,True])
        self.assertTrue(all(c['review_required'] and c['discovered_from']==self.sitemap
                            and 'published_hint' not in c and 'amount_mentions' not in c for c in leads))

    def test_existing_funding_follow_takes_precedence_and_zero_has_no_archive_fetch(self):
        xml = self.xml([self.e])
        out, calls = self.replay(xml, listing_body=b'<a href="/press-release/series-c-150">Series C funding</a>')
        self.assertEqual(calls, [(self.listing, 'www.abridge.com'), (self.c, 'www.abridge.com')])
        self.assertEqual([c['url'] for c in out['candidates']], [self.c])
        self.assertNotIn('archive_sitemap', out['results'][0])
        for context in ({'follow':0}, {'source_id':'wrong-id'}, {'website':'https://other.example'},
                        {'listing_final':self.origin+'/blog'}):
            with self.subTest(context=context):
                out, calls = self.replay(xml, **context)
                self.assertEqual(calls, [(self.listing, 'www.abridge.com')])
                self.assertEqual(out['archive_review_leads'], [])

    def test_rejects_redirects_non_xml_oversized_and_nested_indexes(self):
        xml = self.xml([self.e])
        invalid = [
            (xml, {'sitemap_final':self.origin+'/elsewhere.xml'}),
            (xml, {'redirect':self.origin+'/different.xml'}),
            (xml, {'content_type':'text/html'}),
            (b'<!DOCTYPE urlset [<!ENTITY d "https://elsewhere.example">]>'+xml, {}),
            (xml.decode().encode('utf-16'), {}),
            (b' ' * crawl.ABRIDGE_SITEMAP_LIMIT+xml, {}),
            (self.xml([self.e]*(crawl.ABRIDGE_SITEMAP_URL_LIMIT+1)), {}),
            (xml[:-7], {}),
            (b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap>'
             b'<loc>https://www.abridge.com/nested.xml</loc></sitemap></sitemapindex>', {}),
        ]
        for body, kwargs in invalid:
            with self.subTest(kwargs=kwargs, body=body[:75]):
                out, calls = self.replay(body, **kwargs)
                self.assertEqual(len(calls), 2)
                self.assertEqual(out['archive_review_leads'], [])
                self.assertEqual(out['results'][0]['archive_sitemap']['status'], 'skipped')


class IssuerRDAwardReplayTests(unittest.TestCase):
    def test_diraq_issuer_award_fills_a_spare_follow_slot(self):
        listing = 'https://www.diraq.com/newsdesk'
        rows = json.loads((ROOT / 'tests/fixtures/diraq-award-news-links.json').read_text())
        award = next(r['url'] for r in rows if 'finalizes-38m' in r['url'])
        prior = next(r['url'] for r in rows if 'secures-ctcp' in r['url'])
        original = list(rows)
        original += [
            {'url':'https://outside.example/award','text':'Diraq secures $12m R&D award'},
            {'url':listing+'/other-company-award','text':'Other Company secures $12m R&D award with Diraq'},
            {'url':listing+'/unpriced-r-and-d-award','text':'Diraq secures R&D award'},
            {'url':listing+'/honorary-award','text':'Diraq wins $10,000 leadership award'},
        ]

        def replay(follow, official=True):
            entry = {'id':'diraq-news','name':'Diraq','url':listing}
            calls = []
            class Offline:
                def request(self, url, host):
                    calls.append(url)
                    if url == listing:
                        return 200, {'Content-Type':'text/html'}, b'fixture', url
                    if url in (prior,award):
                        return 200, {'Content-Type':'text/html'}, b'<title>Issuer announcement</title>', url
                    raise AssertionError(f'unexpected follow {url}')

            parser = crawl.extract_page
            def extract(body, url):
                if url == listing:
                    return {'profile_links':original}
                return parser(body, url)

            with patch.object(crawl,'extract_page',side_effect=extract):
                result = crawl.crawl_startup_news(
                    {'sources':[entry]},types.SimpleNamespace(only=[],limit=0,follow=follow),Offline(),
                    startups=[{'name':'Diraq','website':listing if official else 'https://unrelated.example/'}])
            return calls, result['candidates']

        self.assertEqual(replay(0)[0],[listing])
        self.assertEqual(replay(1)[0],[listing,prior])
        calls, candidates = replay(2)
        self.assertEqual(calls,[listing,prior,award])
        self.assertEqual([r['url'] for r in candidates],[prior,award])
        self.assertTrue(all(r['review_required'] for r in candidates))
        self.assertEqual(replay(20)[0],[listing,prior,award])
        self.assertEqual(replay(2,official=False)[0],[listing,prior])


SAMPLING_SPEC = importlib.util.spec_from_file_location(
    'crawl_sampling_for_news_tests', ROOT / 'scripts/crawl_sampling.py')
sampling = importlib.util.module_from_spec(SAMPLING_SPEC)
SAMPLING_SPEC.loader.exec_module(sampling)


class RevalidatingTransport:
    """A Startup Daily listing that answers 304 to its stored ETag.

    Records (url, kwargs) per call so tests can prove the listing was
    revalidated conditionally and that no article request followed.
    """

    LISTING = 'https://www.startupdaily.net/topic/funding/'
    ARTICLE = 'https://www.startupdaily.net/article/alloovium-raises'
    ETAG = '"listing-v1"'
    LAST_MODIFIED = 'Wed, 03 Dec 2026 00:00:00 GMT'

    def __init__(self):
        self.calls = []

    def request(self, url, allowed_host=None, **kwargs):
        self.calls.append((url, kwargs))
        if url == self.ARTICLE:
            body = (b'<title>Alloovium raises $500,000 seed round</title>'
                    b'<p>Alloovium will use the funds to grow its team.</p>')
            return 200, {'Content-Type': 'text/html'}, body, url
        validators = kwargs.get('validators') or {}
        if validators.get('etag') == self.ETAG:
            return 304, {'ETag': self.ETAG}, b'', url
        body = (f'<a href="{self.ARTICLE}">'
                'Alloovium raises $500,000 seed round</a>').encode()
        return (200, {'Content-Type': 'text/html', 'ETag': self.ETAG,
                      'Last-Modified': self.LAST_MODIFIED}, body, url)


class AlwaysNotModifiedTransport:
    """Answers 304 even to unconditional requests (a broken server)."""

    def request(self, url, allowed_host=None, **kwargs):
        return 304, {}, b'', url


class NewsRevalidationTests(unittest.TestCase):
    """Issue #77: news listings revalidate with the HTTP validators
    the sampler recorded, instead of re-downloading unchanged pages
    and re-fetching the articles they name on every run."""

    def run_news(self, transport, source_state=None):
        args = types.SimpleNamespace(only=[], limit=0, follow=2)
        return crawl.crawl_startup_news(
            TRADE_REGISTRY, args, transport, startups=TRACKED,
            source_state=source_state)

    def stored_state(self):
        return {'version': 1, 'sources': {RevalidatingTransport.LISTING: {
            'etag': RevalidatingTransport.ETAG,
            'last_modified': RevalidatingTransport.LAST_MODIFIED}}}

    def test_unchanged_listing_is_revalidated_not_refetched(self):
        transport = RevalidatingTransport()
        out = self.run_news(transport, source_state=self.stored_state())
        # One conditional request carrying both stored validators, and
        # no article fetch at all: the unchanged listing's articles
        # were extracted and queued by the run that recorded them.
        self.assertEqual(transport.calls, [(
            RevalidatingTransport.LISTING,
            {'validators': {'etag': RevalidatingTransport.ETAG,
                            'last_modified':
                                RevalidatingTransport.LAST_MODIFIED}})])
        self.assertEqual(out['candidates'], [])
        page = out['results'][0]['pages'][0]
        self.assertEqual(page['status'], 'ok')
        self.assertEqual(page['http_status'], 304)
        self.assertTrue(page['not_modified'])
        coverage = {row['source']: row for row in out['coverage']['sources']}
        self.assertEqual(coverage['Startup Daily']['status'], 'ok')

    def test_first_run_records_validators_and_the_state_loop_closes(self):
        transport = RevalidatingTransport()
        out = self.run_news(transport)
        # No state on record: the listing is fetched unconditionally
        # (no validators kwarg) and its article is followed as before.
        self.assertEqual(transport.calls[0],
                         (RevalidatingTransport.LISTING, {}))
        self.assertEqual([url for url, _ in transport.calls],
                         [RevalidatingTransport.LISTING,
                          RevalidatingTransport.ARTICLE])
        self.assertEqual(len(out['candidates']), 1)
        page = out['results'][0]['pages'][0]
        self.assertEqual(page['http_status'], 200)
        self.assertEqual(page['etag'], RevalidatingTransport.ETAG)
        self.assertEqual(page['last_modified'],
                         RevalidatingTransport.LAST_MODIFIED)
        # The sampler folds the run into state keyed by the seed URL —
        # the write side that makes the next run's revalidation possible.
        state = {'version': 1, 'sources': {}}
        sampling.record_run_outcomes(state, out['results'], out['candidates'])
        record = state['sources'][RevalidatingTransport.LISTING]
        self.assertEqual(record['etag'], RevalidatingTransport.ETAG)
        self.assertEqual(record['last_modified'],
                         RevalidatingTransport.LAST_MODIFIED)
        # Second run with that state: one conditional request, and the
        # sampler records it as a zero-change success, not a failure.
        transport2 = RevalidatingTransport()
        out2 = self.run_news(transport2, source_state=state)
        self.assertEqual(len(transport2.calls), 1)
        self.assertEqual(out2['candidates'], [])
        sampling.record_run_outcomes(state, out2['results'],
                                     out2['candidates'])
        record = state['sources'][RevalidatingTransport.LISTING]
        self.assertEqual(record['last_status'], 304)
        self.assertEqual(record['consecutive_failures'], 0)
        self.assertEqual(record['new_changed_rows_last_run'], 0)
        self.assertEqual(record['etag'], RevalidatingTransport.ETAG)

    def test_304_without_validators_is_still_an_error(self):
        # A 304 the crawl never asked for is a server error, not a
        # not-modified page: there are no stored validators it could
        # be answering, and no body exists to extract.
        out = self.run_news(AlwaysNotModifiedTransport())
        page = out['results'][0]['pages'][0]
        self.assertEqual(page['status'], 'skipped')
        self.assertIn('HTTP 304', page['reason'])
        self.assertEqual(out['candidates'], [])


class SixsenseSeriesCDatelineTests(unittest.TestCase):
    home = 'https://6sense.com/news'
    url = home + '/account-based-sales-and-marketing-software-leader-6sense-closes-40-million-funding-round'
    # Reduced excerpt from the public issuer page, NOT downloaded HTML.
    body = 'SAN FRANCISCO – January 15, 2020 – 6sense today announced $40 million in Series C funding from Insight Partners.'

    def packet(self, wrapper='2020-01-13'):
        entry = {'id': '6sense-news', 'name': '6sense', 'url': self.home}
        listing = dict(url=self.home, final_url=self.home, status='ok', http_status=200)
        article = dict(url=self.url, final_url=self.url, status='ok', http_status=200,
                       article_markup={'canonical_hint': self.url, 'date_evidence':
                                       [{'value': wrapper}] if wrapper else []},
                       evidence=crawl.extract_evidence(['Book a demo', self.body], self.url))
        return entry, {'6sense': ('6sense', '6sense.com')}, listing, article

    def test_conflicting_document_dates_are_held_not_replaced(self):
        hint = crawl.issuer_news_publication_hint
        self.assertEqual(hint(*self.packet()), ('', 'conflict'))
        self.assertEqual(hint(*self.packet('2020-01-15')), ('2020-01-15', 'reported'))
        self.assertEqual(hint(*self.packet(None)), ('', 'missing'))

    def test_exact_document_and_opening_required(self):
        for field in ('identity', 'registry', 'canonical', 'redirect', 'foreign excerpt',
                      'related event', 'recap quote', 'ambiguous text', 'not modified'):
            with self.subTest(field=field):
                entry, index, listing, article = self.packet()
                evidence = article['evidence']['funding_stage'][0]
                if field == 'identity': index['6sense'] = ('6sense', 'example.com')
                if field == 'registry': entry['id'] = 'other-news'
                if field == 'canonical': article['article_markup']['canonical_hint'] = self.home
                if field == 'redirect': listing['final_url'] += '/'
                if field == 'foreign excerpt': evidence['source'] = self.home
                if field == 'related event': evidence['text'] = evidence['text'].replace('Series C', 'Series D')
                if field == 'recap quote': evidence['text'] = 'In a 2021 recap: ' + evidence['text']
                if field == 'ambiguous text': evidence['text'] = evidence['text'].replace('January 15', 'January 16')
                if field == 'not modified': article['not_modified'] = True
                self.assertEqual(crawl.issuer_news_publication_hint(entry, index, listing, article),
                                 ('2020-01-13', 'reported'))
