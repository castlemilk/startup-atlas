import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {filterCompanies, indexCompanies} from '../web/atlas-exploration.js';
import {gapScopes, inventory, locationReview, regressions} from '../scripts/company-finance-coverage.mjs';
import {comparableEvent, companyFigure, fundingPlotGaps} from '../web/treemap-model.js';

const source = 'https://example.com/evidence';
const company = (id, profile_facts = []) => ({id:`startup:${id}`, kind:'startup', profile_facts});
const fact = (value, label='Headquarters') => ({value,label,source});
const round = (company, id, currency='AUD', extra={}) => ({
  startup_id:`startup:${company}`, id, currency, amount:100, announced_on:'2025-05-01', source, ...extra,
});

test('exact UI predicates reject raw intake location, undated, invalid, unsourced and nonpositive rounds', () => {
  const graph = {
    entities:[company('ready',[fact('Sydney, Australia')]), {...company('raw'),hq_country:'Australia'},
      company('dual',[fact('Sydney, Australia and London, United Kingdom','Co-headquarters')])],
    funding_rounds:[round('ready','ok'), round('ready','fx','USD'), round('raw','bad','AUD',{announced_on:'2025-02-30'}),
      round('raw','undated','AUD',{announced_on:null}), round('raw','unsourced','AUD',{source:'http://example.com'}),
      round('raw','guess','',{amount:10}), round('raw','zero','AUD',{amount:0})],
  };
  const rows = inventory(graph);
  assert.equal(rows.get('startup:ready').country,'AU');
  assert.deepEqual(rows.get('startup:ready').currencies,['AUD','USD']);
  assert.equal(rows.get('startup:raw').country,'');
  assert.ok(rows.get('startup:dual').country);
  assert.deepEqual(gapScopes(rows).map(s=>[s.scope_id,s.uncovered_ids]),[
    ['startup-hq-filter',['startup:raw']], ['startup-plottable-funding',['startup:dual','startup:raw']],
  ]);
});

test('round diagnostics agree with the exact plot predicate without treating event_on as announcement', () => {
  const valid = round('fixture','good');
  const cases = [
    [valid, []],
    [{...valid, announced_on:'2025-02-30'}, ['announced_on']],
    [{...valid, announced_on:'2025-05', event_on:'2025-05-19'}, ['announced_on']],
    [{...valid, amount:'100'}, ['amount']],
    [{...valid, currency:'aud', source:'http://example.com'}, ['currency','source']],
    [{...valid, source:'', amount:0, currency:'', announced_on:null},
      ['announced_on','amount','currency','source']],
  ];
  for (const [event, fields] of cases) {
    assert.deepEqual(fundingPlotGaps(event), fields);
    assert.equal(comparableEvent(event, 'funding'), fields.length === 0);
  }
});

test('new gaps are queue work, not losses; retained profiles cannot silently lose HQ or a currency', () => {
  const seed = company('ready',[fact('Sydney, Australia')]);
  const aud = round('ready','aud'), usd = round('ready','usd','USD');
  const base = inventory({entities:[seed],funding_rounds:[aud,usd]});
  assert.deepEqual(regressions(base,inventory({entities:[seed,company('new')],funding_rounds:[aud,usd]})),[]);
  assert.deepEqual(regressions(base,inventory({entities:[company('ready')],funding_rounds:[usd]})),[
    'startup:ready: no longer has a plottable AUD funding event',
    'startup:ready: no longer selectable by headquarters',
  ]);
});

test('reviewed Australian repairs retain country and distinct reported currencies', () => {
  const map = inventory(JSON.parse(readFileSync(new URL('../data/graph.json',import.meta.url))));
  const coverage = ({country, currencies}) => ({country, currencies});
  assert.deepEqual(coverage(map.get('startup:advanced-navigation')),{country:'AU', currencies:['AUD','USD']});
  assert.deepEqual(coverage(map.get('startup:amber-electric')),{country:'AU', currencies:['AUD','EUR']});
});


