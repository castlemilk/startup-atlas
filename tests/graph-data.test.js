import { indexCompanies } from '../web/atlas-exploration.js';
import { startupSourceCoverage } from '../backend/hosted/src/coverage.mjs';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import assert from 'node:assert/strict';
import { entityDetails, fundingParticipantRows, fundingTimelineArticles, neighborhood, rankSearchResults, searchSnapshot, searchTier, slug, teamPersonId, verificationLabel } from '../web/graph-model.js';
import { partnerRelationships } from '../web/relationships.js';
import { companyFigure, comparableEvent } from '../web/treemap-model.js';

test('Quantum Brilliance retains one participant-announced 2023 pre-Series A between Seed and Series A', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const {rounds} = entityDetails(graph, 'startup:quantum-brilliance');
  assert.deepEqual(rounds.map(r => [r.id, r.stage, r.announced_on, r.amount, r.currency]), [
    ['quantum-brilliance-2021-seed', 'Seed', '2021-08-25', 9.7e6, 'USD'],
    ['quantum-brilliance-2023-funding', 'Pre-Series A', '2023-02-15', 18e6, 'USD'],
    ['quantum-brilliance-2025-series-a', 'Series A', '2025-01-15', 20e6, 'USD'],
    ['quantum-brilliance-2026-nrfc-follow-on', 'Funding round (stage not stated)', '2026-10-23', 10e6, 'AUD'],
  ]);
  const round = rounds[1];
  assert.equal(round.source, 'https://www.investible.com/blog/investible-quantum-brilliance-18m-pre-series-a');
  assert.equal(round.stage_normalised, 'Pre-Series A');
  assert.equal(round.event_on, undefined);
  assert.equal(round.lead_investor, 'Breakthrough Victoria');
  assert.deepEqual(round.participants, [
    'Investible', 'Main Sequence', 'Ultratech Capital Partners', 'MA Financial',
    'Jelix Ventures', 'Rampersand', 'CM Equity',
  ]);
});

test('round profile keeps reviewed names even without a graph identity', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const round = entityDetails(graph, 'startup:advanced-navigation').rounds.find(r => r.id === 'advanced-navigation-2019-series-a');
  assert.deepEqual(fundingParticipantRows(round), [
    {name: 'Main Sequence', role: 'lead'},
    {name: 'Brick & Mortar Ventures', role: 'participant'},
    {name: 'In-Q-Tel', role: 'participant'},
  ]);
});

test('round profile supports co-leads and preserves explicit record evidence without invented links', () => {
  const typed = {name: 'Lead Fund', entity_id: 'partner:lead-fund', role: 'lead', source: 'https://example.com/filing'};
  assert.deepEqual(fundingParticipantRows({
    lead_investor: 'Lead Fund',
    lead_investors: [' lead fund ', 'Co-Lead', ''],
    participants: [typed, 'LEAD FUND', ' Other Fund ', '', null, {not_a_name: true}],
  }), [typed, {name: 'Co-Lead', role: 'lead'}, {name: 'Other Fund', role: 'participant'}]);
  assert.deepEqual(fundingParticipantRows({participants: [null, ' ']}), []);
});

test('funding timeline keeps reviewed evidence and hides duplicate round links', () => {
  const source = 'https://example.com/closed-offer';
  const legacy = { url: source, kind: 'funding announcement' };
  const fallback = { url: source, kind: 'funding source' };
  const reviewed = { url: source, kind: 'equity crowdfunding close record' };
  const separate = { url: 'https://example.com/another-announcement', kind: 'funding announcement' };
  const insecure = { url: 'http://example.com/http', kind: 'news' };
  assert.deepEqual(fundingTimelineArticles([legacy, fallback, reviewed, separate, insecure], [{source}]), [reviewed, separate]);
});

test('coverage counts distinct source documents for each type of startup evidence',()=>{
  const coverage=startupSourceCoverage({
    entities:[
      {id:'startup:one',kind:'startup',source:'https://company.example/about#overview',profile_facts:[
        {label:'Founded',value:'2014',source:'https://company.example/about#history'},
        {label:'Office',value:'Melbourne',source:'https://company.example/office'},
        {label:'Sector',value:'',source:'https://company.example/news'},
      ]},
      {id:'startup:two',kind:'startup',source:'http://company.example/'},
      {id:'person:one',kind:'person'},
      {id:'person:two',kind:'person'},
      {id:'partner:one',kind:'partner'},
    ],
    edges:[
      {from:'person:one',to:'startup:one',kind:'founded',source:'https://company.example/team'},
      {from:'person:two',to:'startup:one',kind:'founded',source:'https://company.example/team'},
      {from:'person:two',to:'startup:one',kind:'team_member',source:'https://company.example/new-hire'},
      {from:'partner:one',to:'startup:one',kind:'founded',source:'https://partner.example/'},
    ],
    funding_rounds:[
      {startup_id:'startup:one',source:'https://company.example/round'},
      {startup_id:'startup:one',source:'https://company.example/round#details'},
      {startup_id:'startup:one',source:''},
    ],
  });
  assert.deepEqual([...coverage],[['startup:one',{profile:2,founders:1,funding:1}],['startup:two',{profile:0,founders:0,funding:0}]]);
});

test('generated graph keeps startup, founder and historical funding evidence connected',async()=>{
  const graph=JSON.parse(await readFile(new URL('../data/graph.json',import.meta.url),'utf8'));
  const nodes=new Map(graph.entities.map(x=>[x.id,x]));
  assert.equal(nodes.get('startup:canva').name,'Canva');
  assert.ok(graph.edges.some(x=>x.from==='person:melanie-perkins'&&x.to==='startup:canva'&&x.source.startsWith('https://')));
  assert.ok(graph.edges.some(x=>x.from==='partner:airtree'&&x.to==='startup:canva'&&x.source.startsWith('https://')));
  assert.ok(graph.edges.some(x=>x.from==='provider:startmate'&&x.to==='programme:startmate'&&x.kind==='offers'));
  assert.ok(graph.edges.some(x=>x.from==='person:elicia-mcdonald'&&x.to==='partner:airtree'&&x.kind==='team_member'));
  assert.ok(entityDetails(graph,'person:melanie-perkins').related.some(x=>x.id==='startup:canva'));
  assert.ok(entityDetails(graph,'person:melanie-perkins').related.some(x=>x.id==='startup:fusion-books'));
  assert.ok(searchSnapshot(graph,'Melanie Perkins').some(x=>x.id==='person:melanie-perkins'));
  const view=neighborhood(graph,'startup:canva',{depth:1});
  assert.ok(view.nodes.some(x=>x.id==='person:melanie-perkins'));
  assert.ok(view.nodes.some(x=>x.id==='partner:airtree'));
  assert.ok(neighborhood(graph,'startup:canva',{depth:2}).nodes.some(x=>x.id==='startup:fusion-books'));
  assert.ok(neighborhood(graph,'startup:canva',{depth:2,limit:13}).nodes.some(x=>x.id==='startup:fusion-books'));
  assert.ok(view.edges.every(x=>view.nodes.some(n=>n.id===x.from)&&view.nodes.some(n=>n.id===x.to)));
  assert.ok(!neighborhood(graph,'startup:canva',{kinds:['partner']}).nodes.some(x=>x.kind==='person'));
  assert.throws(()=>neighborhood(graph,'person:missing'),/not found/);
  const round=graph.funding_rounds.find(x=>x.id==='airwallex-2025-series-f');
  assert.equal(round.amount,300000000);assert.equal(round.currency,'USD');assert.match(round.note,/secondary/i);
  const seriesH=graph.funding_rounds.find(x=>x.id==='airwallex-2026-series-h');
  assert.equal(seriesH.amount,320000000);assert.equal(seriesH.valuation,11000000000);assert.equal(seriesH.currency,'USD');
  for(const edge of graph.edges){assert.ok(nodes.has(edge.from)&&nodes.has(edge.to));assert.match(edge.source,/^https:\/\//);}
});

test('reviewed accelerator cohort connects partner, startup and founders with evidence',async()=>{
  const graph=JSON.parse(await readFile(new URL('../data/graph.json',import.meta.url),'utf8'));
  const cohort='https://www.startmate.com/writing/meet-our-summer26-accelerator-cohort';
  const partner=entityDetails(graph,'partner:startmate');
  assert.ok(partner.edges.some(edge=>edge.to==='startup:deeligence'&&edge.source===cohort&&edge.description.includes('cohort')));
  const founder=entityDetails(graph,'person:elena-tsalanidis');
  assert.ok(founder.edges.some(edge=>edge.to==='startup:deeligence'&&edge.kind==='founded'&&edge.source==='https://www.deeligence.com/about'));
  assert.ok(searchSnapshot(graph,'Elena Tsalanidis').some(entity=>entity.id==='startup:deeligence'));
  // Limit headroom: Startmate's depth-2 neighbourhood grows with every
  // reviewed accelerator/seed edge (Edrolo 2013 pushed Elena past 80).
  assert.ok(neighborhood(graph,'partner:startmate',{depth:2,limit:160}).nodes.some(entity=>entity.id==='person:elena-tsalanidis'));
  const deeligenceRounds=graph.funding_rounds.filter(round=>round.startup_id==='startup:deeligence');
  assert.equal(deeligenceRounds.some(round=>round.source===cohort),false);
  assert.ok(deeligenceRounds.some(round=>round.id==='deeligence-2024-funding'&&round.source==='https://launchvic.org/case-studies/the-legaltech-startup-revolutionising-due-diligence-with-ai/'));
  // The 2024 round's uncertainty is preserved: no amount or currency was
  // ever sourced for it, and the cohort listing itself is not a round
  // source. The cohort membership does, however, convert under #534 to
  // a separate Accelerator round carrying Startmate's published
  // standard-deal terms, sourced from the deal table — not the listing.
  const deeligence2024=deeligenceRounds.find(round=>round.id==='deeligence-2024-funding');
  assert.ok(!Object.hasOwn(deeligence2024,'currency')&&!Object.hasOwn(deeligence2024,'amount'));
  const deeligenceAccelerator=deeligenceRounds.find(round=>round.id==='deeligence-2026-startmate-accelerator');
  assert.ok(deeligenceAccelerator&&deeligenceAccelerator.amount===120000&&deeligenceAccelerator.currency==='AUD'&&deeligenceAccelerator.lead_investor==='Startmate'&&deeligenceAccelerator.source==='https://www.startmate.com/writing/startmate-accelerator-investment-terms-101');
  const flowgoFounders=entityDetails(graph,'startup:flowgo').edges.filter(edge=>edge.kind==='founded');
  assert.deepEqual(flowgoFounders.map(edge=>edge.from).sort(),['person:anthony-see','person:jason-hor']);
  assert.ok(flowgoFounders.every(edge=>edge.source==='https://www.startmate.com/writing/a-500-order-starts-as-a-whatsapp-message-flowgo-handles-the-rest'));
  assert.ok(!flowgoFounders.some(edge=>edge.from==='person:jason-cai'));
  assert.ok(searchSnapshot(graph,'Jason Hor').some(entity=>entity.id==='startup:flowgo'));
  assert.ok(entityDetails(graph,'startup:zabidou').edges.some(edge=>edge.from==='person:cibby-pulikkaseril'&&edge.kind==='founded'));
  assert.equal(entityDetails(graph,'startup:zabidou').edges.some(edge=>edge.from==='person:nathan-kirchner'&&edge.kind==='founded'),false);
});

test('Cuttable seed history separates the initial round and extension from the combined total', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const profile = entityDetails(graph, 'startup:cuttable');
  const original = 'https://www.squarepeg.vc/blog/investment-notes-cuttable-au-5-5m-seed';
  const extension = 'https://www.linkedin.com/posts/cuttable_cuttable-test-faster-grow-faster-activity-7360467697383469056-464t';
  assert.deepEqual(profile.rounds.filter(r => [original, extension].includes(r.source))
    .map(({id, stage, amount, currency, announced_on, source}) => [id, stage, amount, currency, announced_on, source]), [
    ['cuttable-2024-seed', 'Seed', 5500000, 'AUD', '2024-07-23', original],
    ['cuttable-2025-seed-extension', 'Seed extension', 4500000, 'AUD', '2025-08-11', extension],
  ]);
  assert.ok(!profile.rounds.some(r => r.announced_on === '2025-08-11' && r.amount === 10000000 && r.currency === 'AUD'));
  assert.ok(profile.articles.some(a => a.url === 'https://rampersand.substack.com/p/investment-notes-cuttable'));
  assert.ok(profile.articles.some(a => a.url === 'https://www.marketing-interactive.com/cuttable-raises-10m-to-launch-ai-driven-creative-platform-for-ecommerce-brands'));
});

test('Airwallex Series D has three distinct source-backed tranches, not cumulative totals', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const rounds = graph.funding_rounds.filter(r => r.startup_id === 'startup:airwallex');
  const seriesD = rounds.filter(r => r.stage_normalised === 'Series D').sort((a, b) => a.announced_on.localeCompare(b.announced_on));
  const newsroom = 'https://www.airwallex.com/global/newsroom/';
  assert.deepEqual(seriesD.map(r => [r.announced_on, r.amount, r.currency, r.stage, r.source]), [
    ['2020-04-16', 160000000, 'USD', 'Series D', newsroom + 'airwallex-closes-usd160m-in-record-fundraising-round-to-date'],
    ['2020-09-29', 40000000, 'USD', 'Series D extension', newsroom + 'airwallexs-extended-series-d-fundraising-brings-total-round-to-usd200m'],
    ['2021-03-24', 100000000, 'USD', 'Series D extension', newsroom + 'airwallexs-latest-capital-puts-valuation-at-usd-2-6-billion'],
  ]);
  assert.equal(seriesD.reduce((sum, round) => sum + round.amount, 0), 300000000);
  assert.equal(seriesD[2].lead_investor, 'Greenoaks');
  assert.equal(rounds.find(r => r.id === 'airwallex-2025-series-f').amount, 300000000);
});

