// Provider claims are sourced; a listing does not establish startup eligibility.
// evidence: 'provider_listing' = the provider's own publication lists the
// partner; 'self_report' = only the partner's own publication asserts it.
const data={};
function add(names, relationship) {
  for (const name of names) (data[name] ??= []).push(Object.freeze(relationship));
}
add(['Founders Fund','Greylock','Index Ventures','Bessemer','Spark Capital','Bain Capital Ventures','8VC','Menlo Ventures','Lux Capital','Thrive Capital','USV','Paradigm','CRV','Madrona','Kaszek'], {provider:'Vercel',programme:'Vercel for Startups',relationship:'Listed startup partner',evidence:'provider_listing',source:'https://vercel.com/startups',checked:'2026-12-28'});
// Change detection, 2026-11-30: re-reading https://vercel.com/startups showed
// all 15 partners recorded above still listed, plus two new wordmarks —
// Matrix and Emergence Capital Partners. Matrix is already an Atlas partner,
// so its listing is recorded here with the re-check date. Emergence Capital
// Partners is the firm reviewed in the Atlas as "emcap" (emcap.com; aliases
// "Emergence Capital" / "Emergence"; its LinkedIn is
// emergence-capital-partners) — the earlier note that it was not yet an
// Atlas partner entity was a name-resolution miss, and its listing is
// recorded below with the same re-check date (wordmark still present on the
// page when re-read later on 2026-11-30). A third new wordmark ("GP") could
// not be attributed to a named firm from the page alone and is not recorded.
add(['Matrix'], {provider:'Vercel',programme:'Vercel for Startups',relationship:'Listed startup partner',evidence:'provider_listing',source:'https://vercel.com/startups',checked:'2026-12-28'});
add(['emcap'], {provider:'Vercel',programme:'Vercel for Startups',relationship:'Listed startup partner',evidence:'provider_listing',source:'https://vercel.com/startups',checked:'2026-12-28'});
// Change detection, 2026-12-01: re-reading https://vercel.com/startups showed
// the same 18 wordmarks as the 2026-11-30 read — the 15 partners in the first
// group above, Matrix, Emergence Capital Partners and the still-unattributed
// "GP" — with no additions and no removals, so every Vercel relation recorded
// from that page is re-stamped with the 2026-12-01 re-check date (the first
// group's stamp had stayed at its original 2026-11-12 recording date through
// the 2026-11-30 re-check; it now moves too). "GP" remains unattributed from
// the page alone and is still not recorded.
// Change detection, 2026-12-28: re-reading https://vercel.com/startups showed
// the same 18 wordmarks again — no additions, no removals — and the programme
// offer text still reads up to $30,000 in Flexible Commitment Amount, so every
// Vercel relation recorded from that page is re-stamped 2026-12-28. "GP"
// remains unattributed from the page alone and is still not recorded.
// Change detection, 2026-11-30: re-reading https://aws.amazon.com/startups/credits/
// showed all three partners recorded below still named in the page text as
// examples of the AWS Activate Provider network ("Andreessen Horowitz, Brex,
// Carta, Greylock Partners, Sequoia, and Y Combinator"), so their listing is
// re-stamped with the re-check date. Brex, Carta and Y Combinator are named on
// the same page but already carry their own sourced AWS relations below, so
// no duplicate relation is recorded for them here; NVIDIA appears on the
// credits page only as a logo. The featured-provider landing page recorded
// below (startups.aws.com/lp/aws-activate-provider) no longer names any
// featured provider in its static text, so those five relations could NOT be
// re-verified against their recorded source on 2026-11-30 and keep their
// 2026-11-12 stamp.
add(['a16z','Greylock','Sequoia Capital'], {provider:'AWS',programme:'AWS Activate',relationship:'Listed Activate Provider',evidence:'provider_listing',source:'https://aws.amazon.com/startups/credits/',checked:'2026-12-28'});
// Change detection, 2026-12-01: re-reading https://aws.amazon.com/startups/credits/
// showed the same Activate Provider example text ("Andreessen Horowitz, Brex,
// Carta, Greylock Partners, Sequoia, and Y Combinator"), so the three
// relations recorded from that page are re-stamped 2026-12-01. The
// featured-provider landing page below was re-read the same day and still
// names no featured provider in its static text, so those five relations
// again could NOT be re-verified against their recorded source and keep
// their 2026-11-12 stamp.
// Change detection, 2026-12-28: re-reading https://aws.amazon.com/startups/credits/
// showed the same Activate Provider example text and the same five logos
// (Andreessen Horowitz, Sequoia, Greylock, NVIDIA, Y Combinator), so the
// three relations recorded from that page are re-stamped 2026-12-28. The
// featured-provider landing page below was re-read the same day: its static
// fetch now exposes logo images for NVIDIA, Carta and Y Combinator (plus
// Andreessen Horowitz, which is not in the featured set), so those three
// featured relations are re-verified against their recorded source and
// re-stamped 2026-12-28. No Accel or Brex logo appears in the fetch, so
// those two relations still could NOT be re-verified and keep their
// 2026-11-12 stamp.
// AWS identifies these organisations as featured Activate Providers.
add(['NVIDIA','Carta','Y Combinator'], {provider:'AWS',programme:'AWS Activate',relationship:'Featured Activate Provider',evidence:'provider_listing',source:'https://startups.aws.com/lp/aws-activate-provider',checked:'2026-12-28'});
add(['Accel','Brex'], {provider:'AWS',programme:'AWS Activate',relationship:'Featured Activate Provider',evidence:'provider_listing',source:'https://startups.aws.com/lp/aws-activate-provider',checked:'2026-11-12'});
// The firm itself reports membership; Microsoft does not publish its network roster.
// Change detection, 2026-11-30: re-reading the firm's announcement showed it
// still live and still asserting acceptance into the Microsoft for Startups
// Investor Network, so the self-report is re-stamped with the re-check date.
// Microsoft's own benefits page (learn.microsoft.com/en-us/startups/
// standard-benefits/unlock-more-benefits, re-read the same day) confirms the
// Investor Network exists and that startups backed by a network partner may
// unlock expanded benefits, but it names no network members — so this
// relation stays self_reported, NOT provider_confirmed.
add(['Henson Venture Partners'], {provider:'Microsoft',programme:'Microsoft for Startups Investor Network',relationship:'Self-reported investor network member',evidence:'self_report',source:'https://www.henson.vc/post/big-news-henson-venture-partners-joins-the-microsoft-for-startups-investor-network',checked:'2026-11-30'});
// Microsoft network ingestion, 2026-12-01: four more firms' own publications
// assert Investor Network membership, verified live on 2026-12-01 — Tenity's
// newsroom article (19 Aug 2025), Arvo Venture Capital's homepage announcement
// (17 Dec 2025), Maxis's newsroom article (21 Sep 2025; the İşbank Group fund
// manager at maxisgs.com, not the Malaysian telco) and LEAP Investment's
// Instagram announcement (18 May 2026; the Ankara firm at leapinvestment.co,
// not the Saudi tech event). Each was reviewed in as a partner on the strength
// of its own announcement, so all four relations stay self_report — Microsoft
// publishes no roster. Norrsken is deliberately NOT recorded: no Norrsken
// publication asserting membership was found, only a Microsoft social-
// entrepreneurship alliances page, which is not the firm's own self-report.
add(['Tenity'], {provider:'Microsoft',programme:'Microsoft for Startups Investor Network',relationship:'Self-reported investor network member',evidence:'self_report',source:'https://www.tenity.com/tenity-collaborates-with-microsoft/',checked:'2026-12-01'});
add(['Arvo Venture Capital'], {provider:'Microsoft',programme:'Microsoft for Startups Investor Network',relationship:'Self-reported investor network member',evidence:'self_report',source:'https://www.arvo.vc/',checked:'2026-12-01'});
add(['Maxis'], {provider:'Microsoft',programme:'Microsoft for Startups Investor Network',relationship:'Self-reported investor network member',evidence:'self_report',source:'https://www.maxisgs.com/en/news/we-are-pleased-to-announce-that-maxis-has-joined-the-microsoft-for-startups-investor-network',checked:'2026-12-01'});
add(['LEAP Investment'], {provider:'Microsoft',programme:'Microsoft for Startups Investor Network',relationship:'Self-reported investor network member',evidence:'self_report',source:'https://www.instagram.com/p/DYe0tj-DF90/',checked:'2026-12-01'});
// Change detection, 2026-12-28: Microsoft's benefits page (learn.microsoft.com/
// en-us/startups/standard-benefits/unlock-more-benefits) was re-read and still
// confirms the Investor Network exists — startups backed by a network partner
// may unlock up to $150,000 in total Startup credits plus Azure Standard
// Support — and still names no network members. The five Microsoft relations
// above rest on the firms' own publications, which were not re-read this
// pass, so their stamps do not move.
// The funding award describes programme support, not a cloud-credit entitlement.
add(['Boab AI','Boson Ventures','Cicada Innovations','CoLabs Australia','HEX','Illume Ventures','Jumpstart Studio','MedTech Actuator','RMIT DiscoveryHUB'], {provider:'LaunchVic',programme:'Victorian AI and deeptech pre-accelerators',relationship:'Funded programme recipient',evidence:'provider_listing',country:'Australia',source:'https://djsir.vic.gov.au/news-and-articles/victoria-backs-the-next-generation-of-ai-and-deeptech-startups',checked:'2026-12-01'});
// Names transcribed from three user-supplied screenshots. The owner identified the
// dropdown as Vercel; it has no visible provider URL or current-status evidence.
const screenshotNames=["Accel","Accel Community","Acrew","Afore","AGI House","AI Grant","AIR","Airtree","Alif","Alliance","Alumni Ventures","Amity","Amplify Partners","Antler","Animo","Ardent Ventures","a16z","B Capital","Bain Capital Ventures","Balderton","basecase","Bessemer","Berkeley SkyDeck","BetterFutureLabs","Blackbird Ventures","Boost VC","Boost Capital Partners","Boxgroup","BTV","Bufficorn Ventures","Caffeinated Capital","Canonical","Cardinal Ventures","Carthona","Category VC","Cold Start","Charge","Cherry VC","Craft Ventures","CRV","Coinbase Ventures","Cygnus","Concept VC","Dawn Capital","Denver Ventures","Denarii Labs","Designer Fund","dlab","Dormroom Fund","Draper","Elad Gil","Electric Capital","Embed","Emblem VC","emcap","Entrepreneur First","Everyday Intelligence","EWOR","F Prime","FirstMark","firstminute capital","Fika","Flex Capital","Flybridge","Floodgate","Focal","Footwork","Forerunner","Foundation","Founders Factory","Founders Fund","Founders Inc","Fractal","Frontier","Galvanizer","Garage VC","General Catalyst","Genesis Accelerator","Google Ventures","The GP","Greylock","Ground Up","Hashed","Haatch","Haystack","Hexa","HOF","Humans in the Loop","Hustle Fund","Hetz VC","IBUP","Icebreaker VC","ICONIQ","imec","Index Ventures","Inspired Capital","IVP","Kaszek","Kleiner Perkins","Khosla","Latitud","Lerer Hippeau","Lightspeed","Liminal Venture Studio","Long Journey Ventures","Lux Capital","Madrona","Matrix","MARU","Menlo Ventures","Mento","MetaProp","Moxxie","Mucker","M12","Neo","Notable Capital","Newtopia","ODF","Offline","Operator Collective","Outward VC","Pantera","PAA","Paradigm","Paralect Venture Studio","Partech","Pear","Perceptive Ventures","Primary","Prod","Product Hunt","Platanus","Rackhouse","Reach Capital","Resolute","Residency (Monad)","Residency VC","Scribble","Sequoia Capital","Seedcamp","Side Stage Ventures","Slow","Soma Capital","Sound Ventures","South Park Commons","Spark Capital","Square Peg","Station F","Startmate","Startout","StartX","Stanford CS","Sunflower","Susa Ventures","Sutter Hill Ventures","SV Angel","The Embassy","The House Fund","Thrive Capital","TNT","Topology","TQ Ventures","True Ventures","Type Capital","Uncork","Unshackled","Unusual Ventures","USV","Upwest","Variant","V Connect","Velocity","Vercel AI Accelerator","Vercel Ventures","Valor Capital","Wing VC","Y Combinator Bookface","Z Fellows","17Sigma","8VC","776","645 Ventures"];
add(screenshotNames, {provider:'Vercel',programme:'Vercel partner dropdown',relationship:'User-supplied screenshot · current status unverified',source:null,checked:'2026-11-11'});
export const partnerRelationships=Object.freeze(data);