test('retained companies leaving their exact country filter are flagged even with a new nonempty facet', () => {
  const asGraph = entity => ({entities:[entity], funding_rounds:[]});
  const au = asGraph(company('atlas-example',[fact('Sydney, Australia')]));
  const visibleInAustralia = graph =>
    filterCompanies(graph.entities, indexCompanies(graph), {countries:['AU']}).map(row=>row.id);
  assert.deepEqual(visibleInAustralia(au), ['startup:atlas-example']);
  for (const [location, label, code] of [
    ['San Francisco, United States','Headquarters','US'],
    ['Sydney, Australia and London, United Kingdom','Co-headquarters','multiple'],
  ]) {
    const next = asGraph(company('atlas-example',[fact(location,label)]));
    assert.deepEqual(visibleInAustralia(next), []);
    assert.deepEqual(regressions(inventory(au),inventory(next)),
      [`startup:atlas-example: headquarters filter changed from AU to ${code}`]);
  }
  const same = asGraph(company('atlas-example',[fact('Melbourne, Australia')]));
  assert.deepEqual(visibleInAustralia(same), visibleInAustralia(au));
  assert.deepEqual(regressions(inventory(au), inventory(same)), []);
  assert.deepEqual(regressions(inventory(asGraph(company('atlas-example'))), inventory(au)), []);
});

test('Airwallex Series D cannot silently disappear while its other USD rounds remain', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const isTarget = r => r.startup_id === 'startup:airwallex' && r.id === 'airwallex-2020-series-d';
  const target = graph.funding_rounds.find(isTarget);
  assert.equal(target.currency, 'USD');
  const before = inventory(graph);
  const remove = {...graph, funding_rounds: graph.funding_rounds.filter(r => !isTarget(r))};
  assert.ok(inventory(remove).get('startup:airwallex').currencies.includes('USD'));
  const expected = [
    'startup:airwallex: no longer has plottable USD funding round airwallex-2020-series-d',
  ];
  assert.deepEqual(regressions(before, inventory(remove)), expected);
  const undated = {...graph, funding_rounds: graph.funding_rounds.map(
    r => isTarget(r) ? {...r, announced_on: null} : r,
  )};
  assert.deepEqual(regressions(before, inventory(undated)), expected);
  const add = {...graph, funding_rounds: [
    ...graph.funding_rounds.map(r => isTarget(r) ? {...r, note: 'More reviewed context'} : r),
    {...target, id: 'nearby-new-usd-round'},
  ]};
  assert.deepEqual(regressions(before, inventory(add)), []);
});

test('a sourced but unplottable earlier round cannot silently vanish from a retained profile', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'airwallex-2017-series-a';
  const original = graph.funding_rounds.find(event => event.id === id);
  assert.equal(original.startup_id, 'startup:airwallex');
  // Replay the reviewed 2 December miss even if a later audit recovers the date.
  const target = {...original, announced_on: null};
  graph.funding_rounds = graph.funding_rounds.map(event => event.id === id ? target : event);
  assert.equal(comparableEvent(target, 'funding'), false);
  const before = inventory(graph);
  const without = graph.funding_rounds.filter(event => event.id !== id);
  const unrelated = {...target, id:'unrelated-airwallex-round', announced_on:'2017-05-01'};
  assert.deepEqual(regressions(before, inventory({...graph, funding_rounds:[...without, unrelated]})),
    ['startup:airwallex: no longer has recorded funding round airwallex-2017-series-a']);
  assert.deepEqual(regressions(before, inventory({...graph,
    funding_rounds:[...without, {...target, startup_id:'startup:canva'}],
  })), ['startup:airwallex: no longer has recorded funding round airwallex-2017-series-a']);
  // The same exact ID can become plottable without being treated as replaced.
  assert.deepEqual(regressions(before, inventory({...graph,
    funding_rounds:[...without, {...unrelated, id}],
  })), []);
  // Identity removal/merge belongs to a different review gate.
  assert.deepEqual(regressions(before, inventory({...graph, funding_rounds:without,
    entities:graph.entities.filter(entity => entity.id !== target.startup_id),
  })), []);
});