test('Airwallex distinguishes two same-sized Series E extensions and their valuations', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const rounds = graph.funding_rounds.filter(r => r.startup_id === 'startup:airwallex');
  const seriesE = rounds.filter(r => r.stage_normalised === 'Series E')
    .sort((a, b) => a.announced_on.localeCompare(b.announced_on));
  assert.deepEqual(seriesE.map(r => [r.announced_on, r.amount, r.currency, r.valuation, r.valuation_currency]), [
    ['2021-09-20', 200000000, 'USD', 4000000000, 'USD'],
    ['2021-11-18', 100000000, 'USD', 5500000000, 'USD'],
    ['2022-10-11', 100000000, 'USD', 5600000000, 'USD'],
  ]);
  assert.equal(new Set(seriesE.map(r => r.source)).size, 3);
  assert.ok(seriesE.every(r => r.source.startsWith('https://www.airwallex.com/global/newsroom/')));
  assert.equal(seriesE[1].lead_investor, 'Lone Pine Capital');
  assert.equal(seriesE[2].lead_investor, undefined);
  assert.ok(seriesE[2].participants.includes('Square Peg'));
  assert.equal(rounds.filter(r => r.stage_normalised === 'Series D').length, 3);
});

test('Forerunner Ventures resolves to the canonical Series A lead for Andromeda Robotics', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const roundId = 'andromeda-2025-09-aud-series-a';
  const node = graph.entities.find(x => x.id === 'partner:forerunner');
  assert.ok(node.aliases.includes('Forerunner Ventures'));
  assert.ok(!graph.entities.some(x => x.id === 'partner:forerunner-ventures'));
  const round = graph.funding_rounds.find(x => x.id === roundId);
  assert.equal(round.lead_investor, 'Forerunner Ventures');
  const lead = graph.edges.filter(x => x.kind === 'led_round' && x.round_id === roundId);
  assert.deepEqual(lead.map(x => [x.from, x.to, x.source]), [
    ['partner:forerunner', 'startup:andromeda-robotics', round.source],
  ]);
});

test('reviewed Salesforce Ventures resolves only the explicitly sourced funding roles', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'partner:salesforce-ventures';
  const nodes = graph.entities.filter(node => node.id === id);
  assert.equal(nodes.length, 1);
  assert.equal(nodes[0].website, 'https://salesforceventures.com/');
  const related = graph.edges.filter(edge => edge.from === id && ['led_round', 'participated_in'].includes(edge.kind));
  const reviewedRoles = [
    ['airwallex-2020-series-d', 'startup:airwallex', 'participated_in'],
    ['airwallex-2021-series-e', 'startup:airwallex', 'participated_in'],
    ['airwallex-2022-series-e2', 'startup:airwallex', 'participated_in'],
    ['airwallex-2025-series-f', 'startup:airwallex', 'participated_in'],
    ['q-ctrl-2026-series-c', 'startup:q-ctrl', 'led_round'],
  ];
  for (const [id, startup, kind] of reviewedRoles) {
    const round = graph.funding_rounds.find(round => round.id === id);
    const matching = related.filter(edge => edge.round_id === id);
    assert.deepEqual(matching.map(edge => [edge.to, edge.kind, edge.source]), [[startup, kind, round.source]]);
  }
  assert.equal(related.some(edge => edge.round_id === 'airwallex-2021-series-e1'), false);
});

test('Airwallex Series H preserves the issuer roster without guessing participant identities', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'airwallex-2026-series-h';
  const event = graph.funding_rounds.find(r => r.id === id);
  assert.deepEqual([event.startup_id, event.announced_on, event.amount, event.currency, event.lead_investor],
    ['startup:airwallex', '2026-06-25', 320000000, 'USD', 'Addition']);
  assert.deepEqual(event.participants, [
    'Baillie Gifford', 'Hummingbird', 'QED Investors',
    'Accounts advised by T. Rowe Price Associates, Inc.', 'Hedosophia', 'Haun Ventures',
    'Washington University in St. Louis', 'Amex Ventures',
  ]);
  const linked = graph.edges.filter(e => e.round_id === id);
  assert.ok(linked.some(e => e.from === 'partner:baillie-gifford' && e.to === event.startup_id
    && e.kind === 'participated_in' && e.source === event.source));
  assert.ok(!linked.some(e => e.from === 'partner:baillie-gifford' && e.kind === 'led_round'));
  assert.ok(!linked.some(e => e.from === 'partner:t-rowe-price' && e.kind === 'participated_in'));
});

test('Airwallex Series C keeps the announced round separate from cumulative funding and valuation bounds', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const rounds = graph.funding_rounds.filter(r => r.startup_id === 'startup:airwallex');
  const seriesC = rounds.filter(r => r.stage_normalised === 'Series C');
  assert.equal(seriesC.length, 1);
  const [round] = seriesC;
  assert.deepEqual([round.id, round.announced_on, round.amount, round.currency, round.lead_investor], [
    'airwallex-2019-series-c', '2019-03-26', 100000000, 'USD', 'DST Global',
  ]);
  assert.equal(round.source, 'https://www.airwallex.com/global/newsroom/airwallex-unicorn-series-C-DST-100m');
  assert.equal(Object.hasOwn(round, 'valuation'), false);
  assert.match(round.note, /valuation over US\$1 billion/);
  assert.ok(graph.edges.some(e => e.round_id === round.id && e.from === 'partner:square-peg' && e.kind === 'participated_in'));
  assert.equal(rounds.filter(r => r.stage_normalised === 'Series D').length, 3);
});

test('Airwallex keeps its four early raises distinct and does not date historical mentions as announcements', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const rounds = graph.funding_rounds.filter(r => r.startup_id === 'startup:airwallex');
  const early = rounds.filter(r => /^(Pre-Series A|Series A\+?|Series B)$/.test(r.stage));
  assert.deepEqual(early.map(r => [r.id, r.stage, r.announced_on ?? null, r.amount, r.currency]).sort(), [
    ['airwallex-2016-pre-series-a', 'Pre-Series A', '2016-07-05', 3000000, 'USD'],
    ['airwallex-2017-series-a', 'Series A', null, 13000000, 'USD'],
    ['airwallex-2017-series-a-plus', 'Series A+', '2017-12-13', 6000000, 'USD'],
    ['airwallex-2018-series-b', 'Series B', '2018-07-03', 80000000, 'USD'],
  ]);
  const [preA, a, aPlus, b] = ['airwallex-2016-pre-series-a', 'airwallex-2017-series-a', 'airwallex-2017-series-a-plus', 'airwallex-2018-series-b'].map(id => early.find(r => r.id === id));
  assert.equal(preA.stage_normalised, 'Pre-Series A');
  assert.equal(aPlus.stage_normalised, 'Series A');
  assert.equal(preA.lead_investor, 'Gobi Partners');
  assert.deepEqual(a.participants, ['Tencent Holdings', 'Sequoia Capital China', 'Mastercard']);
  assert.deepEqual(b.participants, ['Tencent', 'Sequoia China', 'Hillhouse', 'Horizons Ventures', 'Central Capital Ventura', 'Square Peg Capital']);
  assert.equal(b.lead_investor ?? null, null);
  for (const round of [aPlus, b]) {
    assert.ok(graph.edges.some(e => e.round_id === round.id && e.from === 'partner:square-peg' && e.kind === 'participated_in'));
  }
  assert.ok(rounds.every(r => ![19000000, 22000000, 102000000].includes(r.amount)));
  assert.equal(rounds.find(r => r.id === 'airwallex-2019-series-c').amount, 100000000);
});

test('co-founder edges connect every founder pair of a startup (#527)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const nodes = new Map(graph.entities.map(x => [x.id, x]));
  const foundersByStartup = new Map();
  for (const edge of graph.edges) {
    if (edge.kind !== 'founded') continue;
    const list = foundersByStartup.get(edge.to) || [];
    list.push(edge.from);
    foundersByStartup.set(edge.to, list);
  }
  const expected = new Set();
  for (const [startupId, founders] of foundersByStartup) {
    const unique = [...new Set(founders)].sort();
    for (let i = 0; i < unique.length; i++)
      for (let j = i + 1; j < unique.length; j++)
        expected.add(`${unique[i]}|${unique[j]}|${startupId}`);
  }
  const actual = graph.edges.filter(edge => edge.kind === 'co_founder');
  assert.equal(actual.length, expected.size);
  for (const edge of actual) {
    assert.ok(expected.has(`${edge.from}|${edge.to}|${edge.startup_id}`), `unexpected co-founder edge ${edge.from} -> ${edge.to}`);
    assert.equal(nodes.get(edge.from).kind, 'person');
    assert.equal(nodes.get(edge.to).kind, 'person');
    assert.ok(edge.from < edge.to);
    assert.equal(edge.description, `Co-founder of ${nodes.get(edge.startup_id).name}`);
    assert.match(edge.source, /^https:\/\//);
    assert.equal(typeof edge.confidence, 'number');
    assert.ok(edge.confidence >= 0.5);
    assert.equal(edge.confidence_basis.inferred, false);
  }
  // The Canva trio is fully connected, and Perkins/Obrecht carry one edge
  // per shared startup (Canva and Fusion Books).
  assert.equal(actual.filter(edge => edge.startup_id === 'startup:canva').length, 3);
  assert.equal(actual.filter(edge => edge.from === 'person:cliff-obrecht' && edge.to === 'person:melanie-perkins').length, 2);
  // A person's view surfaces the co-founder as a relationship.
  assert.ok(entityDetails(graph, 'person:melanie-perkins').related.some(x => x.id === 'person:cliff-obrecht'));
});

test('founder blurbs are sourced, dated and carried onto person entities (#528)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const research = JSON.parse(await readFile(new URL('../data/startup-research.json', import.meta.url), 'utf8'));
  const people = new Map(graph.entities.filter(x => x.kind === 'person').map(x => [x.name, x]));
  let recorded = 0;
  for (const startup of research.startups) {
    for (const founder of startup.founders || []) {
      if (!founder.blurb) continue;
      recorded++;
      const { text, sources, verified_at } = founder.blurb;
      assert.ok(typeof text === 'string' && text.length > 0 && text.length <= 1000, `${founder.name} blurb text`);
      assert.ok(Array.isArray(sources) && sources.length >= 1 && sources.length <= 10, `${founder.name} blurb sources`);
      for (const source of sources) assert.match(source, /^https:\/\//);
      assert.match(verified_at, /^\d{4}-\d{2}-\d{2}$/);
      // The graph entity carries the reviewed blurb unchanged.
      assert.deepEqual(people.get(founder.name)?.blurb, founder.blurb, `${founder.name} blurb reaches the graph`);
    }
  }
  assert.ok(recorded >= 11, `expected the first enrichment tranche, found ${recorded}`);
  // The Alloovium founders Ben named are all enriched.
  for (const name of ['Cielo Nicolosi', 'Omar Elloumi', 'Zander Schweitzer'])
    assert.ok(people.get(name)?.blurb?.text.includes('Alloovium'), `${name} has an Alloovium blurb`);
  // No person outside the founder records carries a blurb in this slice.
  for (const person of people.values())
    if (person.blurb) assert.ok(person.id.startsWith('person:') && !person.id.includes('--'), `${person.id} blurb is on a canonical person`);
});