test('MGA Thermal and Endua appear in Australia with sourced AUD events, not inferred equity', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const ids = ['startup:endua', 'startup:mga-thermal'];
  const ready = inventory(graph);
  for (const id of ids) {
    assert.equal(ready.get(id).country, 'AU');
    assert.deepEqual(ready.get(id).currencies, ['AUD']);
  }
  const events = graph.funding_rounds.filter(event => ids.includes(event.startup_id));
  assert.deepEqual(events.map(({id, announced_on, amount, stage_normalised}) =>
    [id, announced_on, amount, stage_normalised]).sort(), [
    ['endua-2025-industry-growth-program-ahead-grant', '2025-07-15', 4881900, 'Grant'],
    ['mga-thermal-2021-08-financing', '2021-08-03', 8000000, 'Unknown'],
    ['mga-thermal-2026-03-financing', '2026-03-13', 17000000, 'Unknown'],
  ]);
  assert.ok(events.every(event => comparableEvent(event, 'funding')));
});

test('Rainstick and Totex retain Australian filter membership and plottable AUD awards', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const byId = indexCompanies(graph);
  const inAustralia = filterCompanies(graph.entities, byId, {countries:['AU']});
  const ids = ['startup:rainstick', 'startup:totex-energy'];
  assert.deepEqual(inAustralia.filter(row => ids.includes(row.id)).map(row => row.id).sort(), ids);
  const ready = inventory(graph);
  assert.deepEqual(ready.get(ids[0]).currencies, ['AUD', 'USD']);
  assert.deepEqual(ready.get(ids[1]).currencies, ['AUD']);
  const totex = graph.entities.find(entity => entity.id === ids[1]);
  assert.match(totex.profile_facts.find(f => f.label === 'Operating headquarters').value, /Dallas/);
});

test('ENA grants plot as grants, while AdvanCell has distinct Series C and D events', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const enaId = 'startup:ena-respiratory', advId = 'startup:advancell';
  const rounds = id => graph.funding_rounds.filter(round => round.startup_id === id);
  const record = (id, suffix) => rounds(id).find(round => round.id.endsWith(suffix));
  for (const [suffix, day, amount, stage] of [
    ['2024-cureator-grant', '2024-05-07', 950000, 'Grant'],
    ['2026-biointelect-grant', '2026-09-01', 2980000, 'Grant'],
    ['2025-series-b', '2025-10-22', 34000000, 'Series B'],
  ]) {
    const round = record(enaId, suffix);
    assert.deepEqual([round.announced_on, round.amount, round.currency, round.stage_normalised],
      [day, amount, 'AUD', stage]);
    assert.ok(comparableEvent(round, 'funding'));
  }
  const filtered = filterCompanies(graph.entities, indexCompanies(graph), {countries:['AU']});
  const ena = filtered.find(entity => entity.id === enaId);
  const tile = companyFigure(graph, ena, 'funding', 'AUD');
  assert.equal(tile.event.id, 'ena-respiratory-2026-biointelect-grant');
  assert.equal(tile.event.stage_normalised, 'Grant');
  assert.deepEqual(rounds(advId).map(({announced_on, amount, currency}) => [announced_on, amount, currency]).sort(),
    [['2025-02-03', 112000000, 'USD'], ['2026-07-15', 315000000, 'USD']]);
  assert.deepEqual(record(advId, 'series-c').lead_investors,
    ['SV Health Investors', 'Sanofi Ventures', 'Abingworth', 'SymBiosis']);
  assert.equal(record(advId, 'series-d').lead_investor, 'Ally Bridge Group');
  assert.deepEqual(record(advId, 'series-d').lead_investors, ['Alpha Wave']);
});