test('curated funding rounds reach the graph unchanged, with no phantom rounds (#529)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const research = JSON.parse(await readFile(new URL('../data/startup-research.json', import.meta.url), 'utf8'));
  // The fields a reviewer curates on a round. The graph builder carries a
  // research round verbatim (plus startup_id and derived fields such as
  // participants), so every curated value must survive generation exactly:
  // a published round that drops or zeroes the amount, moves the date or
  // loses the lead investor is the #529 failure mode, for any startup.
  const curatedFields = ['stage', 'announced_on', 'amount', 'currency', 'amount_text',
    'valuation', 'valuation_currency', 'lead_investor', 'lead_investors', 'source'];
  const graphRounds = new Map(graph.funding_rounds.map(round => [round.id, round]));
  let recorded = 0;
  for (const startup of research.startups) {
    const startupId = `startup:${slug(startup.name)}`;
    for (const round of startup.funding_rounds || []) {
      if ('superseded_by' in round) continue;
      recorded++;
      const published = graphRounds.get(round.id);
      assert.ok(published, `${startup.name} round ${round.id} is missing from the graph`);
      assert.equal(published.startup_id, startupId, `${round.id} is attached to the wrong startup`);
      for (const field of curatedFields) {
        if (field in round) assert.deepEqual(published[field], round[field],
          `${round.id} ${field} changed between the research record and the graph`);
      }
      graphRounds.delete(round.id);
    }
  }
  assert.ok(recorded > 0, 'expected curated funding rounds in the research data');
  // Anything left in the graph has no curated source record: a phantom round
  // (e.g. a second, cohort-derived $0 round shadowing the curated one).
  assert.deepEqual([...graphRounds.keys()], [], 'graph carries funding rounds with no research record');
  // The case Ben flagged: Alloovium's two accelerator rounds publish with
  // their sourced amounts and organisers named.
  const cohort = graph.funding_rounds.filter(round => round.id.endsWith('-2026-startmate-accelerator'));
  assert.equal(cohort.length, 19);
  for (const round of cohort) {
    assert.equal(round.amount, 120000, round.id);
    assert.equal(round.currency, 'AUD', round.id);
    assert.ok(!('valuation' in round) && !('valuation_currency' in round), round.id);
  }
  assert.ok(cohort.every(round => round.announced_on === '2026-02-17'));
  const figures = new Map(graph.funding_rounds.map(round => [round.id, round]));
  assert.deepEqual([figures.get('uipath-2021-series-f').amount, figures.get('uipath-2021-series-f').currency], [750e6, 'USD']);
  assert.deepEqual([figures.get('jigspace-2021-series-a').amount, figures.get('jigspace-2021-series-a').currency], [6e6, 'AUD']);
  const jigBridge = figures.get('jigspace-2023-bridge');
  const jigB = figures.get('jigspace-2024-funding-round');
  const jig = graph.entities.find(entity => entity.id === 'startup:jigspace');
  assert.equal(graph.funding_rounds.filter(round => round.startup_id === jig.id && comparableEvent(round, 'funding')).length, 3);
  assert.equal(companyFigure(graph, jig, 'funding', 'AUD').event.id, jigB.id);
  const hyperdrive = jig.profile_facts.find(fact => fact.key === 'hyperdrive-2018-safe');
  assert.equal(hyperdrive.source, 'https://moonshotspace.co/2018/10/mission-accomplished-hyperdrive-cohort-1/');
  assert.match(hyperdrive.value, /A\$75,000 SAFE/);
  assert.match(hyperdrive.value, /overlap with Rampersand’s 2018 backing are unverified/);
  const jigRounds = graph.funding_rounds.filter(round => round.startup_id === jig.id);
  assert.equal(jigRounds.length, 8);
  const jigEarly = figures.get('jigspace-2018-early-backing');
  assert.deepEqual([jigEarly.event_on, jigEarly.announced_on, jigEarly.amount, jigEarly.currency],
    ['2018', undefined, undefined, undefined]);
  assert.deepEqual(jigEarly.participants, ['Rampersand']);
  assert.ok(!jigBridge.lead_investor);
  assert.deepEqual([jigBridge.announced_on, jigBridge.amount, jigBridge.currency, jigBridge.stage_normalised],
    ['2023-04-06', 5.2e6, 'AUD', 'Bridge']);
  assert.deepEqual([jigB.announced_on, jigB.amount, jigB.currency, jigB.stage_normalised, jigB.lead_investor],
    ['2024-07-12', 13e6, 'AUD', 'Series B', 'Breakthrough Victoria']);
  assert.match(jigB.note, /separate A\$4\.4 million lead cheque/);
  assert.deepEqual([figures.get('wayve-2024-series-c').amount, figures.get('wayve-2024-series-c').currency], [1050e6, 'USD']);
  const wayveD = figures.get('wayve-2026-series-d');
  assert.deepEqual([wayveD.announced_on, wayveD.amount, wayveD.currency], ['2026-02-25', 1200e6, 'USD']);
  assert.deepEqual(wayveD.lead_investors, ['Eclipse', 'Balderton', 'SoftBank Vision Fund 2']);
  assert.equal(wayveD.source, 'https://wayve.ai/press/series-d/');
  assert.match(wayveD.note, /milestone-based Uber capital/);
  const extension = figures.get('wayve-2026-series-d-extension-20260415');
  assert.deepEqual([extension.announced_on, extension.amount, extension.currency], ['2026-04-15', undefined, undefined]);
  const revolutE = figures.get('revolut-2021-series-e');
  assert.deepEqual([revolutE.announced_on, revolutE.amount, revolutE.currency], ['2021-07-15', 800e6, 'USD']);
  assert.deepEqual(revolutE.lead_investors, ['SoftBank Vision Fund 2', 'Tiger Global Management']);
  assert.equal(revolutE.source, 'https://www.revolut.com/en-US/news/revolut_raises_800m_series_e_funding_from_softbank_vision_fund_2_and_tiger_global/');
  assert.ok(!revolutE.participants.includes('Seedcamp'));
  const history = id => graph.funding_rounds.filter(r => r.startup_id === id)
    .sort((a,b) => a.announced_on.localeCompare(b.announced_on))
    .map(r => [r.id, r.announced_on, r.amount, r.currency]);
  assert.deepEqual(history('startup:advanced-navigation'), [
    ['advanced-navigation-2019-series-a', '2019-11-26', 20e6, 'AUD'],
    ['advanced-navigation-2022-series-b', '2022-11-17', 108e6, 'AUD'],
    ['advanced-navigation-2026-series-c', '2026-03-18', 110e6, 'USD'],
  ]);
  const advancedA = figures.get('advanced-navigation-2019-series-a');
  assert.equal(advancedA.lead_investor, 'Main Sequence');
  assert.deepEqual(advancedA.participants, ['Brick & Mortar Ventures', 'In-Q-Tel']);
  assert.deepEqual(history('startup:askable'), [
    ['askable-2024-series-a', '2024-12-11', 22e6, 'AUD'],
  ]);
  assert.equal(figures.get('askable-2024-series-a').lead_investor, 'Airtree Ventures');
  const brighte = figures.get('brighte-2020-series-c');
  const brighteRounds = graph.funding_rounds.filter(r => r.startup_id === 'startup:brighte');
  assert.deepEqual(brighteRounds.map(r => [r.id, r.announced_on ?? r.event_on, r.amount, r.currency]), [
    ['brighte-2016-seed', '2016', undefined, undefined],
    ['brighte-2017-series-a', '2017-09-05', 4e6, 'AUD'],
    ['brighte-2018-series-b', '2018-05-31', 18.5e6, 'AUD'],
    ['brighte-2020-series-c', '2020-12-17', 100e6, 'AUD'],
  ]);
  const [brighteSeed, brighteA, brighteB] = brighteRounds;
  assert.equal(brighteSeed.event_on_source, brighteA.source);
  assert.equal(brighteSeed.announced_on, undefined);
  assert.equal(comparableEvent(brighteSeed, 'funding'), false);
  assert.equal(brighteA.lead_investor, 'Grok Ventures');
  assert.equal(brighteB.lead_investor, 'Airtree Ventures');
  assert.deepEqual(brighteB.participants, ['Grok Ventures', 'Skip Capital', 'Naomi Milgrom’s family office']);
  assert.ok([brighteA, brighteB].every(r => comparableEvent(r, 'funding')));
  assert.equal(brighte.lead_investor, 'Grok Ventures');
  assert.deepEqual(brighte.participants, ['Qualgro', 'Airtree Ventures', 'Skip Capital']);
  assert.match(figures.get('amber-electric-2019-seed').note, /September 2019/);
  assert.match(figures.get('amber-electric-2020-series-a').note, /2020 event/);
  const amberSeed = figures.get('amber-electric-2019-seed');
  const amberSeriesA = figures.get('amber-electric-2020-series-a');
  for (const round of [amberSeed, amberSeriesA]) {
    assert.equal(round.event_on_source, 'https://www.amber.com.au/about-us');
    assert.equal(round.announced_on, undefined);
    assert.equal(comparableEvent(round, 'funding'), false);
  }
  const amberGrant = graph.entities.find(entity => entity.id === 'startup:amber-electric')
    .profile_facts.find(fact => fact.key === 'arena-ev-charging-grant');
  assert.equal(amberGrant.source, 'https://arena.gov.au/assets/2026/11/ARENA-Annual-Report-2025-26.pdf#page=107');
  assert.match(amberGrant.value, /A\$3\.2 million.*A\$13\.6 million expansion.*same project.*A\$16\.8 million/);
  assert.match(amberGrant.value, /A\$16,752,017 committed and A\$996,656 provided/);
  assert.match(amberGrant.value, /not separate awards or equity funding/);
  const amber = graph.funding_rounds.filter(r => r.startup_id === 'startup:amber-electric')
    .map(r => [r.id, r.announced_on ?? r.event_on, r.amount, r.currency]);
  const amberAccelerator = figures.get('amber-electric-2018-startmate-accelerator');
  const amberExtension = figures.get('amber-electric-2022-series-b-extension');
  assert.deepEqual(amberAccelerator.participants, ['Startmate']);
  assert.match(amberExtension.amount_text, /13\.4 million/);
  assert.deepEqual(amberExtension.lead_investors, ['Commonwealth Bank of Australia', 'Square Peg']);
  for (const round of [amberAccelerator, amberExtension]) {
    assert.equal(round.announced_on, undefined);
    assert.equal(comparableEvent(round, 'funding'), false);
  }
  assert.deepEqual(amber, [
    ['amber-electric-2018-startmate-accelerator', '2018', undefined, undefined],
    ['amber-electric-2019-seed', '2019-09', 2.5e6, 'AUD'],
    ['amber-electric-2020-series-a', '2020', undefined, undefined],
    ['amber-electric-2021-series-b', '2021-05-25', 20e6, 'AUD'],
    ['amber-electric-2022-series-b-extension', '2022-10', undefined, undefined],
    ['amber-electric-2024-series-c', '2024-01-31', 29e6, 'AUD'],
    ['amber-electric-2025-international-investment', '2025-09-30', 10e6, 'AUD'],
    ['amber-electric-2025-series-d', '2025-06-04', 45e6, 'AUD'],
    ['amber-electric-2026-series-e', '2026-09-21', 49e6, 'EUR'],
  ]);
  assert.deepEqual(history('startup:blinq'), [
    ['blinq-2022-seed', '2022-05-17', 5e6, 'AUD'],
    ['blinq-2025-series-a', '2025-05-06', 25e6, 'USD'],
  ]);
  assert.deepEqual(history('startup:cactos'), [
    ['cactos-2022-equity-round', '2022-11-29', 2.5e6, 'EUR'],
    ['cactos-2025-equity-round', '2025-01-31', undefined, undefined],
    ['cactos-2026-expansion-round', '2026-06-25', 12.5e6, 'EUR'],
  ]);
  assert.equal(figures.get('cactos-2025-equity-round').amount_text, 'Over €7 million');

  const headline = graph.entities.find(entity => entity.id === 'startup:alloovium');
  assert.ok(headline && !headline.latest_value, 'A programme cap must not set the company headline');
  const alloovium = graph.funding_rounds.filter(round => round.startup_id === 'startup:alloovium');
  assert.deepEqual(alloovium.map(round => [round.id, round.amount, round.currency, round.announced_on, round.lead_investor]), [
    ['alloovium-2026-startmate-accelerator', 120000, 'AUD', '2026-02-17', 'Startmate'],
    ['alloovium-2026-y-combinator-accelerator', 500000, 'USD', '2026-06-05', 'Y Combinator'],
  ]);
});

test('search ranking policy orders exact, alias, prefix, name-term and context matches (#76)',()=>{
  const entities=[
    {id:'startup:context',kind:'startup',name:'Zebra Health',summary:'Backed by Airtree in 2024.'},
    {id:'partner:airtree-ventures',kind:'partner',name:'Airtree Ventures',aliases:['Airtree'],summary:'Venture capital.'},
    {id:'startup:air',kind:'startup',name:'Air',summary:'Workflow software.'},
    {id:'startup:airborne',kind:'startup',name:'Airborne Labs',summary:'Drones.'},
    {id:'person:air',kind:'person',name:'Air',summary:'Founder.'},
  ];
  const graph={entities,edges:[],funding_rounds:[],articles:[]};
  // Exact alias (tier 1) beats a connection/summary-only mention (tier 5),
  // and the fallback now finds alias matches at all (parity with SQLite).
  assert.equal(searchSnapshot(graph,'airtree')[0].id,'partner:airtree-ventures');
  assert.equal(searchTier(entities[1],'airtree'),1);
  assert.equal(searchTier(entities[0],'airtree'),5);
  // Exact name (tier 0) leads; within the tier startups precede people.
  assert.deepEqual(searchSnapshot(graph,'air').map(x=>x.id),
    ['startup:air','person:air','startup:airborne','partner:airtree-ventures','startup:context']);
  assert.equal(searchTier(entities[2],'air'),0);
  assert.equal(searchTier(entities[3],'air'),2);
  // Every term in the name (tier 3) beats a summary-only match (tier 5).
  assert.equal(searchTier({name:'Labs Airborne'},'airborne labs'),3);
  assert.equal(searchTier({name:'Other',aliases:['Airtree Ventures Fund']},'airtree'),4);
  // rankSearchResults is deterministic regardless of input order.
  const shuffled=[entities[4],entities[0],entities[3],entities[1],entities[2]];
  assert.deepEqual(rankSearchResults(shuffled,'air').map(x=>x.id),
    rankSearchResults(entities,'air').map(x=>x.id));
});

test('programme relationship edges carry freshness and confidence from their checked stamps (#71)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const nodes = new Map(graph.entities.map(x => [x.id, x]));
  // Rebuild the expected edges from the same source records the generator
  // consumes: every sourced relation for a partner present in the graph.
  const known = { AWS: 'Amazon Web Services' };
  const expected = new Map();
  for (const [partner, relationships] of Object.entries(partnerRelationships)) {
    const partnerId = 'partner:' + slug(partner);
    if (!nodes.has(partnerId)) continue;
    for (const relation of relationships) {
      if (!relation.source) continue;
      const providerId = 'provider:' + slug(known[relation.provider] || relation.provider);
      expected.set(`${providerId}|${partnerId}|${relation.source}`, relation);
    }
  }
  const actual = graph.edges.filter(edge => edge.kind === 'programme_relationship');
  assert.equal(actual.length, expected.size);
  assert.ok(actual.length > 0);
  for (const edge of actual) {
    const relation = expected.get(`${edge.from}|${edge.to}|${edge.source}`);
    assert.ok(relation, `unexpected programme relationship ${edge.from} -> ${edge.to}`);
    // Freshness derives from the relation's recorded checked date, never invented.
    assert.equal(edge.first_seen, relation.checked);
    assert.equal(edge.last_verified, relation.checked);
    assert.equal(typeof edge.stale, 'boolean');
    // Confidence follows the §2 single-source model: 0.50 base, +0.10 when
    // the source is an endpoint's own site (primary).
    assert.equal(edge.confidence_basis.sources, 1);
    assert.equal(edge.confidence_basis.agreement, false);
    assert.equal(edge.confidence_basis.inferred, false);
    assert.equal(edge.confidence_basis.source_types.length, 1);
    const expectedConfidence = edge.confidence_basis.source_types[0] === 'primary' ? 0.6 : 0.5;
    assert.equal(edge.confidence, expectedConfidence);
    // #83: the reviewed evidence class is carried onto the edge as an
    // explicit verification status — provider-published listings are
    // confirmed, a partner's own publication stays self-reported, and an
    // unclassified relation is never upgraded past 'unverified'.
    const expectedVerification = relation.evidence === 'provider_listing' ? 'provider_confirmed' : relation.evidence === 'self_report' ? 'self_reported' : 'unverified';
    assert.equal(edge.verification, expectedVerification, `${edge.from} -> ${edge.to} verification`);
  }
  // The Microsoft investor-network edges are the only self-reported
  // relations: each firm's own publication asserts membership and
  // Microsoft publishes no roster. Henson landed first (2026-11-30);
  // Tenity, Arvo Venture Capital, Maxis and LEAP Investment were verified
  // against their own announcements on 2026-12-01 (#83).
  const selfReported = actual.filter(edge => edge.verification === 'self_reported');
  assert.deepEqual(selfReported.map(edge => edge.to).sort(), [
    'partner:arvo-venture-capital',
    'partner:henson-venture-partners',
    'partner:leap-investment',
    'partner:maxis',
    'partner:tenity',
  ]);
  assert.ok(selfReported.every(edge => edge.from === 'provider:microsoft'));
  assert.ok(actual.filter(edge => edge.verification === 'provider_confirmed').length >= 30);
});

test('CounterCurrent keeps two stage descriptions of the same financing separate from aggregate grants', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:countercurrent';
  const [round, ...rest] = graph.funding_rounds.filter(r => r.startup_id === id);
  assert.equal(rest.length, 0);
  assert.deepEqual([round.stage_normalised, round.announced_on, round.participants], ['Pre-Seed', '2026-02-12', ['Investible','TRaCE']]);
  assert.match(round.note, /calls it seed/);
  assert.match(round.amount_text, /currency unspecified/);
  assert.ok(!('amount' in round) && !('currency' in round) && !('lead_investor' in round));
  assert.deepEqual(graph.edges.filter(e => e.round_id === round.id).map(e => [e.from, e.kind]), [['partner:investible','participated_in']]);
  assert.ok(graph.edges.some(e => e.to === id && e.from === 'person:shane-keating' && e.kind === 'founded'));
  const company = graph.entities.find(e => e.id === id);
  const profile = company.profile_facts.find(f => f.key === 'reported-financing-profile');
  assert.match(profile.value, /A\$1\.4 million pre-seed raised and A\$800,000 in non-dilutive funding/);
  assert.match(profile.value, /not entered as a new round/);
});

test('Blunge distinguishes announced backing, conditional SAFE, judged prize and undated follow-on', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:blunge';
  const rounds = graph.funding_rounds.filter(r => r.startup_id === id);
  assert.deepEqual(rounds.map(r => [r.id, r.stage_normalised, r.announced_on, r.participants]), [
    ['blunge-2025-nextgen-investment', 'Unknown', '2025-06-25', ['NextGen Ventures']],
  ]);
  assert.ok(!('amount' in rounds[0]) && !('amount_text' in rounds[0]) && !('lead_investor' in rounds[0]));
  assert.ok(!graph.edges.some(e => e.round_id === rounds[0].id), 'unresolved investor name stays unlinked');
  const company = graph.entities.find(e => e.id === id);
  const facts = new Map(company.profile_facts.map(f => [f.key, f.value]));
  assert.match(facts.get('ilab-safe-2024'), /A\$15,000.*condition three tranches/);
  assert.match(facts.get('ilab-pitch-prize-2024'), /A\$5,000 judged prize/);
  assert.match(facts.get('nextgen-reported-follow-on'), /does not establish that NextGen invested again/);
});

test('Rainstick keeps its SAFE separate from grant, investor disclosures and reported aggregate', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:rainstick';
  const rounds = graph.funding_rounds.filter(r => r.startup_id === id);
  const safeRounds = rounds.filter(r => r.stage_normalised === 'SAFE');
  assert.deepEqual(safeRounds.map(r => [r.id, r.stage_normalised, r.announced_on, r.amount, r.currency, r.participants]), [
    ['rainstick-2025-rio-tinto-safe', 'SAFE', '2025-04-23', 315000, 'USD', ['Rio Tinto Ventures']],
  ]);
  assert.match(safeRounds[0].note, /March 2025/);
  assert.ok(!('closed_on' in safeRounds[0]) && !('lead_investor' in safeRounds[0]));
  assert.deepEqual(graph.edges.filter(e => e.to === id && e.kind === 'founded').map(e => e.from).sort(), [
    'person:darryl-lyons', 'person:mic-black',
  ]);
  assert.ok(graph.edges.some(e => e.from === id && e.to === 'partner:main-sequence' && e.kind === 'supports'));
  assert.ok(!graph.edges.some(e => e.round_id === safeRounds[0].id), 'unresolved Rio investment identity stays textual');
  const company = graph.entities.find(e => e.id === id);
  const facts = new Map(company.profile_facts.map(f => [f.key, f.value]));
  assert.match(facts.get('industry-growth-program'), /A\$250,000 excluding GST.*A\$275,000 including GST.*6 March 2025.*same award/);
  assert.match(facts.get('early-main-sequence'), /April 2023/);
  assert.match(facts.get('better-bite-backing'), /11 March 2025/);
  assert.match(facts.get('other-reported-investments'), /US\$755,000 in aggregate/);
});

test('Q-CTRL separates the Round 19 consortium grant from venture funding', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:q-ctrl';
  const company = graph.entities.find(e => e.id === id);
  const grant = company.profile_facts.find(f => f.key === 'crcp-round-19-portable-brain-imaging');
  assert.match(grant.source, /^https:\/\/business\.gov\.au\/.*\/crc-projects-selection-round-outcomes$/);
  assert.match(grant.value, /A\$3,000,000 project grant and A\$8,911,341 total project value/);
  assert.match(grant.value, /1 October 2026 to 30 September 2028.*20 November 2026/);
  assert.match(grant.value, /does not disclose Q-CTRL’s individual allocation or any payment date/);
  assert.deepEqual(graph.funding_rounds.filter(r => r.startup_id === id).map(r => r.id).sort(), [
    'q-ctrl-2018-seed', 'q-ctrl-2019-series-a', 'q-ctrl-2021-series-b', 'q-ctrl-2026-series-c',
  ]);
});

test('Bower preserves one sourced pre-seed, four founders and separate registry and operating locations', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:bower';
  const company = graph.entities.find(e => e.id === id);
  assert.equal(company.founded_year, 2025);
  const facts = new Map(company.profile_facts.map(f => [f.key, f.value]));
  assert.match(facts.get('operating-location'), /Gold Coast-based.*Google lists Bower on the Gold Coast/);
  assert.match(facts.get('legal-operator'), /Benenota Pty Ltd \(ABN 60 691 836 085\)/);
  assert.match(facts.get('business-registration'), /15 October 2025.*NSW 2481/);
  assert.match(facts.get('google-cohort'), /does not establish an investment, grant or receipt of credits/);
  const founders = graph.edges.filter(e => e.to === id && e.kind === 'founded').map(e => e.from).sort();
  assert.deepEqual(founders, ['person:david-lyon','person:james-boysons','person:michelle-macrae','person:renaud-joannes-boyau']);
  for (const founder of founders) {
    const person = graph.entities.find(e => e.id === founder);
    assert.match(person.website, /^https:\/\/bowerlabs\.ai\/founders\//);
    assert.ok(person.blurb.sources.includes(person.website));
    assert.ok(person.socials.some(link => link.url.startsWith('https://www.linkedin.com/in/')));
    assert.ok(person.socials.every(link => link.url !== person.website), 'official bio does not render twice');
  }
  const [round, ...extra] = graph.funding_rounds.filter(r => r.startup_id === id);
  assert.equal(extra.length, 0);
  assert.deepEqual([round.id, round.stage_normalised, round.amount, round.currency, round.announced_on, round.lead_investor], [
    'bower-2026-pre-seed','Pre-Seed',2000000,'AUD','2026-08-13','TEN13',
  ]);
  assert.deepEqual(round.participants, ['Admiralty Capital Group','Edale Capital','Yu Liu','Dean Kelly','Harry Uffindell','Emma Ferrier']);
  assert.match(round.note, /same financing on 19 August.*strategic advisor/);
  assert.ok(!('closed_on' in round));
  assert.ok(!graph.edges.some(e => e.round_id === round.id), 'unresolved investor names stay textual');
});

test('RossOps distinguishes a project prize, reported early fundraising, a fund portfolio and programme membership', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:rossops';
  const company = graph.entities.find(e => e.id === id);
  assert.equal(company.founded_year, 2024);
  assert.equal(company.website, 'https://rossops.com/');
  const facts = new Map(company.profile_facts.map(f => [f.key, f.value]));
  assert.match(facts.get('legal-operator'), /ROSS IO Limited.*NZBN and incorporation date are not verified/);
  assert.match(facts.get('founding-and-base'), /December 2024.*Auckland/);
  assert.match(facts.get('velocity-2024-project-prize'), /placed second.*\$15,000 prize.*not the whole \$100,000/);
  assert.match(facts.get('university-reported-early-raise'), /\$1 million.*did not specify the currency.*whether this was one round/);
  assert.match(facts.get('phase-one-fund-i-portfolio'), /Fund I portfolio.*does not disclose.*participation/);
  assert.match(facts.get('google-cohort'), /not evidence of a Google investment/);
  assert.ok(graph.articles.some(a => a.startup_id === id && a.published_on === '2024-10-17' && a.kind === 'competition result'));
  const founders = graph.edges.filter(e => e.to === id && e.kind === 'founded').map(e => e.from).sort();
  assert.deepEqual(founders, ['person:joshua-wyllie', 'person:loic-estier']);
  for (const founder of founders) {
    const person = graph.entities.find(e => e.id === founder);
    assert.equal(person.socials[0].source, 'https://rossops.com/about');
  }
  const wyllie = graph.entities.find(e => e.id === 'person:joshua-wyllie');
  assert.equal(wyllie.logo, 'https://castlemilk.github.io/startup-atlas/assets/portraits/joshua-wyllie.png', 'reviewed-pipeline portrait published after intake');
  const estier = graph.entities.find(e => e.id === 'person:loic-estier');
  assert.equal(estier.logo, 'https://castlemilk.github.io/startup-atlas/assets/portraits/lo-c-estier.png', 'reviewed-pipeline portrait published after intake');
  assert.deepEqual(graph.funding_rounds.filter(r => r.startup_id === id), []);
  assert.ok(!graph.edges.some(e => (e.to === id || e.from === id) && e.round_id));
});

test('Totex keeps the A$50,000 grant, early Startmate backing and later Google cohort separate', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:totex-energy';
  const company = graph.entities.find(e => e.id === id);
  const facts = new Map(company.profile_facts.map(f => [f.key, f]));
  assert.match(facts.get('operating-base').value, /Boronia.*headquarters.*Dallas.*upcoming/);
  assert.match(facts.get('emrs-2026-grant').value, /equity-free A\$50,000.*pool was A\$300,000.*does not state.*payment/);
  assert.equal(new URL(facts.get('emrs-2026-grant').source).hostname, 'www.energy.vic.gov.au');
  assert.match(facts.get('startmate-winter-2024').value, /August 2024.*not disclose.*cheque/);
  assert.match(facts.get('google-cohort').value, /does not establish a financing round/);
  assert.deepEqual(graph.edges.filter(e => e.to === id && e.kind === 'founded').map(e => e.from).sort(),
    ['person:berlin-raj', 'person:bosco-raj', 'person:mailys-baerg']);
  assert.ok(graph.edges.some(e => e.from === id && e.to === 'partner:startmate' && e.kind === 'listed_in_portfolio'));
  const grants = graph.funding_rounds.filter(r => r.startup_id === id);
  const deeca = grants.find(row => row.id === 'totex-energy-2026-vic-energytech-market-ready-support-grant');
  assert.deepEqual([deeca.amount, deeca.currency, deeca.stage_normalised], [50000, 'AUD', 'Grant']);
  assert.ok(!deeca.participants?.length);
  const grantArticles = graph.articles.filter(row => row.startup_id === id && row.url === deeca.source);
  assert.equal(grantArticles.length, 1);
  assert.equal(grantArticles[0].published_on, '2026-11-02');
});

test('partner-profile portfolio listings use listed_in_portfolio; cohort edges keep supports (issue #78)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  assert.ok(graph.edges.some(e => e.from === 'partner:airtree' && e.to === 'startup:canva' && e.kind === 'listed_in_portfolio' && e.description === 'Listed in portfolio'));
  assert.ok(graph.edges.some(e => e.from === 'partner:main-sequence' && e.to === 'startup:loam-bio' && e.kind === 'listed_in_portfolio'));
  assert.ok(!graph.edges.some(e => e.kind === 'supports' && e.description === 'Listed in portfolio'),
    'no generic supports edge carries the portfolio-listing description');
  assert.ok(graph.edges.some(e => e.from === 'partner:startmate' && e.kind === 'supports' && /cohort/.test(e.description || '')),
    'Startmate cohort edges keep the supports kind');
  assert.ok(graph.edges.some(e => e.from === 'partner:boab-ai' && e.kind === 'supports' && /cohort/.test(e.description || '')),
    'Boab AI cohort edges keep the supports kind');
});

test('Merchmix keeps the dated third founder attribution separate from current founder links', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:merchmix';
  const company = graph.entities.find(e => e.id === id);
  const facts = new Map(company.profile_facts.map(f => [f.key, f.value]));
  assert.equal(company.founded_year, 2024);
  assert.match(facts.get('founding-and-offices'), /August 2024 in Sydney/);
  assert.match(facts.get('dated-founder-attribution'), /Gemma Mowser.*September 2025.*Nicola and Aneesh Bond only.*do not explain/);
  assert.match(facts.get('uk-registration'), /16735681.*23 September 2025.*does not establish the Australian operating entity/);
  assert.match(facts.get('self-reported-size'), /11–50 employees.*not a verified headcount/);
  assert.match(facts.get('google-cohort'), /equity-free.*does not establish an investment/);
  assert.deepEqual(graph.edges.filter(e => e.to === id && e.kind === 'founded').map(e => e.from).sort(),
    ['person:aneesh-bond', 'person:nicola-bond']);
  assert.deepEqual(graph.articles.filter(a => a.startup_id === id).map(a => a.published_on).sort(),
    ['2025-09-05', '2026-05-19', '2026-07-23', '2026-08-31']);
  assert.deepEqual(graph.funding_rounds.filter(r => r.startup_id === id), []);
});