test('DHI-AI uses the announced non-equity award, not either BRII contract value', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const registry = JSON.parse(readFileSync(new URL('../data/identity.json', import.meta.url)));
  const id = 'startup:dhi-ai';
  const company = filterCompanies(graph.entities, indexCompanies(graph), {countries:['AU']})
    .find(entity => entity.id === id);
  assert.ok(company);
  assert.deepEqual(registry.entities[id].former_names, ['Eastern Analytica Pty Ltd']);
  assert.deepEqual(graph.edges.filter(edge => edge.kind === 'founded' && edge.to === id)
    .map(edge => edge.from).sort(), ['person:kenn-rodrigues', 'person:ross-pearson']);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.deepEqual(rounds.map(({announced_on, amount, currency, stage_normalised}) =>
    [announced_on, amount, currency, stage_normalised]), [['2023-05-26', 999650, 'AUD', 'Grant']]);
  assert.equal(companyFigure(graph, company, 'funding', 'AUD').value, 999650);
  assert.match(company.profile_facts.find(fact => fact.key === 'brii-feasibility').value,
    /A\$109,993\.40 including GST/);
});

test('Abridge charts five issuer-announced rounds and retains unpriced disclosures separately', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:abridge';
  const company = filterCompanies(graph.entities, indexCompanies(graph), {countries:['US']})
    .find(entity => entity.id === id);
  assert.ok(company);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  const fixture = [
    ['2022-series-a-1', 'Series A-1', '2022-08-11', 12500000],
    ['2023-series-b', 'Series B', '2023-10-26', 30000000],
    ['2024-series-c', 'Series C', '2024-02-23', 150000000],
    ['2025-series-d', 'Series D', '2025-02-17', 250000000],
    ['2025-series-e', 'Series E', '2025-06-24', 300000000],
  ];
  for (const [suffix, stage, day, amount] of fixture) {
    const round = rounds.find(r => r.id === 'abridge-' + suffix);
    assert.deepEqual([round.stage, round.announced_on, round.amount, round.currency],
      [stage, day, amount, 'USD']);
    assert.ok(comparableEvent(round, 'funding'));
  }
  assert.deepEqual(rounds.find(r => r.id === 'abridge-2024-series-c').lead_investors,
    ['Lightspeed Venture Partners', 'Redpoint Ventures']);
  assert.deepEqual(rounds.find(r => r.id === 'abridge-2025-series-d').lead_investors,
    ['Elad Gil', 'IVP']);
  assert.ok(!rounds.some(r => [15000000, 315934583, 318998519].includes(r.amount)));
  assert.match(company.profile_facts.find(f => f.key === 'early-funding-disclosure').value,
    /across its Seed and Series A/);
  assert.match(company.profile_facts.find(f => f.key === 'strategic-investment-2026').value,
    /did not state an amount/);
});

test('Agicap retains France membership and four distinct original-currency rounds', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:agicap';
  const companies = indexCompanies(graph);
  assert.ok(filterCompanies(graph.entities, companies, {countries:['FR']}).some(c => c.id === id));
  assert.ok(!filterCompanies(graph.entities, companies, {countries:['GB','US']}).some(c => c.id === id));
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.deepEqual(rounds.map(r => [r.stage_normalised,r.announced_on,r.amount,r.currency,r.lead_investor]),[
    ['Seed','2019-09-09',2400000,'EUR','BlackFin Capital Partners'],
    ['Series A','2020-05-05',15000000,'EUR','Partech'],
    ['Series B','2021-05-27',100000000,'USD','Greenoaks Capital'],
    ['Series C','2024-11-12',45000000,'EUR','AVP'],
  ]);
  assert.ok(rounds.every(r => comparableEvent(r,'funding') && !r.event_on));
  assert.deepEqual(rounds[1].participants,['BlackFin Capital Partners','Kima Ventures']);
  assert.deepEqual(rounds[2].participants,['BlackFin Capital Partners','Partech']);
});