test('Eyes of AI keeps grant, consortium budget and accelerator selection separate',async()=>{
  const graph=JSON.parse(await readFile(new URL('../data/graph.json',import.meta.url),'utf8'));
  const id='startup:eyes-of-ai';
  const startup=graph.entities.find(x=>x.id===id);
  const facts=new Map(startup.profile_facts.map(x=>[x.key,x]));
  assert.match(facts.get('sydney-operating-base').value,/Sydney-based/);
  const grant=facts.get('crc-p-round-17-perio-detect');
  assert.match(grant.source,/^https:\/\/business\.gov\.au\//);
  assert.match(grant.value,/A\$2\.2 million in CRC-P grant funding toward A\$6\.715 million in total project value/);
  assert.match(grant.value,/does not specify each partner’s allocation or disbursement/);
  assert.match(facts.get('crc-p-issuer-amount-conflict').value,/issuer’s About page calls A\$6\.7 million a grant/);
  assert.match(facts.get('google-cohort').value,/does not establish a financing round/);
  assert.ok(!graph.funding_rounds.some(x=>x.startup_id===id));
  const founded=graph.edges.filter(x=>x.to===id&&x.kind==='founded');
  assert.deepEqual(founded.map(x=>x.from).sort(),['person:khoa-le','person:sen-le']);
  for(const edge of founded){
    const person=graph.entities.find(x=>x.id===edge.from);
    assert.ok(person.blurb.sources.includes(edge.source));
    assert.deepEqual(person.socials.map(x=>x.source),['https://eyesofai.com/about']);
    assert.equal(person.logo,'');
  }
  assert.deepEqual(graph.articles.filter(x=>x.startup_id===id).map(x=>x.published_on).sort(),
    ['2023-05-15','2025-05-06','2025-08-28','2026-08-31','2026-09-17','2026-11-04']);
});

test('Unseen resolves Exomnia and keeps Antler pre-seed separate from later headlines',async()=>{
  const graph=JSON.parse(await readFile(new URL('../data/graph.json',import.meta.url),'utf8'));
  const id='startup:unseen';
  const startup=graph.entities.find(row=>row.id===id);
  assert.deepEqual(startup.aliases,['Exomnia']);
  assert.equal(searchSnapshot(graph,'Exomnia')[0].id,id);
  assert.ok(!graph.entities.some(row=>row.id==='startup:exomnia'));
  const fact=startup.profile_facts.find(row=>row.key==='exomnia-legal-history');
  assert.match(fact.source,/29661111744$/);
  assert.match(fact.value,/23 December 2023/);
  const rounds=graph.funding_rounds.filter(row=>row.startup_id===id);
  assert.equal(rounds.length,1);
  const [preseed]=rounds;
  assert.equal(preseed.stage,'Pre-seed');
  assert.deepEqual(preseed.participants,['Antler']);
  assert.ok(['announced_on','closed_on','amount','currency','lead_investor'].every(key=>!Object.hasOwn(preseed,key)));
  const edges=graph.edges.filter(row=>row.to===id);
  assert.deepEqual(edges.filter(row=>row.kind==='founded').map(row=>row.from),['person:joanna-marsh','person:william-cosby']);
  assert.deepEqual(edges.filter(row=>row.kind==='participated_in').map(row=>row.from),['partner:antler']);
  assert.deepEqual(graph.articles.filter(row=>row.startup_id===id).map(row=>row.published_on).sort(),
    ['2023-08-03','2024-04-04','2026-08-31']);
});

test('Gheorg keeps grants and accelerator selection separate from the reported SAFE', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:gheorg';
  const startup = graph.entities.find(item => item.id === id);
  assert.ok(startup);
  assert.deepEqual(searchSnapshot(graph, 'Gheorg').filter(item => item.kind === 'startup').map(item => item.id), [id]);
  const companyEdges = graph.edges.filter(edge => edge.to === id);
  assert.deepEqual(companyEdges.filter(edge => edge.kind === 'founded').map(edge => edge.from).sort(),
    ['person:dana-l-klein', 'person:louise-metcalf']);
  assert.equal(companyEdges.filter(edge => edge.kind === 'participated_in').length, 0);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.equal(rounds.length, 1);
  assert.equal(rounds[0].id, 'gheorg-scully-foundation-safe');
  assert.equal(rounds[0].stage_normalised, 'SAFE');
  assert.deepEqual(rounds[0].participants, ['Scully Foundation']);
  for (const key of ['amount', 'currency', 'announced_on', 'closed_on', 'lead_investor']) {
    assert.ok(!(key in rounds[0]), `no inferred SAFE terms: ${key}`);
  }
  for (const key of ['future-minds-grant', 'nsw-mvp-grant', 'wa-fhri-award', 'google-cohort', 'mayo-cohort']) {
    assert.ok(startup.profile_facts.some(fact => fact.key === key && fact.source.startsWith('https://')));
  }
});

test('Facere AI distinguishes its registration, disclosed backing and consortium grant from dated rounds', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:facere-ai';
  const startup = graph.entities.find(row => row.id === id);
  assert.ok(startup, 'reviewed Facere AI profile must be indexed');
  assert.equal(startup.website, 'https://facere.ai/');
  assert.equal(startup.founded_year, 2023);
  assert.equal(startup.socials[0].url, 'https://www.linkedin.com/company/facereaustralia');
  assert.equal(startup.socials[0].source, startup.socials[0].url);
  assert.equal(startup.logo, 'https://castlemilk.github.io/startup-atlas/assets/logos/facere-ai.svg');
  assert.equal(startup.logo_source, 'https://facere.ai/');
  const founder = graph.entities.find(row => row.id === 'person:bin-rong');
  assert.equal(founder.logo, '');
  assert.ok(founder.blurb.sources.includes('https://www.youtube.com/watch?v=WiKH1tsBc3c'));
  assert.deepEqual(startup.aliases, ['Facere Australia']);
  for (const query of ['Facere AI', 'Facere Australia']) {
    assert.equal(searchSnapshot(graph, query)[0].id, id);
  }
  const facts = new Map(startup.profile_facts.map(row => [row.key, row]));
  assert.match(facts.get('australian-registration').value, /85 670 264 687.*10 August 2023.*not a verified founding/);
  assert.match(facts.get('reported-launch-team-size').value, /fewer than 10.*not current headcount/);
  assert.match(facts.get('impa-backing-disclosure').value, /does not specify a round stage/);
  assert.match(facts.get('crc-p-round-19-hospital-workflow').value, /A\$2,995,205 consortium grant and A\$6,931,771 total project value/);
  assert.match(facts.get('company-stated-founding-year').value, /2023 \(company-reported\)/);
  assert.equal(facts.get('logo-source-reference').source, 'https://bestpracticesoftware.com/partner-network/our-partners/facrere/');
  assert.equal(facts.get('bin-rong-video-interview').source, 'https://www.youtube.com/watch?v=WiKH1tsBc3c');
  const edges = graph.edges.filter(row => row.to === id);
  const founders = edges.filter(row => row.kind === 'founded');
  assert.deepEqual(founders.map(row => row.from), ['person:bin-rong', 'person:victor-huang']);
  const victor = graph.entities.find(row => row.id === 'person:victor-huang');
  assert.equal(victor.logo, 'https://castlemilk.github.io/startup-atlas/assets/portraits/victor-huang.png');
  assert.deepEqual(victor.blurb.sources, [
    'https://sapiengroup.co/people/',
    'https://clutch.co/profile/cloudforgers-global-pte?page=5',
  ]);
  assert.equal(founders[1].source, victor.blurb.sources[0]);
  assert.equal(searchSnapshot(graph, 'Victor Huang')[0].id, victor.id);
  assert.ok(!edges.some(row => row.kind === 'participated_in'));
  assert.ok(!graph.funding_rounds.some(row => row.startup_id === id));
  const articles = graph.articles.filter(row => row.startup_id === id);
  assert.equal(articles.length, 3);
  assert.equal(articles.find(row => row.kind === 'investor announcement').published_on, '2025-08-27');
  assert.ok(!articles.find(row => row.kind === 'public funding').published_on);
});

test('OriginsNext keeps its KPMG platform spin-out and AgriGuard public grant out of financing', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:originsnext';
  const startup = graph.entities.find(row => row.id === id);
  assert.ok(startup, 'reviewed OriginsNext profile must be indexed');
  assert.equal(startup.website, 'https://www.originsnext.com/');
  assert.equal(startup.founded_year, 2024);
  assert.equal(searchSnapshot(graph, 'OriginsNext')[0].id, id);
  assert.ok(!graph.entities.some(row => row.id === 'startup:kpmg-origins' || row.id === 'startup:originsnext-holdings'));
  const facts = new Map(startup.profile_facts.map(row => [row.key, row]));
  assert.match(facts.get('australian-registration').value, /58 680 701 357.*12 September 2024/);
  assert.match(facts.get('company-stated-founding-and-size').value, /11–50 employees.*not a verified current employee count/);
  assert.match(facts.get('kpmg-origins-spin-out').value, /does not disclose any commercial terms/);
  assert.match(facts.get('crc-p-round-19-agriguard').value, /A\$2,576,882 consortium grant and A\$7,211,707 total project value/);
  const edges = graph.edges.filter(row => row.to === id);
  assert.deepEqual(edges.filter(row => row.kind === 'founded').map(row => row.from).sort(),
    ['person:kon-stormozhev', 'person:laszlo-peter', 'person:max-soyref', 'person:tristan-shannon']);
  assert.ok(!edges.some(row => row.kind === 'participated_in'));
  assert.ok(!graph.funding_rounds.some(row => row.startup_id === id));
  const articles = graph.articles.filter(row => row.startup_id === id);
  assert.equal(articles.length, 3);
  assert.equal(articles.find(row => row.kind === 'company announcement').published_on, '2025-04-08');
  assert.ok(!articles.find(row => row.kind === 'public funding').published_on);
});

test('Eyes of AI’s named prizes are indexed without inventing a funding round', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:eyes-of-ai';
  const company = graph.entities.find(row => row.id === id);
  assert.equal(company.socials.find(x => x.label === 'LinkedIn').url, 'https://au.linkedin.com/company/eyesofai');
  const facts = new Map(company.profile_facts.map(row => [row.key, row]));
  assert.match(facts.get('medtech-innovator-2026-prize').value, /US\$10,000.*competition prize/);
  assert.match(facts.get('australian-technologies-competition-2026').value, /Oracle AI Tech.*did not disclose a cash award/);
  assert.equal(graph.articles.filter(a => a.startup_id === id && a.kind === 'competition result').length, 2);
  assert.ok(!graph.funding_rounds.some(row => row.startup_id === id));
});

test('Co Connect keeps historical and current WA grant awards separate from equity', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:co-connect-app';
  const company = graph.entities.find(row => row.id === id);
  assert.ok(company);
  assert.ok(!company.founded_year);
  const awards = graph.funding_rounds.filter(row => row.startup_id === id);
  assert.deepEqual(awards.map(row => row.amount), [14800, 45390]);
  assert.ok(awards.every(row => row.currency === 'AUD' && row.stage_normalised === 'Grant'));
  assert.ok(awards.every(row => !row.lead_investors?.length && !row.participants?.length));
  assert.ok(!awards[0].announced_on);
  assert.equal(awards[1].announced_on, '2026-08-11');
});

test('Co Connect crawl binds the official icon and social accounts without inferring when the app launched', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const co = graph.entities.find(row => row.id === 'startup:co-connect-app');
  assert.match(co.logo, /\/assets\/logos\/co-connect-app\.png$/);
  assert.equal(co.logo_source, 'https://www.coconnectapp.com/');
  assert.deepEqual(co.socials.map(row => row.url), [
    'https://www.linkedin.com/company/coconnectapp',
    'https://www.facebook.com/CoConnectAppAU',
    'https://www.youtube.com/@coconnectapp'
  ]);
  assert.match(co.profile_facts.find(row => row.key === 'company-reported-founding-year').value, /2020.*2018/);
  assert.ok(!co.founded_year);
});

test('Blunge keeps the sourced year and four named LinkedIn links without resolving its HQ', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const company = graph.entities.find(row => row.id === 'startup:blunge');
  assert.equal(company.founded_year, 2024);
  assert.equal(company.socials[0].url, 'https://www.linkedin.com/company/blungeai/');
  assert.match(company.profile_facts.find(row => row.key === 'accelerator-location').value, /headquarters is unresolved/);
  const expected = {
    'mina-na': 'https://au.linkedin.com/in/mina-na',
    'tobias-chien': 'https://au.linkedin.com/in/tobias-chien-aa5b2029a',
    'petro-salema': 'https://at.linkedin.com/in/petrosalema',
    'samuel-davis': 'https://www.linkedin.com/in/samuel-davis-581153153'
  };
  for (const [slug, url] of Object.entries(expected)) {
    const founder = graph.entities.find(row => row.id === 'person:' + slug);
    assert.equal(founder.socials.find(row => row.label.startsWith('LinkedIn')).url.replace(/\/$/, ''), url);
    assert.ok(graph.edges.some(row => row.from === founder.id && row.to === company.id && row.kind === 'founded'));
  }
});

test('Totex publishes sourced company identity and competition news without a new financing event', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const id = 'startup:totex-energy';
  const company = graph.entities.find(row => row.id === id);
  assert.equal(company.founded_year, 2023);
  assert.equal(company.socials[0].url, 'https://www.linkedin.com/company/totex/');
  assert.match(company.profile_facts.find(row => row.key === 'apac-energy-transition-challenge-2026').value, /No cash award or investment was disclosed/);
  assert.deepEqual(graph.articles.filter(row => row.startup_id === id && row.kind === 'competition result').map(row => row.published_on), ['2026-07-08']);
  assert.ok(graph.funding_rounds.filter(row => row.startup_id === id).every(row => !/apac|google.*cohort/.test(row.id) && row.source !== graph.articles.find(article => article.startup_id === id && article.kind === 'competition result').url));
  assert.match(company.logo, /\/assets\/logos\/totex-energy\.png$/);
});

test('reviewed accelerator wordmarks are local and not attached to founders', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  for (const slug of ['blunge', 'totex-energy', 'eyes-of-ai', 'countercurrent', 'gheorg', 'kimia', 'merchmix', 'rainstick', 'rossops', 'unseen']) {
    const row = graph.entities.find(entity => entity.id === 'startup:' + slug);
    assert.equal(row.logo, 'https://castlemilk.github.io/startup-atlas/assets/logos/' + slug + '.png');
    assert.equal(row.logo_source, 'https://startup.google.com/programs/accelerator/australia-new-zealand/');
    const founders = graph.edges.filter(e => e.to === row.id && e.kind === 'founded').map(e => e.from);
    assert.ok(founders.length);
    for (const id of founders) assert.notEqual(graph.entities.find(e => e.id === id).logo, row.logo);
  }
  const erin = graph.entities.find(entity => entity.id === 'person:erin-bell');
  assert.ok(!erin.logo);
  assert.equal(erin.socials.find(row => row.url.endsWith('/erinbellperth/')).source,
    'https://www.witwa.org.au/initiatives/role-model/erin-bell/');
});

test('OriginsNext identifies its own wordmark, not either alliance partner mark', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const company = graph.entities.find(row => row.id === 'startup:originsnext');
  assert.equal(company.logo, 'https://castlemilk.github.io/startup-atlas/assets/logos/originsnext.svg');
  assert.equal(company.logo_source, 'https://www.coffeenet.ai/alliance');
  const sameLogo = graph.entities.filter(row => row.logo === company.logo);
  assert.deepEqual(sameLogo.map(row => row.id), ['startup:originsnext']);
});

test('Remi AI preserves the historical mark and venturing date without reviving its domain', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const remi = graph.entities.find(row => row.id === 'startup:remi-ai');
  assert.equal(remi.logo, 'https://castlemilk.github.io/startup-atlas/assets/logos/remi-ai.png');
  assert.equal(remi.logo_source, 'https://medium.com/@RemiStudios');
  assert.ok(!remi.website && !remi.founded_year);
  assert.match(remi.profile_facts.find(row => row.key === 'historical-logo').value, /archived.*not a current brand/);
  assert.match(remi.profile_facts.find(row => row.key === 'venture-origin').value, /2014.*October 2016.*not the later legal registration or SaaS launch/);
  assert.ok(graph.articles.some(row => row.startup_id === remi.id && row.url === 'https://betalist.com/startups/remi' && row.published_on === '2016-10-03'));
  const seeds = await readFile(new URL('../data/company-profile-seeds.csv', import.meta.url), 'utf8');
  assert.doesNotMatch(seeds, /(?:\/\/|\.)remi\.ai\//i);
});

test('Ascenda publishes only company social links attributed to its canonical homepage', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const company = graph.entities.find(row => row.id === 'startup:ascenda');
  assert.equal(company.website, 'https://www.ascenda.one/');
  const urls = ['https://www.linkedin.com/company/ascenda-one', 'https://instagram.com/ascenda.one'];
  for (const url of urls) {
    assert.ok(company.socials.some(social => social.url === url && social.source === company.website));
  }
  const founders = graph.edges.filter(edge => edge.to === company.id && edge.kind === 'founded');
  assert.equal(founders.length, 2);
  for (const {from} of founders) {
    const person = graph.entities.find(row => row.id === from);
    assert.ok(person.logo);
    assert.ok(!(person.socials ?? []).some(social => urls.includes(social.url)));
  }
});

test('verification filter narrows programme relationships only (#83)', () => {
  const graph = {
    entities: [
      { id: 'provider:cloud', kind: 'provider', name: 'Cloud' },
      { id: 'partner:confirmed', kind: 'partner', name: 'Confirmed Capital' },
      { id: 'partner:reported', kind: 'partner', name: 'Reported Capital' },
      { id: 'person:founder', kind: 'person', name: 'Fay Founder' },
      { id: 'startup:one', kind: 'startup', name: 'One' },
    ],
    edges: [
      { from: 'provider:cloud', to: 'partner:confirmed', kind: 'programme_relationship', verification: 'provider_confirmed' },
      { from: 'provider:cloud', to: 'partner:reported', kind: 'programme_relationship', verification: 'self_reported' },
      { from: 'person:founder', to: 'provider:cloud', kind: 'founded' },
    ],
    funding_rounds: [], articles: [],
  };
  const all = neighborhood(graph, 'provider:cloud', { limit: Infinity });
  assert.equal(all.edges.filter(edge => edge.kind === 'programme_relationship').length, 2);
  const reported = neighborhood(graph, 'provider:cloud', { limit: Infinity, verification: 'self_reported' });
  assert.deepEqual(reported.edges.filter(edge => edge.kind === 'programme_relationship').map(edge => edge.to), ['partner:reported']);
  assert.ok(!reported.nodes.some(node => node.id === 'partner:confirmed'));
  // Non-programme relationships are never hidden by the verification filter.
  assert.ok(reported.edges.some(edge => edge.kind === 'founded'));
  const confirmed = neighborhood(graph, 'provider:cloud', { limit: Infinity, verification: 'provider_confirmed' });
  assert.deepEqual(confirmed.edges.filter(edge => edge.kind === 'programme_relationship').map(edge => edge.to), ['partner:confirmed']);
  assert.equal(verificationLabel('provider_confirmed'), 'Provider-confirmed');
  assert.equal(verificationLabel('self_reported'), 'Self-reported');
  assert.equal(verificationLabel('unverified'), 'Unverified');
  assert.equal(verificationLabel(undefined), null);
});

test('published programme relationships carry filterable verification (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const programme = graph.edges.filter(edge => edge.kind === 'programme_relationship');
  assert.ok(programme.length > 0);
  assert.ok(programme.every(edge => verificationLabel(edge.verification)));
  const selfReported = programme.find(edge => edge.verification === 'self_reported');
  assert.ok(selfReported, 'expected at least one self-reported programme relationship');
  const view = neighborhood(graph, selfReported.from, { limit: Infinity, verification: 'provider_confirmed' });
  assert.ok(view.edges.filter(edge => edge.kind === 'programme_relationship').every(edge => edge.verification === 'provider_confirmed'));
  assert.ok(!view.edges.includes(selfReported));
});

test('Vercel change detection records the newly listed Matrix partnership (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const edge = graph.edges.find(e => e.kind === 'programme_relationship' && e.from === 'provider:vercel' && e.to === 'partner:matrix');
  assert.ok(edge, 'expected a Vercel → Matrix programme_relationship edge');
  assert.equal(edge.verification, 'provider_confirmed');
  assert.equal(edge.source, 'https://vercel.com/startups');
  assert.equal(edge.last_verified, '2026-12-28');
});

test('Vercel change detection re-verifies every listed partner on 2026-12-28 (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  // Re-read 2026-12-28: https://vercel.com/startups shows the same 18
  // wordmarks as the 2026-12-01 read — the 17 recorded partners below plus
  // the still-unattributed "GP" — so all 17 recorded Vercel edges carry the
  // 2026-12-28 stamp and no edge exists for "GP".
  const vercel = graph.edges.filter(e => e.kind === 'programme_relationship' && e.from === 'provider:vercel');
  assert.equal(vercel.length, 17);
  assert.ok(vercel.every(e => e.verification === 'provider_confirmed'));
  assert.ok(vercel.every(e => e.source === 'https://vercel.com/startups'));
  assert.ok(vercel.every(e => e.last_verified === '2026-12-28'), 'every Vercel edge must carry the 2026-12-28 re-check stamp');
});

test('AWS Activate change detection re-verifies the credits-page listed providers (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  for (const partnerId of ['partner:a16z', 'partner:greylock', 'partner:sequoia-capital']) {
    const edge = graph.edges.find(e => e.kind === 'programme_relationship' && e.from === 'provider:amazon-web-services' && e.to === partnerId && e.source === 'https://aws.amazon.com/startups/credits/');
    assert.ok(edge, `expected an AWS Activate credits-page programme_relationship edge for ${partnerId}`);
    assert.equal(edge.verification, 'provider_confirmed');
    assert.equal(edge.last_verified, '2026-12-28');
  }
  // The featured-provider relations could not be re-verified on 2026-11-30
  // or on the 2026-12-01 re-read: their recorded source page named no
  // featured provider in static text, so they kept their original
  // 2026-11-12 stamp rather than a borrowed one. On the 2026-12-28 re-read
  // the page's static fetch exposes logo images for NVIDIA, Carta and
  // Y Combinator, so those three edges are re-verified and re-stamped;
  // Accel and Brex show no logo, so their edges keep the 2026-11-12 stamp.
  const featured = graph.edges.filter(e => e.kind === 'programme_relationship' && e.from === 'provider:amazon-web-services' && e.source === 'https://startups.aws.com/lp/aws-activate-provider');
  assert.ok(featured.length >= 5, 'expected the featured Activate Provider edges to remain');
  const reverified = Object.fromEntries(featured.map(e => [e.to, e.last_verified]));
  assert.equal(reverified['partner:nvidia'], '2026-12-28');
  assert.equal(reverified['partner:carta'], '2026-12-28');
  assert.equal(reverified['partner:y-combinator'], '2026-12-28');
  assert.equal(reverified['partner:accel'], '2026-11-12');
  assert.equal(reverified['partner:brex'], '2026-11-12');
});

test('Microsoft change detection re-verifies the Henson self-report without upgrading it (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const edge = graph.edges.find(e => e.kind === 'programme_relationship' && e.from === 'provider:microsoft' && e.to === 'partner:henson-venture-partners');
  assert.ok(edge, 'expected a Microsoft → Henson Venture Partners programme_relationship edge');
  // Re-read 2026-11-30: the firm's announcement is still live and still
  // asserts acceptance into the Investor Network, so the stamp moves; but
  // Microsoft publishes no network roster and its benefits page names no
  // members, so the edge must stay self_reported, never provider_confirmed.
  assert.equal(edge.verification, 'self_reported');
  assert.equal(edge.source, 'https://www.henson.vc/post/big-news-henson-venture-partners-joins-the-microsoft-for-startups-investor-network');
  assert.equal(edge.last_verified, '2026-11-30');
});

test('Microsoft network ingestion records the four 2026-12-01 self-reported members (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  // Each firm was reviewed in on its own announcement, re-read live on
  // 2026-12-01; Microsoft publishes no roster, so every edge stays
  // self_reported with the firm's own publication as its source.
  const expected = [
    ['partner:tenity', 'Tenity', 'https://www.tenity.com/tenity-collaborates-with-microsoft/'],
    ['partner:arvo-venture-capital', 'Arvo Venture Capital', 'https://www.arvo.vc/'],
    ['partner:maxis', 'Maxis', 'https://www.maxisgs.com/en/news/we-are-pleased-to-announce-that-maxis-has-joined-the-microsoft-for-startups-investor-network'],
    ['partner:leap-investment', 'LEAP Investment', 'https://www.instagram.com/p/DYe0tj-DF90/'],
  ];
  for (const [partnerId, name, source] of expected) {
    const entity = graph.entities.find(e => e.id === partnerId);
    assert.ok(entity, `expected the reviewed ${name} partner entity`);
    const edge = graph.edges.find(e => e.kind === 'programme_relationship' && e.from === 'provider:microsoft' && e.to === partnerId);
    assert.ok(edge, `expected a Microsoft → ${name} programme_relationship edge`);
    assert.equal(edge.verification, 'self_reported');
    assert.equal(edge.source, source);
    assert.equal(edge.last_verified, '2026-12-01');
  }
  // Norrsken stays unrecorded: no Norrsken publication asserting Investor
  // Network membership was found — only a Microsoft alliances page — so
  // there is no partner entity and no Microsoft edge for it.
  assert.ok(!graph.entities.some(e => e.id === 'partner:norrsken'), 'Norrsken must not be a partner entity on a Microsoft-page assertion alone');
  assert.ok(!graph.edges.some(e => e.to === 'partner:norrsken'), 'no edge may point at an unrecorded Norrsken entity');
});

test('Vercel change detection records the Emergence Capital Partners listing under its reviewed emcap entity (#83)', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url), 'utf8'));
  const entity = graph.entities.find(e => e.id === 'partner:emcap');
  assert.ok(entity, 'expected the reviewed emcap partner entity');
  assert.ok(entity.aliases.includes('Emergence Capital'));
  const edge = graph.edges.find(e => e.kind === 'programme_relationship' && e.from === 'provider:vercel' && e.to === 'partner:emcap');
  assert.ok(edge, 'expected a Vercel → emcap (Emergence Capital Partners) programme_relationship edge');
  assert.equal(edge.verification, 'provider_confirmed');
  assert.equal(edge.source, 'https://vercel.com/startups');
  assert.equal(edge.last_verified, '2026-12-28');
});

test('Common Fabric keeps company channels separate from the three founder links', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const byId = new Map(graph.entities.map(row => [row.id, row]));
  const startup = byId.get('startup:common-fabric');
  assert.deepEqual(startup.socials.map(row => row.url), [
    'https://www.linkedin.com/company/commonfabric', 'https://github.com/commonfabric',
    'https://bsky.app/profile/commonfabric.com', 'https://x.com/common_fabric'
  ]);
  const founders = graph.edges.filter(row => row.to === startup.id && row.kind === 'founded');
  assert.deepEqual(founders.map(row => byId.get(row.from).socials.map(social => social.url)).flat().sort(), [
    'https://www.linkedin.com/in/alex-komoroske-6597336/',
    'https://www.linkedin.com/in/seefeld',
    'https://www.linkedin.com/in/tonyespinoza/'
  ]);
  assert.ok(founders.every(row => !byId.get(row.from).logo), 'issuer photos with unresolved reuse are not published');
});

test('Michelle Zatlyn has the exact reviewed portrait and licensing provenance', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const person = graph.entities.find(row => row.id === 'person:michelle-zatlyn');
  const manifest = JSON.parse(await readFile(new URL('../web/assets/manifests/8285611b477378a1e4fc1ecbf3fa8bf3a5372ef1ed4a12fa26bac2d210c8dc43.json', import.meta.url)));
  const { createHash } = await import('node:crypto');
  const bytes = await readFile(new URL('../' + manifest.target, import.meta.url));
  assert.equal(createHash('sha256').update(bytes).digest('hex'), manifest.blob.sha256);
  assert.ok(person.logo.endsWith('/assets/portraits/michelle-zatlyn.png'));
  assert.equal(person.logo_source, manifest.source_page);
  assert.equal(person.id, manifest.subject_id);
  assert.equal(manifest.provenance.rights.basis, 'licence');
  assert.match(manifest.attribution, /Eóin Noonan.*https:\/\/creativecommons\.org\/licenses\/by\/2\.0\//);
});

test('energy-company enrichment preserves link ownership and headcount uncertainty', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const byId = new Map(graph.entities.map(row => [row.id, row]));
  const mgaId = 'startup:mga-thermal';
  const mgaSource = 'https://mgathermal.com/company/about-us';
  const enduaSource = 'https://www.endua.com/';
  const urlsOf = (id, source) => byId.get(id).socials.map(link => {
    assert.equal(link.source, source);
    return link.url;
  });
  assert.deepEqual(urlsOf(mgaId, mgaSource), [
    'https://www.linkedin.com/company/mga-thermal',
    'https://www.youtube.com/channel/UCvIlKGjCCcEMGWT_4HTL6mw'
  ]);
  assert.deepEqual(urlsOf('startup:endua', enduaSource), [
    'https://www.linkedin.com/company/endua', 'https://www.instagram.com/endua_h2/'
  ]);
  for (const [id, url] of [
    ['person:erich-kisi', 'https://www.linkedin.com/in/erich-kisi-ab246316/'],
    ['person:alexander-post', 'https://www.linkedin.com/in/postalex88/']
  ]) {
    assert.ok(graph.edges.some(edge => edge.kind === 'founded' && edge.from === id && edge.to === mgaId));
    assert.ok(urlsOf(id, mgaSource).includes(url));
  }
  const fact = byId.get('startup:cactos').profile_facts.find(row => row.key === 'employee-count-company-reported');
  assert.equal(fact.source, 'https://cactos.com/about-us');
  assert.match(fact.value, /100\+ employees.*measurement date and exact count are not disclosed/);
});