test('Diraq CTCP grant is non-equity and the CHIPS ceiling is not plottable proceeds', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:diraq';
  const company = graph.entities.find(e => e.id === id);
  const rounds = graph.funding_rounds.filter(r => r.startup_id === id);
  const grant = rounds.find(r => r.id === 'diraq-2025-ctcp-energy-grant');
  assert.deepEqual([grant.stage_normalised,grant.currency,grant.amount,grant.announced_on],
    ['Grant','AUD',500000,'2025-07-23']);
  assert.ok(comparableEvent(grant,'funding'));
  assert.ok(!rounds.some(r => r.amount === 38000000));
  assert.match(company.profile_facts.find(f => f.key === 'chips-rd-award-ceiling').value,/up to US\$38 million/);
});

test('Avarni is selectable in Australia without guessing the 2022 round currency', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:avarni';
  assert.ok(filterCompanies(graph.entities,indexCompanies(graph),{countries:['AU']}).some(c => c.id === id));
  const [earlier,extension] = graph.funding_rounds.filter(r => r.startup_id === id);
  assert.equal(earlier.announced_on,'2022-12-12');
  assert.equal(earlier.stage_normalised,'Unknown');
  assert.match(earlier.amount_text,/currency unspecified/);
  assert.ok(!comparableEvent(earlier,'funding'));
  assert.deepEqual([extension.announced_on,extension.amount,extension.currency,extension.stage_normalised],
    ['2023-11-21',2500000,'AUD','Pre-Seed']);
  assert.equal(extension.stage,'Pre-seed extension');
  assert.ok(comparableEvent(extension,'funding'));
  assert.equal(graph.edges.filter(e => e.kind === 'founded' && e.to === id).length,3);
});

test('Affinity retains three chartable USD rounds and does not invent early round dates', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:affinity';
  const company = filterCompanies(graph.entities,indexCompanies(graph),{countries:['US']})
    .find(c => c.id === id);
  assert.ok(company);
  assert.match(company.profile_facts.find(f => f.key === 'early-financing-history').value,/pre-seed.*later seed/);
  const [a,b,c,...extra] = graph.funding_rounds.filter(r => r.startup_id === id);
  assert.equal(extra.length,0);
  assert.deepEqual([a,b,c].map(r => [r.stage,r.announced_on,r.amount,r.currency]),[
    ['Series A','2017-05-18',13500000,'USD'],
    ['Series B','2019-02-13',26500000,'USD'],
    ['Series C','2021-09-09',80000000,'USD'],
  ]);
  assert.deepEqual(b.lead_investors,['Advance Venture Partners','Sway Ventures']);
  assert.ok([a,b,c].every(r => comparableEvent(r,'funding')));
  assert.equal(graph.edges.filter(e => e.kind === 'founded' && e.to === id).length,3);
  assert.equal(company.socials.length,2);
});

test('Akeneo keeps the priced Seed and B–D rounds separate from the unpriced investment', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const profile = inventory(graph).get('startup:akeneo');
  assert.equal(profile.country, 'FR');
  const rounds = new Map(graph.funding_rounds.filter(x => x.startup_id === 'startup:akeneo').map(x => [x.id, x]));
  const expected = [
    ['2014-seed', 'Seed', '2014-09-23', 'EUR', 1_800_000],
    ['2017-series-b', 'Series B', '2017-03-20', 'EUR', 11_000_000],
    ['2019-series-c', 'Series C', '2019-09-12', 'USD', 46_000_000],
    ['2022-series-d', 'Series D', '2022-03-15', 'USD', 135_000_000],
  ];
  for (const [suffix, stage, date, currency, amount] of expected) {
    const x = rounds.get('akeneo-' + suffix);
    assert.ok(x, suffix);
    assert.deepEqual([x.stage_normalised, x.announced_on, x.currency, x.amount], [stage, date, currency, amount]);
    assert.equal(comparableEvent(x, 'funding'), true);
  }
  const strategic = rounds.get('akeneo-2018-strategic-investment');
  assert.deepEqual([strategic.stage_normalised, strategic.announced_on], ['Unknown', '2018-12-19']);
  assert.deepEqual(strategic.participants, ['Salesforce Ventures', 'Stephan Dietrich']);
  assert.deepEqual(fundingPlotGaps(strategic).sort(), ['amount', 'currency']);
});


test('location review preserves exact facet results and never upgrades legacy or cohort geography', () => {
  const eligible = company('eligible',[fact('Gold Coast, Australia','Business base')]);
  const conflict = company('conflict',[fact('Sydney, Australia'),fact('London, United Kingdom')]);
  const cohort = company('cohort',[fact('Sydney, Australia','Accelerator roster location')]);
  const office = company('office',[fact('Sydney, Australia','Office')]);
  const graph = {
    source_revision:'synthetic-fixture',
    entities:[{...eligible,name:'Bower'}, {...cohort,name:'Co Connect App'},
      {...conflict,name:'Conflicting HQ'}, {...office,name:'Office only'},
      {...company('ambiguous'),name:'Shared'},
      {...company('namesake-one'),name:'Namesake'}, {...company('namesake-two'),name:'Namesake'},
      {...company('unmapped'),name:'Different name',aliases:['Near match']},
      {...company('bad-evidence',[{...fact('Sydney, Australia'),source:'http://example.com/report'}]),name:'Bad evidence'}],
  };
  const research = {startups:[
    {name:'Bower',hq_country:'Australia'},
    {name:'Co Connect App',hq_country:'Australia',hq_city:'Perth',source},
    {name:'Conflicting HQ',hq_country:'Australia',source},
    {name:'Shared',hq_country:'United States'}, {name:'Shared',hq_country:'Australia'},
    {name:'Namesake',hq_country:'Australia'}, {name:'Near match',hq_city:'Sydney',hq_country:'Australia'},
  ]};
  const before = JSON.stringify([graph,research]);
  const report = locationReview(graph, research);
  assert.equal(report.status,'advisory');
  assert.equal(report.graph_source_revision,'synthetic-fixture');
  assert.equal(report.selectable, 1);
  assert.equal(report.eligible_total, 9);
  assert.deepEqual(report.counts, {
    sourced_fact_needs_reconciliation:1,legacy_location_lead:1,ambiguous_overlay:3,no_location_lead:3,
  });
  const byId = new Map(report.rows.map(row => [row.startup_id,row]));
  assert.deepEqual(byId.get('startup:cohort').legacy_location, {city:'Perth',country:'Australia',record_source:source});
  assert.deepEqual(byId.get('startup:conflict').candidate_facts, conflict.profile_facts);
  assert.ok(!byId.has('startup:eligible'));
  assert.equal(byId.get('startup:office').status,'no_location_lead');
  assert.equal(byId.get('startup:ambiguous').legacy_location,undefined);
  assert.deepEqual(report.rows.map(row=>row.startup_id),gapScopes(inventory(graph))[0].uncovered_ids);
  assert.equal(JSON.stringify([graph,research]),before);
});

test('location review rejects invalid overlay shape and duplicate startup IDs', () => {
  const entity = company('duplicate');
  assert.throws(() => locationReview({entities:[entity]},{}), /research overlay/);
  assert.throws(() => locationReview({entities:[entity,entity]},{startups:[]}), /Duplicate startup ID/);
});

test('9fin keeps verified London HQ, priced Series A and B, and primary/secondary evidence distinct', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:9fin';
  const record = graph.entities.find(entity => entity.id === id);
  const rounds = graph.funding_rounds.filter(event => event.startup_id === id);
  const coverage = inventory(graph).get(id);
  assert.equal(coverage.country, 'GB');
  assert.deepEqual(coverage.currencies, ['GBP', 'USD']);
  assert.deepEqual(rounds.filter(event => comparableEvent(event, 'funding')).map(
    ({id, amount, currency, announced_on}) => [id, amount, currency, announced_on]
  ), [
    ['9fin-2021-series-a', 8_000_000, 'GBP', '2021-10-13'],
    ['9fin-2024-series-b', 50_000_000, 'USD', '2024-12-02'],
  ]);
  assert.equal(rounds.length, 5);
  assert.ok(!rounds[0].announced_on);
  assert.ok(rounds.filter(event => /series-a-plus|series-c/.test(event.id)).every(event => event.amount_text && !event.amount && !event.currency));
  assert.ok(record.profile_facts.some(fact => fact.key === 'seed-share-allotment-2019'));
  assert.ok(record.profile_facts.some(fact => fact.key === 'employee-secondary-2026'));
  const primary = record.profile_facts.find(fact => fact.key === 'series-c-primary-allotment-2026-03-20');
  assert.match(primary.value, /£126,629,280\.43 gross for this allotment only/);
});