test('NRMA Help Fund awards are separate AUD grants and retain earlier financing', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const rounds = new Map(graph.funding_rounds.map(row => [row.id, row]));
  for (const [id, day] of [
    ['floodmapp-2025-nrma-help-fund-grant', '2025-10-01'],
    ['rainstick-2025-nrma-help-fund-grant', '2025-10-01'],
    ['totex-energy-2026-nrma-help-fund-growth-grant', '2026-11-23']
  ]) {
    const row = rounds.get(id);
    assert.equal(row.stage, 'Grant award (non-equity)');
    assert.equal(row.stage_normalised, 'Grant');
    assert.equal(row.announced_on, day);
    assert.equal(row.amount, 100000);
    assert.equal(row.currency, 'AUD');
    assert.match(row.note, /Climate Salad is the .*delivery partner/);
    assert.ok(!row.lead_investor);
    assert.ok(!row.participants?.length);
  }
  const deeca = rounds.get('totex-energy-2026-vic-energytech-market-ready-support-grant');
  assert.equal(deeca.announced_on, '2026-11-02');
  assert.equal(deeca.amount, 50000);
  assert.equal(rounds.get('rainstick-2025-rio-tinto-safe').currency, 'USD');
  assert.equal(rounds.get('floodmapp-2022-02-seed').amount, 6000000);
});

test('Wise uses issuer announcement dates and keeps lead and participant roles distinct', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const rounds = new Map(graph.funding_rounds.filter(row => row.startup_id === 'startup:wise').map(row => [row.id, row]));
  const seed = rounds.get('wise-2012-seed'), seriesC = rounds.get('wise-2015-series-c');
  assert.deepEqual([seed.announced_on, seed.amount, seed.currency, seed.lead_investor],
    ['2012-04-18', 1300000, 'USD', 'IA Ventures']);
  assert.deepEqual(seed.participants, ['Index Ventures', 'Kima Ventures', 'Seedcamp']);
  assert.equal(seed.source, 'https://wise.com/gb/blog/meet-our-new-smart-investors');
  assert.deepEqual([seriesC.announced_on, seriesC.amount, seriesC.currency, seriesC.lead_investor],
    ['2015-01-26', 58000000, 'USD', 'Andreessen Horowitz']);
  assert.deepEqual(seriesC.participants, ['Richard Branson', 'Valar Ventures', 'Index Ventures', 'IA Ventures', 'Seedcamp']);
  assert.equal(seriesC.source, 'https://wise.com/gb/blog/andreessen-horowitz-lead-58-million-transferwise-funding');
  assert.match(seriesC.note, /Annual-Report-Accounts-FY2023\.pdf/);
  assert.ok(!seed.closed_on && !seriesC.closed_on);
  assert.ok(graph.edges.some(e => e.round_id === seed.id && e.from === 'partner:ia-ventures' && e.kind === 'led_round'));
  assert.ok(!graph.edges.some(e => e.round_id === seed.id && e.from === 'partner:ia-ventures' && e.kind === 'participated_in'));
  assert.ok(rounds.has('wise-2011-seedcamp-accelerator'));
});

test('Australian company and founder professional links retain their evidence and ownership', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const byId = new Map(graph.entities.map(row => [row.id, row]));
  for (const [id, companyUrls, people] of [
    ['startup:rainstick', ['https://www.linkedin.com/company/rainstick-technology/', 'https://twitter.com/rainstick_'],
      [['person:mic-black', 'https://www.linkedin.com/in/micblackau', 'https://linktr.ee/micblackau']]],
    ['startup:tiliter', ['https://www.linkedin.com/company/tilitertech', 'https://www.youtube.com/@tiliter1008'],
      [['person:marcel-herz', 'https://de.linkedin.com/in/marcelherz', '/posts/marcelherz_'],
       ['person:martin-karafilis', 'https://au.linkedin.com/in/martinkarafilis', '/posts/martinkarafilis_']]],
    ['startup:advanced-navigation', ['https://www.linkedin.com/company/advanced-navigation'],
      [['person:chris-shaw', 'https://au.linkedin.com/in/chris-adnav', '/posts/xavierorr_'],
       ['person:xavier-orr', 'https://au.linkedin.com/in/xavierorr', '/posts/xavierorr_']]]
  ]) {
    const links = byId.get(id).socials;
    assert.ok(companyUrls.every(url => links.some(link => link.url === url)));
    for (const [person, url, source] of people) {
      assert.ok(graph.edges.some(edge => edge.from === person && edge.to === id && edge.kind === 'founded'));
      assert.ok(byId.get(person).socials.some(link => link.url === url && link.source.includes(source)));
      assert.ok(!links.some(link => link.url === url));
    }
  }
});

test('Goterra distinguishes June administration, July liquidation and August notice publication', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const company = graph.entities.find(row => row.id === 'startup:goterra');
  const facts = new Map(company.profile_facts.map(row => [row.key, row]));
  assert.match(facts.get('administration-event').value, /3 June 2026/);
  const liquidation = facts.get('liquidation-resolution');
  assert.equal(liquidation.label, 'Creditors’ voluntary liquidation');
  assert.match(liquidation.value, /^8 July 2026: Goterra Pty Ltd \(ACN 612 974 688\)/);
  assert.match(liquidation.value, /published the notice on 20 August 2026/);
  assert.match(liquidation.source, /^https:\/\/publishednotices\.asic\.gov\.au\//);
  assert.ok(!graph.funding_rounds.some(round => round.startup_id === company.id && /liquidation/i.test(round.stage ?? '')));
});

test('Goterra retains the sourced crowdfunding close month without a guessed announcement day', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const row = graph.funding_rounds.find(r => r.id === 'goterra-2025-equity-crowdfunding');
  assert.deepEqual([row.event_on, row.amount, row.currency, row.stage_normalised],
    ['2025-12', 2250000, 'AUD', 'Crowdfunding']);
  assert.equal(row.event_on_source, 'https://www.onmarket.com.au/for-companies/past-transactions/');
  assert.ok(!row.announced_on && !row.lead_investor && !row.participants?.length);
});

test('Wise Series A and later secondary transactions retain distinct evidence and roles', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const rounds = new Map(graph.funding_rounds.filter(r => r.startup_id === 'startup:wise').map(r => [r.id, r]));
  const a = rounds.get('wise-2013-series-a');
  assert.deepEqual([a.stage_normalised, a.announced_on, a.amount, a.lead_investor, a.participants],
    ['Series A', '2013-05-14', 6000000, 'Valar Ventures', ['SV Angel']]);
  const earlier = rounds.get('wise-2019-secondary'), later = rounds.get('wise-2020-secondary');
  assert.deepEqual([earlier.event_on, earlier.amount, earlier.valuation], ['2019-05', 292000000, 3500000000]);
  assert.deepEqual([later.event_on, later.amount, later.valuation], ['2020-07', 319000000, 5000000000]);
  assert.deepEqual(later.lead_investors, ['Lone Pine Capital', 'D1 Capital Partners']);
  assert.ok(!later.participants.includes('Lone Pine Capital'));
  for (const row of [earlier, later]) {
    assert.equal(row.stage_normalised, 'Secondary');
    assert.equal(row.currency, 'USD');
    assert.ok(!row.announced_on && row.event_on_source);
    assert.match(row.note, /no (?:new )?primary capital/i);
  }
});

test('Crawl-review company socials retain their issuer evidence, not founder accounts', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  for (const [id, source, urls] of [
    ['startup:crosscourtai', 'https://crosscourtai.com/', ['https://www.linkedin.com/company/crosscourtai/']],
    ['startup:draper', 'https://draper.chat/contact', ['https://www.linkedin.com/company/draper-chat', 'https://x.com/DraperChat']],
    ['startup:gheorg', 'https://www.gheorg.com/', ['https://www.linkedin.com/company/gheorg/']],
    ['startup:guin', 'https://www.guin.ai/about', ['https://www.linkedin.com/company/guin-ai', 'https://www.youtube.com/@Guin_ai']]
  ]) {
    const company = graph.entities.find(row => row.id === id);
    assert.ok(company, id);
    for (const url of urls) {
      assert.equal(company.socials.filter(row => row.url === url && row.source === source).length, 1, url);
    }
    assert.ok(company.socials.every(row => !/linkedin\.com\/in\//i.test(row.url)), id);
  }
});

test('Wise Series E keeps the dated investor announcement separate from a legal close', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'wise-2017-series-e';
  const matches = graph.funding_rounds.filter(row => row.id === id);
  assert.equal(matches.length, 1);
  const [round] = matches;
  assert.equal(round.startup_id, 'startup:wise');
  assert.equal(round.stage, 'Series E');
  assert.equal(round.announced_on, '2017-11-02');
  assert.equal(round.event_on, undefined);
  assert.equal(round.amount, 280000000);
  assert.equal(round.currency, 'USD');
  assert.match(round.source, /^https:\/\/medium\.com\/ivpvc\//);
  assert.match(round.note, /primary and secondary split is unverified/);
  assert.equal(comparableEvent(round, 'funding'), true);
  assert.equal(comparableEvent({ ...round, announced_on: undefined }, 'funding'), false);
  const links = graph.edges.filter(edge => edge.round_id === id);
  assert.deepEqual(links.filter(e => e.kind === 'led_round').map(e => e.from).sort(),
    ['partner:ivp', 'partner:old-mutual-global-investors']);
  assert.deepEqual(links.filter(e => e.kind === 'participated_in').map(e => e.from).sort(),
    ['partner:mitsui-co', 'partner:sapphire-ventures', 'partner:world-innovation-lab']);
});

test('Skykraft plots the sourced 2021 round without inventing stage, lead, close day or a 2023 amount', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const roundIds = graph.funding_rounds.filter(r => r.startup_id === 'startup:skykraft').map(r => r.id).sort();
  assert.deepEqual(roundIds, ['skykraft-2021-december-financing', 'skykraft-2023-october-financing']);
  const round = graph.funding_rounds.find(r => r.id === roundIds[0]);
  assert.equal(round.announced_on, '2021-12-08');
  assert.equal(round.event_on, undefined);
  assert.equal(round.stage_normalised, 'Unknown');
  assert.equal(round.lead_investor, undefined);
  assert.equal(round.source, 'https://www.skykraft.com.au/post/skykraft-announces-3-5m-investment');
  assert.deepEqual(round.participants, ['Allan Moss', 'Adcock Private Equity']);
  assert.deepEqual([round.amount, round.currency], [3500000, 'AUD']);
  assert.equal(comparableEvent(round, 'funding'), true);
  const newer = graph.funding_rounds.find(r => r.id === roundIds[1]);
  assert.equal(newer.amount_text, 'More than A$100 million');
  assert.equal(comparableEvent(newer, 'funding'), false);
});


test('Abridge and AgriDigital enter the sourced headquarters filters at the documented precision', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const companies = indexCompanies(graph);
  for (const [id, expectedCountry, expectedCity] of [
    ['startup:abridge', 'US', ''],
    ['startup:agridigital', 'AU', 'Sydney'],
  ]) {
    const row = companies.get(id);
    assert.deepEqual([row.country, row.city], [expectedCountry, expectedCity]);
  }
});

test('Constantinople and Cloudflare preserve issuer headquarters and scoped funding dates', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const companies = indexCompanies(graph);
  for (const [id, country, city] of [
    ['startup:constantinople', 'AU', 'Sydney'],
    ['startup:cloudflare', 'US', 'San Francisco'],
  ]) {
    const row = companies.get(id);
    assert.deepEqual([row.country, row.city], [country, city]);
  }
  const round = id => graph.funding_rounds.find(row => row.id === id && row.startup_id === 'startup:constantinople');
  const seed = round('constantinople-2023-seed');
  assert.deepEqual([seed.announced_on, seed.amount, seed.currency, seed.lead_investor], ['2023-05-16', 32000000, 'AUD', 'Square Peg Capital']);
  assert.deepEqual(seed.participants, ['Airtree Ventures', 'Great Southern Bank']);
  assert.equal(comparableEvent(seed, 'funding'), true);
  const seriesA = round('constantinople-2024-series-a');
  assert.deepEqual([seriesA.event_on, seriesA.amount, seriesA.currency, seriesA.lead_investor], ['2024-04', 50000000, 'AUD', 'Prosus Ventures']);
  assert.equal(seriesA.event_on_source, 'https://www.gunder.com/en/news-insights/client-news/prosus-ventures-leads-dollar33m-series-a-financing-of-constantinople');
  assert.equal(seriesA.announced_on, undefined);
  assert.equal(comparableEvent(seriesA, 'funding'), false);
});

test('AgriDigital keeps equity, government grant and mixed capital distinct', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:agridigital';
  const entity = graph.entities.find(row => row.id === id);
  assert.equal(indexCompanies(graph).get(id).country, 'AU');
  const mixed = entity.profile_facts.find(row => row.key === 'mixed-debt-equity-financing-2022');
  assert.match(mixed.value, /A\$25 million.*equity and debt amounts were not disclosed/i);
  assert.ok(graph.articles.some(row => row.startup_id === id && row.published_on === '2022-05-03' && row.url === mixed.source));
  const rounds = graph.funding_rounds.filter(row => row.startup_id === id);
  assert.equal(rounds.length, 2);
  const grant = rounds.find(row => row.stage_normalised === 'Grant');
  assert.deepEqual([grant.event_on, grant.announced_on, grant.amount, grant.currency], ['2017-07', undefined, 1000000, 'AUD']);
  assert.equal(comparableEvent(grant, 'funding'), false);
  const seriesA = rounds.find(row => row.stage_normalised === 'Series A');
  assert.deepEqual([seriesA.announced_on, seriesA.event_on, seriesA.amount, seriesA.currency], ['2018-02-28', undefined, 5500000, 'AUD']);
  assert.equal(comparableEvent(seriesA, 'funding'), true);
  for (const [key, slug] of [['emma-weston', 'emmamweston'], ['bob-mckay', 'bobmckay1']]) {
    const founder = graph.entities.find(row => row.id === 'person:' + key);
    assert.ok(founder.socials.some(row => row.url === 'https://au.linkedin.com/in/' + slug && row.source));
  }
});

test('Athena’s three AUD rounds exclude REA’s minority stake and unresolved early financing', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:athena-home-loans';
  const company = indexCompanies(graph).get(id);
  assert.deepEqual([company.country, company.city], ['AU', 'Sydney']);
  const rounds = graph.funding_rounds.filter(row => row.startup_id === id);
  assert.deepEqual(rounds.map(row => [row.stage, row.announced_on, row.amount, row.currency]), [
    ['Series B', '2018-11-26', 25000000, 'AUD'],
    ['Series C', '2019-10-22', 70000000, 'AUD'],
    ['Series D', '2021-05-12', 90000000, 'AUD'],
  ]);
  assert.deepEqual(rounds[1].lead_investors, ['Square Peg Capital', 'Airtree Ventures', 'Hostplus']);
  assert.ok(rounds.every(row => comparableEvent(row, 'funding') && row.valuation === undefined));
  const entity = graph.entities.find(row => row.id === id);
  const stake = entity.profile_facts.find(row => row.key === 'rea-group-minority-stake');
  assert.match(stake.value, /19\.9%.*A\$60 million.*31 October 2024/);
  assert.ok(!rounds.some(row => row.amount === 60000000 || row.amount === 62000000));
});

test('Baraja enters the Australia filter with two original-currency funding events', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:baraja';
  const company = indexCompanies(graph).get(id);
  assert.equal(company.country, 'AU');
  assert.equal(company.city, 'Sydney');
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.deepEqual(rounds.map(round => [round.stage_normalised, round.announced_on, round.currency, round.amount]), [
    ['Series A', '2019-01-03', 'USD', 32000000],
    ['Series B', '2021-03-24', 'AUD', 40000000],
  ]);
  assert.ok(rounds.every(round => comparableEvent(round, 'funding')));
  assert.equal(rounds[1].lead_investor, 'Blackbird Ventures');
  assert.ok(rounds[1].participants.includes('Hitachi Construction Machinery'));
  assert.equal(graph.articles.filter(article => article.startup_id === id && article.kind === 'news').length, 2);
});

test('SunDrive and Atticus retain distinct sourced geography and chartable equity or funding', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const companies = indexCompanies(graph);
  const sun = companies.get('startup:sundrive');
  assert.deepEqual([sun.country, sun.city, sun.businessBase], ['AU', 'Sydney', true]);
  const att = companies.get('startup:atticus');
  assert.equal(att.country, 'multiple');
  assert.equal(att.location, 'Melbourne, Australia and London, United Kingdom');
  const rows = graph.funding_rounds.filter(round => ['startup:sundrive', 'startup:atticus'].includes(round.startup_id));
  assert.deepEqual(rows.map(r => [r.id, r.stage, r.announced_on, r.currency, r.amount]), [
    ['atticus-2024-funding', 'Funding round (stage not stated)', '2024-06-10', 'AUD', 10840000],
    ['sundrive-2022-series-a', 'Series A', '2022-10-13', 'AUD', 21000000],
  ]);
  assert.ok(rows.every(r => comparableEvent(r, 'funding')));
  const facts = graph.entities.find(e => e.id === 'startup:sundrive').profile_facts;
  assert.equal(facts.filter(f => f.key.startsWith('arena-')).length, 3);
  assert.match(facts.find(f => f.key === 'arena-technology-development-grant').value, /25,330,023.*6 million/);
});

test('Crawl 59 company channels retain exact issuer links without duplicating LinkedIn', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  for (const [id, source, urls] of [
    ['startup:advanced-navigation', 'https://www.advancednavigation.com/', [
      'https://www.youtube.com/channel/UCPX_JbYkBGKU7SFdQDbBM9g',
    ]],
    ['startup:airwallex', 'https://www.airwallex.com/en-us', [
      'https://facebook.com/airwallex',
      'https://twitter.com/airwallex',
    ]],
    ['startup:culture-amp', 'https://www.cultureamp.com/', [
      'https://twitter.com/cultureamp',
      'https://www.facebook.com/CultureAmp',
      'https://www.instagram.com/cultureamp/',
      'https://www.youtube.com/channel/UCBz-KK036_WU5x0Hm0le30w',
    ]],
    ['startup:loam-bio', 'https://www.loambio.com/', [
      'https://www.instagram.com/loambio_au',
      'https://twitter.com/loambio',
      'https://www.youtube.com/@loambio/videos',
      'https://www.facebook.com/LoamBio/',
    ]],
    ['startup:q-ctrl', 'https://q-ctrl.com/', [
      'https://www.facebook.com/qctrl',
      'https://x.com/qctrlHQ',
      'https://www.youtube.com/qctrl',
    ]],
  ]) {
    const { socials } = graph.entities.find(row => row.id === id);
    for (const url of urls) {
      assert.equal(socials.filter(row => row.url === url && row.source === source).length, 1, url);
    }
    assert.equal(socials.filter(row => /linkedin\.com\/company\//i.test(row.url)).length, 1, id);
    assert.ok(socials.every(row => !/linkedin\.com\/in\//i.test(row.url)), id);
  }
});

test('Crawl 59 homepage backfill keeps issuer provenance and one company LinkedIn per profile', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  for (const [id, source, urls] of [
    ["startup:alloovium", "https://alloovium.com/", ["https://x.com/alloovium", "https://www.instagram.com/alloovium", "https://www.youtube.com/@Alloovium"]],
    ["startup:cuttable", "https://www.cuttable.com/", ["https://www.instagram.com/cuttable.ads/"]],
    ["startup:gheorg", "https://www.gheorg.com/", ["https://www.facebook.com/gheorgtherobot/", "https://www.instagram.com/gheorgtherobot/", "https://www.youtube.com/channel/UCLrUb4bED-NEDELYxovpr6w/"]],
    ["startup:puralink", "https://puralink.com/", ["https://www.linkedin.com/company/puralink/", "https://www.youtube.com/@puralink"]],
    ["startup:rossops", "https://rossops.com/", ["https://www.instagram.com/teamrossops/", "https://x.com/TeamRossOps"]],
    ["startup:synthesia", "https://www.synthesia.io/", ["https://twitter.com/synthesiaio?lang=en", "https://www.youtube.com/channel/UC0Rqs6pyPoGaMT5HFMFdslg"]],
    ["startup:uipath", "https://www.uipath.com/", ["https://facebook.com/uipath", "https://www.instagram.com/uipathglobal/", "https://twitter.com/uipath"]],
    ["startup:vixia", "https://www.vixia.ai/", ["https://www.linkedin.com/company/vixia-ai/"]],
    ["startup:wise", "https://wise.com/", ["https://www.facebook.com/wise", "https://x.com/wise", "https://www.instagram.com/wiseaccount", "https://www.youtube.com/@wise"]],
  ]) {
    const { socials } = graph.entities.find(row => row.id === id);
    for (const url of urls) {
      assert.equal(socials.filter(row => row.url === url && row.source === source).length, 1, url);
    }
    assert.equal(socials.filter(row => /linkedin\.com\/company\//i.test(row.url)).length, 1, id);
    assert.ok(socials.every(row => !/linkedin\.com\/in\//i.test(row.url)), id);
  }
});

test('Cyble funding includes a single full Series B and a sourced United States headquarters', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:cyble';
  assert.equal(indexCompanies(graph).get(id).country, 'US');
  const { rounds } = entityDetails(graph, id);
  assert.deepEqual(rounds.map(r => [r.id, r.announced_on, r.amount, r.currency]), [
    ['cyble-2021-seed', '2021-04-05', 4000000, 'USD'],
    ['cyble-2022-series-a', '2022-02-22', 10000000, 'USD'],
    ['cyble-2023-series-b', '2023-11-14', 30200000, 'USD'],
  ]);
  assert.ok(rounds.every(r => comparableEvent(r, 'funding') && !r.event_on));
  assert.deepEqual(rounds[2].lead_investors, ['Summit Peak Ventures', 'King River Capital']);
  assert.match(rounds[2].note, /US\$24 million.*US\$6\.2 million/);
  assert.equal(graph.articles.filter(r => r.startup_id === id).length, 3);
  assert.equal(graph.entities.find(r => r.id === id).profile_facts[0].source, 'https://cyble.com/about-us/');
});

test('CatalYm keeps undated early capital and four distinct chartable rounds', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:catalym';
  const { rounds } = entityDetails(graph, id);
  assert.equal(rounds.length, 6);
  const priced = rounds.filter(r => comparableEvent(r, 'funding'));
  assert.deepEqual(priced.map(r => [r.stage, r.announced_on, r.amount, r.currency]), [
    ['Series B', '2020-11-10', 50000000, 'EUR'],
    ['Series C', '2022-11-22', 50000000, 'EUR'],
    ['Series D', '2024-07-16', 150000000, 'USD'],
    ['Series E', '2026-12-02', 140800000, 'EUR'],
  ]);
  for (const stage of ['Seed', 'Series A']) {
    const early = rounds.find(r => r.stage === stage);
    assert.ok(early && early.source && !early.announced_on && early.amount == null && !early.currency);
  }
  assert.deepEqual(priced[2].lead_investors, ['Canaan Partners', 'Bioqube Ventures']);
  assert.match(priced[2].note, /co-lead.*disputed/);
  assert.deepEqual(priced[3].lead_investors, ['Pacific Bridge NY', 'Forbion', 'Gilde Healthcare']);
  assert.ok(!priced[3].participants.some(name => name.includes('ATHOS')));
  assert.match(priced[3].note, /US\$153 million.*ATHOS KG.*ATHOS AG/);
  for (const round of priced) {
    const matching = graph.articles.filter(r => r.startup_id === id && r.url === round.source);
    assert.equal(matching.length, 1);
    assert.equal(matching[0].published_on, round.announced_on);
  }
});

test('Attio keeps the 2024 financing separate and the seed currency unknown', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:attio';
  assert.equal(indexCompanies(graph).get(id).country, 'GB');
  const { rounds } = entityDetails(graph, id);
  assert.equal(rounds.length, 4);
  const prices = rounds.filter(x => comparableEvent(x, 'funding'));
  assert.deepEqual(prices.map(r => [r.stage, r.announced_on, r.amount, r.currency]), [
    ['Series A', '2023-03-02', 23500000, 'USD'],
    ['Funding round', '2024-08-28', 33000000, 'USD'],
    ['Series B', '2025-08-26', 52000000, 'USD'],
  ]);
  const seed = rounds.find(r => r.stage === 'Seed');
  assert.equal(seed.announced_on, '2021-11-24');
  assert.equal(seed.lead_investor, 'Point Nine');
  assert.ok(seed.amount == null && !seed.currency);
  assert.match(seed.amount_text, /currency not stated/);
  assert.equal(prices[2].lead_investor, 'GV');
  assert.match(prices[2].note, /cumulative/);
  for (const round of rounds) {
    const matching = graph.articles.filter(r => r.startup_id === id && r.url === round.source);
    assert.equal(matching.length, 1);
    assert.equal(matching[0].published_on, round.announced_on);
  }
});

test('reviewed accelerator-company geography is selectable without promoting the cohort location', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const companies = indexCompanies(graph);
  const byId = new Map(graph.entities.map(row => [row.id, row]));
  const expected = [
    ['co-connect-app', 'AU', '', 'Headquarters', 'Australia', 'https://www.coconnectapp.com/About.dc.html'],
    ['countercurrent', 'AU', 'Sydney', 'Headquarters', 'Sydney, Australia', 'https://au.linkedin.com/company/countercurrent-ai'],
    ['kimia', 'AU', 'Sydney', 'Headquarters', 'Sydney, Australia', 'https://au.linkedin.com/company/kimia-ai'],
    ['gheorg', 'US', 'Hollywood', 'Global headquarters', 'Hollywood, United States', 'https://www.linkedin.com/company/gheorg'],
    ['bower', 'AU', 'Gold Coast', 'Business base', 'Gold Coast, Australia', 'https://bowerlabs.ai/content-hub/bower-google-for-startups-accelerator'],
  ];
  for (const [slug, country, city, label, value, source] of expected) {
    const id = 'startup:' + slug;
    const selected = companies.get(id);
    assert.equal(selected.country, country, id);
    assert.equal(selected.city, city, id);
    assert.equal(Boolean(selected.businessBase), label === 'Business base', id);
    const row = byId.get(id);
    assert.ok(row.profile_facts.some(f => f.label === label && f.value === value && f.source === source), id);
    assert.ok(row.profile_facts.some(f => f.key === 'accelerator-location' || /accelerator cohort/i.test(f.label)), id);
    if (['countercurrent', 'kimia'].includes(slug)) {
      assert.deepEqual(row.socials.map(s => [s.url, s.source]), [[source, source]], id);
    }
  }
  assert.equal(companies.get('startup:blunge').country, '', 'conflicting city signals do not create a selectable headquarters');
});

test('Accelo, AgriDigital and Aidoc company socials preserve exact source relationships', async () => {
  const graph = JSON.parse(await readFile(new URL('../data/graph.json', import.meta.url)));
  const expected = {
    'startup:accelo': [
      ['https://www.linkedin.com/company/accelo', 'https://www.accelo.com/'],
      ['https://www.youtube.com/@AcceloInc', 'https://www.accelo.com/'],
    ],
    'startup:agridigital': [
      ['https://au.linkedin.com/company/agridigital', 'https://au.linkedin.com/company/agridigital'],
      ['https://www.instagram.com/agridigital.global/', 'https://www.agridigital.io/our-team'],
    ],
    'startup:aidoc': [
      ['https://www.linkedin.com/company/aidoc/', 'https://www.aidoc.com/'],
      ['https://twitter.com/aidocmed', 'https://www.aidoc.com/'],
    ],
  };
  for (const [id, socials] of Object.entries(expected)) {
    const company = graph.entities.find(row => row.id === id);
    assert.equal(company.kind, 'startup');
    assert.deepEqual(company.socials.map(row => [row.url, row.source]), socials);
    assert.ok(company.socials.every(row => row.reviewed_at === '2026-12-04'));
  }
});