test('Aiven press-room date is not a second Series C and the extension is incremental', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:aiven';
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.equal(rounds.length, 6);
  assert.deepEqual(rounds.filter(round => round.stage_normalised === 'Series C')
    .map(round => [round.id, round.announced_on, round.amount, round.currency]), [
    ['aiven-2021-series-c', '2021-03-23', 100000000, 'USD'],
    ['aiven-2021-series-c-extension', '2021-10-19', 60000000, 'USD'],
  ]);
  const later = graph.articles.find(article => article.startup_id === id &&
    article.url === 'https://aiven.io/press/aiven-raises-usd100m-series-c-to-expand-global-open-source-innovation');
  assert.equal(later?.published_on, '2021-09-28');
  assert.notEqual(later.kind, 'funding source');
  assert.equal(rounds.filter(round => round.amount === 210000000).length, 1);
  assert.equal(inventory(graph).get(id).country, 'FI');
});

test('Alluxio separates its old company and project names and only charts new capital', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:alluxio';
  const startup = graph.entities.find(entity => entity.id === id);
  assert.deepEqual(startup.profile_facts.map(fact => fact.key), [
    'former-name-tachyon-nexus', 'project-former-name-tachyon',
  ]);
  assert.deepEqual(graph.edges.filter(edge => edge.to === id && edge.kind === 'founded')
    .map(edge => edge.from).sort(), ['person:amelia-wong', 'person:haoyuan-li']);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.deepEqual(rounds.map(round => [round.id, round.announced_on, round.amount, round.currency]), [
    ['alluxio-2015-series-a', '2015-03-17', 7500000, 'USD'],
    ['alluxio-2019-series-b', '2019-01-17', 8500000, 'USD'],
    ['alluxio-2020-series-b-extension', '2020-04-16', 7000000, 'USD'],
    ['alluxio-2021-series-c', '2021-11-16', 50000000, 'USD'],
  ]);
  assert.equal(rounds.at(-1).lead_investor, 'Hillhouse Capital');
  assert.deepEqual(inventory(graph).get(id).currencies, ['USD']);
});

test('Checkr keeps filing-event dates distinct from announcement dates', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:checkr';
  const company = filterCompanies(graph.entities, indexCompanies(graph), {countries:['US']})
    .find(entity => entity.id === id);
  assert.ok(company);
  assert.equal(company.socials.length, 4);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.equal(rounds.length, 5);
  const firstSale = rounds.find(round => round.id === 'checkr-2022-series-e-1');
  assert.deepEqual([firstSale.amount, firstSale.currency, firstSale.event_on],
    [119999991, 'USD', '2022-04-01']);
  assert.match(firstSale.event_on_source, /000192309622000001/);
  assert.ok(!firstSale.announced_on && !comparableEvent(firstSale, 'funding'));
  const seriesC = rounds.find(round => round.id === 'checkr-2018-series-c');
  assert.equal(seriesC.event_on, '2018');
  assert.ok(!seriesC.announced_on && !comparableEvent(seriesC, 'funding'));
  assert.deepEqual(rounds.filter(round => comparableEvent(round, 'funding'))
    .map(round => [round.announced_on, round.amount, round.currency]),
    [['2019-09-18', 160000000, 'USD'], ['2021-09-01', 250000000, 'USD']]);
});

test('CloudBees keeps mixed packages and filing differences out of chart totals', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const company = graph.entities.find(entity => entity.id === 'startup:cloudbees');
  assert.equal(company.socials.length, 4);
  const founder = graph.entities.find(entity => entity.id === 'person:francois-dechery');
  assert.ok(founder.socials.some(link => link.url === 'https://www.linkedin.com/in/francoisdechery/'));
  const rounds = graph.funding_rounds.filter(round => round.startup_id === company.id);
  assert.equal(rounds.length, 9);
  assert.deepEqual(rounds.filter(round => comparableEvent(round, 'funding'))
    .map(round => [round.stage, round.announced_on, round.amount, round.currency]), [
    ['Series B', '2011-07-25', 10500000, 'USD'],
    ['Series C', '2014-03-05', 11200000, 'USD'],
    ['Series F', '2021-12-09', 150000000, 'USD'],
  ]);
  assert.equal(rounds.filter(round => round.stage_normalised === 'Debt').length, 2);
  assert.ok(!rounds.filter(round => round.stage_normalised === 'Debt')
    .some(round => round.amount != null));
  assert.ok(!rounds.some(round => round.id.endsWith('series-d')));
});

test('Cohere charts sourced proceeds without treating the Series E target as money raised', () => {
  const graph = JSON.parse(readFileSync(new URL('../data/graph.json', import.meta.url)));
  const id = 'startup:cohere';
  const index = indexCompanies(graph);
  const company = filterCompanies(graph.entities, index, {countries:['CA']})
    .find(entity => entity.id === id);
  assert.ok(company);
  assert.ok(!filterCompanies(graph.entities, index, {countries:['DE']}).some(entity => entity.id === id));
  assert.equal(company.socials.length, 3);
  const rounds = graph.funding_rounds.filter(round => round.startup_id === id);
  assert.equal(rounds.length, 8);
  assert.deepEqual(rounds.filter(round => comparableEvent(round, 'funding'))
    .map(round => [round.id, round.amount, round.currency, round.announced_on]), [
    ['cohere-2021-series-a', 40_000_000, 'USD', '2021-09-07'],
    ['cohere-2022-series-b', 125_000_000, 'USD', '2022-02-16'],
    ['cohere-2023-series-c', 270_000_000, 'USD', '2023-06-08'],
    ['cohere-2024-series-d', 500_000_000, 'USD', '2024-07-22'],
    ['cohere-2025-august-funding', 500_000_000, 'USD', '2025-08-14'],
  ]);
  const seriesE = rounds.find(round => round.stage_normalised === 'Series E');
  assert.equal(seriesE.announced_on, '2026-10-29');
  assert.match(seriesE.amount_text, /undisclosed; C\$7 billion target/);
  assert.ok(!comparableEvent(seriesE, 'funding'));
  assert.ok(!rounds.some(round => [7_000_000_000, 35_700_000_000].includes(round.amount)));
});

test('Databricks keeps the August equity round, filing and valuation distinct', () => {
  const g = JSON.parse(readFileSync('data/graph.json', 'utf8'));
  const profile = g.entities.find(entity => entity.id === 'startup:databricks');
  const events = g.funding_rounds.filter(event => event.startup_id === profile.id);
  assert.equal(events.length, 1);
  const [event] = events;
  assert.equal(event.announced_on, '2026-08-13');
  assert.equal(event.event_on, '2026-08-12');
  assert.match(event.event_on_source, /000158746826000002/);
  assert.equal(event.lead_investor, 'Coatue');
  assert.ok(event.participants.includes('Sixth Street Growth'));
  assert.equal(event.amount, 5e9);
  assert.equal(event.currency, 'USD');
  assert.equal(event.valuation, 190e9);
  assert.equal(event.valuation_currency, 'USD');
  assert.equal(profile.latest_value.amount, 190e9);
  assert.equal(profile.latest_value.basis, 'announced_valuation');
  assert.equal(companyFigure(g,profile,'funding','USD').value, 5e9);
  assert.equal(companyFigure(g,profile,'valuation','USD').value, 190e9);
  assert.ok(profile.profile_facts.some(fact => fact.key === 'strategic-2026-sec-equity'
    && fact.value.includes('US$4,999,997,255')));
});
