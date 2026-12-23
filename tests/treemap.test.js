import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {companyContext, cohort, cohortNames, comparableEvent, currencies, makeView, formatValue, treemap} from '../web/treemap-model.js';
import * as model from '../web/treemap-model.js';
import {indexCompanies} from '../web/atlas-exploration.js';
const company = (id, name=id, founded_year) => ({id, kind:'startup', name, founded_year});
const event = (id, startup_id, announced_on, value, currency='USD', extra={}) => ({id, startup_id, announced_on, amount:value, valuation:value, currency, valuation_currency:currency, source:'https://example.com/evidence', ...extra});
const graph = {entities:[company('a','Alpha',2013),company('b','Beta',0),company('c','Gamma',2005),{id:'person:a',kind:'person',name:'Not a company'}], funding_rounds:[event('a-old','a','2020-01-01',10),event('a-new','a','2025-01-01',20),event('a-aud','a','2026-01-01',200,'AUD'),event('b-text','b','2026-02-01',null),event('c-aud','c','2022-01-01',30,'AUD')]};
test('selects one latest eligible event per company and keeps currencies separate',()=>{
  const usd=makeView(graph,{metric:'valuation',currency:'USD'});
  assert.equal(usd.rows.length,1);assert.equal(usd.rows[0].event.id,'a-new');assert.equal(usd.total,20);assert.equal(usd.rows[0].newerUnplotted,true);
  assert.equal(usd.filteredCount,3);assert.deepEqual(usd.missing.map(item=>item.id),['b','c']);
  const aud=makeView(graph,{metric:'funding',currency:'AUD'});assert.equal(aud.total,230);assert.equal(aud.rows.length,2);
  assert.deepEqual(currencies(graph,'valuation'),['AUD','USD']);
});
test('unknown, zero, text, non-finite, undated or unsourced amounts are never plotted',()=>{
  for(const patch of [{amount:0},{amount:-1},{amount:NaN},{amount:Infinity},{amount:'20'},{currency:''},{currency:'usd'},{announced_on:''},{announced_on:'2026-99-99'},{announced_on:'2026-02-30'},{source:'javascript:alert(1)'},{source:null}]){
    assert.equal(comparableEvent(event('e','a','2025-01-01',20,'USD',patch),'funding'),false,JSON.stringify(patch));
  }
  assert.equal(comparableEvent(event('e','a','2025-01-01',20,'USD',{valuation_currency:''}),'valuation'),false);
});
test('a newer text-only amount never replaces or pretends to be an older numeric amount',()=>{
  const view=makeView({...graph,funding_rounds:[event('old','a','2021-07-27',450e6),event('new','a','2025-09-10',null,'USD',{amount_text:'$1 billion; currency not explicit'})]},{metric:'funding'});
  assert.equal(view.rows[0].value,450e6);assert.equal(view.rows[0].event.id,'old');assert.equal(view.rows[0].newerUnplotted,true);
});
test('company count, unknown founding years, search and grouping are grounded',()=>{
  const view=makeView(graph,{metric:'companies'});assert.equal(view.total,3);assert.equal(view.missing.length,0);assert.ok(view.rows.every(row=>row.value===1));
  assert.equal(cohort(company('x','x',0)),'Not recorded');assert.equal(cohort(company('x','x',2015)),'2010s');
  assert.equal(makeView(graph,{metric:'companies',period:'Not recorded'}).rows[0].id,'b');
  assert.equal(makeView(graph,{metric:'companies',query:'alPhA'}).rows[0].id,'a');
  assert.equal(makeView(graph,{metric:'companies',query:'nothing'}).rows.length,0);
  assert.equal(view.groups.reduce((s,g)=>s+g.value,0),3);
});
test('groups the filtered population by sourced classification and keeps unknown companies in the totals', () => {
  const dimensions = new Map([
    ['a', {country:'AU', city:'Perth', sector:'Software', stage:'Series A'}],
    ['b', {country:'GB', city:'Perth', sector:'Software'}],
    ['c', {}],
  ]);
  const sectors = makeView(graph, {metric:'funding', group:'sector', dimensions});
  assert.deepEqual(sectors.groups.map(group => [group.name,group.count,group.children.length,group.value]), [
    ['Software',2,1,20], ['Sector not recorded',1,0,0],
  ]);
  const cities = makeView(graph, {metric:'companies', group:'city', dimensions});
  assert.deepEqual(cities.groups.map(group => group.name).sort(), ['City not recorded','Perth, Australia','Perth, United Kingdom']);
  const stages = makeView(graph, {metric:'companies', group:'stage', dimensions, companies:graph.entities.slice(0,2)});
  assert.deepEqual(stages.groups.map(group => [group.name,group.count]), [['Series A',1],['Stage not recorded',1]]);
  const countries = makeView(graph, {metric:'companies', group:'country', dimensions});
  assert.deepEqual(countries.groups.map(group => group.id).sort(), ['AU','GB','unknown']);
});
test('preserves explicit zero and undisclosed funding outside the proportional layout', () => {
  const view = makeView({...graph,funding_rounds:[
    event('zero','a','2020-01-01',0,'AUD'),
    event('undisclosed','b','2025-01-01',null,'AUD',{amount_text:'Amount not disclosed'}),
  ]}, {metric:'funding',currency:'AUD'});
  assert.deepEqual(view.rows, []);
  assert.equal(view.filteredCount, 3);
  assert.equal(view.missingFigures.get('a').reason, 'recorded-zero');
  assert.equal(view.missingFigures.get('a').event.announced_on, '2020-01-01');
  assert.equal(view.missingFigures.get('b').reason, 'undisclosed');
  assert.equal(view.missingFigures.get('c').reason, 'unknown');
});
test('same-date ties and input order produce deterministic layouts and event choices',()=>{
  const rounds=[event('z','a','2025-01-01',40),event('a','a','2025-01-01',20)];
  assert.equal(makeView({...graph,funding_rounds:rounds}).rows[0].event.id,'a');
  const items=[{id:'z',value:10},{id:'a',value:10},{id:'b',value:30}];
  assert.deepEqual(treemap(items,100,100),treemap(items.toReversed(),100,100));
});
test('treemap conserves weighted area, does not overlap and stays in bounds',()=>{
  for(const [width,height] of [[1000,510],[350,440],[1,1],[37,920]]) for(const values of [[1],[40,11,3.15],Array(46).fill(1),[100000,100,1,.01]]){
    const total=values.reduce((a,b)=>a+b,0), tiles=treemap(values.map((value,i)=>({id:String(i),value})),width,height);
    for(const t of tiles){assert.ok(t.x>=-1e-7&&t.y>=-1e-7&&t.x+t.width<=width+1e-7&&t.y+t.height<=height+1e-7);assert.ok(Math.abs(t.width*t.height/(width*height)-t.value/total)<1e-8);}
    for(let i=0;i<tiles.length;i++)for(let j=i+1;j<tiles.length;j++){const a=tiles[i],b=tiles[j];assert.ok(a.x+a.width<=b.x+1e-7||b.x+b.width<=a.x+1e-7||a.y+a.height<=b.y+1e-7||b.y+b.height<=a.y+1e-7);}
  }
  assert.deepEqual(treemap([],100,100),[]);assert.deepEqual(treemap([{id:'x',value:0}],100,100),[]);assert.deepEqual(treemap([{id:'x',value:1}],0,100),[]);
});
test('nested groups preserve each company’s original share of the total area', () => {
  const view = makeView(graph, {metric:'funding',currency:'AUD',group:'country',dimensions:new Map([
    ['a',{country:'AU'}], ['b',{country:'GB'}], ['c',{country:'US'}],
  ])});
  const width = 640, height = 475;
  const groups = model.groupedTreemap(view.groups, width, height);
  assert.deepEqual(groups.map(group => group.id), ['AU','US']);
  for (const group of groups) for (const tile of group.tiles) {
    assert.ok(Math.abs(tile.width * tile.height / (width * height) - tile.value / view.total) < 1e-8);
  }
});
test('editorial group headings preserve relative company areas in mosaic and city layouts', () => {
  const groups = [
    {id:'a', value:100, children:[{id:'a-1',value:75},{id:'a-2',value:25}]},
    {id:'b', value:40, children:[{id:'b-1',value:40}]},
  ];
  for (const stacked of [false,true]) {
    const chart = model.groupedTreemap(groups,600,480,{heading:36,stacked});
    const tiles = chart.flatMap(group => group.tiles);
    const area = tile => tile.width * tile.height;
    const total = tiles.reduce((sum,tile) => sum + area(tile),0);
    assert.ok(chart.every(group => group.headingHeight > 0 && group.tiles.every(tile => tile.y >= group.headingHeight)));
    assert.ok(tiles.every(tile => Math.abs(area(tile)/total - tile.value/140)<1e-8));
    if (stacked) assert.ok(chart.every(group => group.width===600 && group.headingHeight===36));
  }
});
test('colour uses stable categories and ages only full, valid fact review dates', () => {
  const companies = graph.entities.slice(0,3);
  const dimensions = new Map([
    ['a',{country:'AU',sector:'Software',newestFactReview:'2026-10-20'}],
    ['b',{country:'NZ',sector:'Software',newestFactReview:'2026-09'}],
    ['c',{country:'AU',sector:'Energy',newestFactReview:'2026-07-01'}],
  ]);
  const sector = model.colourEncoding('sector',companies,dimensions);
  assert.equal(sector.forCompany(companies[0]).name,'Software');
  assert.equal(sector.forCompany(companies[0]).fill,sector.forCompany(companies[1]).fill);
  assert.notEqual(sector.forCompany(companies[0]).fill,sector.forCompany(companies[2]).fill);
  const country = model.colourEncoding('country',companies,dimensions);
  assert.equal(country.forCompany(companies[0]).fill,country.forCompany(companies[2]).fill);
  assert.deepEqual(country.entries,model.colourEncoding('country',companies.toReversed(),dimensions).entries);
  const freshness = model.colourEncoding('freshness',companies,dimensions,'2026-11-20');
  assert.equal(freshness.forCompany(companies[0]).name,'31–90 days');
  assert.equal(freshness.forCompany(companies[1]).name,'Review date not recorded');
  assert.equal(freshness.forCompany(companies[2]).name,'91–180 days');
  assert.ok(freshness.entries.some(entry => entry.fill===freshness.forCompany(companies[2]).fill));
});
test('money is explicitly currency-labelled and count has no money formatting',()=>{
  assert.equal(formatValue(40e9,'valuation',null),'40B');
  assert.equal(formatValue(40e9,'valuation','USD'),'USD 40B');assert.equal(formatValue(1,'companies','USD'),'1 company');
});
test('current graph exposes honest coverage without multiplying valuations across rounds',async()=>{
  const published=JSON.parse(await readFile('data/graph.json','utf8'));
  const view=makeView(published,{metric:'valuation',currency:'USD'});
  assert.equal(view.rows.find(row=>row.id==='startup:airwallex').value,11e9);
  assert.equal(view.rows.find(row=>row.id==='startup:canva').value,40e9);
  assert.equal(view.rows.length+view.missing.length,published.entities.filter(entity=>entity.kind==='startup').length);
  assert.equal(new Set(view.rows.map(row=>row.id)).size,view.rows.length);
});

test('cohort palette keys are stable across entity ordering and financial filtering',()=>{
  assert.deepEqual(cohortNames(graph),['2000s','2010s','Not recorded']);
  assert.deepEqual(cohortNames({...graph,entities:graph.entities.toReversed()}),cohortNames(graph));
});


test('company context preserves separate funding and valuation observations without market-cap inference',()=>{
  const context=companyContext(graph,graph.entities[0],'USD');
  assert.deepEqual(context.figures.map(item=>[item.metric,item.row?.value]),[['funding',20],['valuation',20],['market-cap',undefined]]);
  assert.equal(Object.hasOwn(context,'marketCap'),false);
  assert.equal(companyContext(graph,graph.entities[1],'USD').figures[0].row,null);
});

test('public market cap selects the latest eligible close per currency and keeps missing companies off the map',()=>{
  const quote = (startup_id,amount,observed_on='2026-11-19',currency='USD') =>
    ({startup_id,amount,observed_on,currency,ticker:startup_id.toUpperCase(),exchange:'NYSE',source:'https://example.com/quote'});
  const data = {
    version:1,
    technology:{
      a:{type:'Quantum technology',detail:'Builds quantum processors.',source:'https://example.com/product'},
      b:{type:'Business software',detail:'Builds automation tools.',source:'https://example.com/product'},
      c:{type:'Guess',detail:'Unsourced.',source:'http://example.com/product'},
    },
    market_caps:[
      quote('a',100,'2026-10-06'), quote('a',480), quote('a',900,'2026-11-20','GBP'), quote('b',240),
      {...quote('c',700),calculation:{close:5,shares:50,shares_as_of:'2026-11-19',shares_source:'https://example.com/shares'}},
      quote('a',0), quote('missing',1500), quote('b',400,'2026-02-30'), quote('b',700),
    ],
  };
  const {marketCaps,technology} = model.indexTreemapEvidence(graph,data);
  const dimensions = new Map([...technology].map(([id,fact])=>[id,{technology:fact.type}]));
  assert.deepEqual(currencies(graph,'market-cap',marketCaps),['GBP','USD']);
  const usd = makeView(graph,{metric:'market-cap',currency:'USD',group:'technology',marketCaps,dimensions});
  assert.deepEqual(usd.rows.map(row=>[row.id,row.value,row.groupName]),[
    ['a',480,'Quantum technology'], ['b',240,'Business software'],
  ]);
  assert.deepEqual(usd.missing.map(entity=>entity.id),['c']);
  assert.equal(usd.rows[0].newerUnplotted,true);
  const tiles = model.groupedTreemap(usd.groups,900,420,{heading:40}).flatMap(group=>group.tiles);
  const areas = new Map(tiles.map(tile=>[tile.id,tile.width*tile.height]));
  assert.ok(Math.abs(areas.get('a')/areas.get('b')-2)<1e-8);
  assert.equal(makeView(graph,{metric:'market-cap',currency:'GBP',marketCaps}).missingFigures.get('b').reason,'not-comparable');
  assert.equal(makeView(graph,{metric:'companies',group:'technology',dimensions}).groups.at(-1).name,'Technology type not recorded');
});

test('company value uses the verified ownership basis and latest sourced figure in one currency',()=>{
  const market = (id,amount,observed_on) => ({startup_id:id,amount,observed_on,currency:'USD',ticker:id.toUpperCase(),exchange:'NYSE',source:'https://example.com/market'});
  const owner = status => ({status,observed_on:'2026-11-20',detail:'Ownership receipt.',source:'https://example.com/ownership'});
  const supplemental = {...event('b-valuation','b','2026-10-08',15),stage:'Secondary share sale',approximate:true};
  const fixture = {...graph,
    entities:[...graph.entities,company('d'),company('e'),company('f')],
    funding_rounds:[...graph.funding_rounds,event('d-usd','d','2025-01-02',30),event('d-aud','d','2026-01-02',60,'AUD'),event('e-private','e','2024-01-01',1000),event('f-unsure','f','2026-01-01',5000)],
  };
  const evidence = model.indexTreemapEvidence(fixture,{
    version:1, ownership:{a:owner('public'),b:owner('private'),c:owner('public'),d:owner('private'),e:owner('subsidiary'),f:{...owner('private'),source:'http://example.com/guess'}},
    market_caps:[market('a',28,'2026-11-19'),market('a',30,'2026-11-20'),market('b',200,'2026-11-20')],
    private_valuations:[supplemental,{...supplemental,valuation:80}, {...supplemental,id:'undated',announced_on:''}],
  });
  assert.equal(evidence.privateValuations.length,1);
  const companyValues = model.indexCompanyValues(fixture,evidence);
  const dimensions = new Map([['a',{technology:'Quantum technology'}],['b',{technology:'Business software'}]]);
  const usd = makeView(fixture,{metric:model.COMPANY_VALUE,currency:'USD',group:'technology',companyValues,dimensions});
  assert.deepEqual(usd.rows.map(row=>[row.id,row.basis,row.value]),[['a','market-cap',30],['b','valuation',15]]);
  assert.equal(usd.rows[0].event.observed_on,'2026-11-20');
  assert.equal(usd.rows[1].event.approximate,true);
  assert.deepEqual([...usd.missingFigures].map(([id,figure])=>[id,figure.reason]),[
    ['c','value-not-recorded'],['d','different-currency'],['e','not-standalone'],['f','ownership-not-recorded'],
  ]);
  assert.equal(usd.missingFigures.get('d').currency,'AUD');
  assert.deepEqual(currencies(fixture,model.COMPANY_VALUE,evidence.marketCaps,companyValues),['AUD','USD']);
  assert.deepEqual(makeView(fixture,{metric:model.COMPANY_VALUE,currency:'AUD',companyValues}).rows.map(row=>[row.id,row.value]),[['d',60]]);
  assert.equal(model.companyFigure(fixture,fixture.entities[1],model.COMPANY_VALUE,'USD',evidence.marketCaps,companyValues).event.id,supplemental.id);
});

test('reviewed treemap evidence matches published identities and market-cap calculations',async()=>{
  const published = JSON.parse(await readFile('data/graph.json','utf8'));
  const evidence = JSON.parse(await readFile('data/treemap-evidence.json','utf8'));
  const indexed = model.indexTreemapEvidence(published,evidence);
  const {technology,marketCaps,ownership,privateValuations} = indexed;
  assert.equal(technology.size,Object.keys(evidence.technology).length);
  assert.equal(marketCaps.length,evidence.market_caps.length);
  assert.equal(ownership.size,Object.keys(evidence.ownership).length);
  assert.equal(privateValuations.length,evidence.private_valuations.length);
  assert.equal(technology.get('startup:psiquantum').type,'Quantum technology');
  assert.ok(new Set([...technology.values()].map(fact=>fact.type)).size>=10);
  const usd = makeView(published,{metric:'market-cap',currency:'USD',marketCaps});
  assert.ok(usd.rows.some(row=>row.id==='startup:wise'));
  assert.ok(usd.rows.some(row=>row.id==='startup:uipath'));
  const values = model.indexCompanyValues(published,indexed);
  assert.equal(values.get('startup:wise').basis,'market-cap');
  assert.equal(values.get('startup:revolut').basis,'valuation');
  assert.equal(values.get('startup:eucalyptus').reason,'not-standalone');
});
test('context requires founder direction, person identity and HTTPS evidence; deduplicates without mutating',()=>{
  const person={id:'p',kind:'person',name:'Founder',logo:'https://example.com/photo',logo_source:'https://example.com/team',socials:[{label:'LinkedIn',url:'https://example.com/profile',source:'https://example.com/team'}]};
  const edge={from:'p',to:'a',kind:'founded',source:'https://example.com/team'};
  const g={...graph,entities:[...graph.entities,person],edges:[edge,edge,{...edge,kind:'team_member'},{...edge,from:'a',to:'p'}]};
  const before=JSON.stringify(g),context=companyContext(g,g.entities[0]);
  assert.equal(context.founders.length,1);assert.equal(context.founders[0].person.logo,person.logo);assert.equal(context.founders[0].socials.length,1);assert.equal(JSON.stringify(g),before);
  assert.equal(companyContext({...g,edges:[{...edge,source:'javascript:bad'}]},g.entities[0]).founders.length,0);
});
test('unsourced portraits, facts and social handles never acquire invented evidence',()=>{
  const entity={...graph.entities[0],profile_facts:[{label:'Team',value:'100',source:'https://example.com/report'},{label:'Guess',value:'999',source:''}],socials:[{label:'Bad',url:'https://example.com/user',source:''}]};
  const g={...graph,entities:[entity,{id:'p',kind:'person',name:'Founder',logo:'https://example.com/photo'}],edges:[{from:'p',to:'a',kind:'founded',source:'https://example.com/team'}]};
  const context=companyContext(g,entity);assert.equal(context.facts.length,1);assert.equal(context.socials.length,0);assert.equal(context.founders[0].person.logo,'');
});

test('company context carries the derived value, listing and full valuation history (#414b)', () => {
  const entity = {id:'a', kind:'startup', name:'Alpha',
    latest_value:{amount:20, currency:'USD', amount_usd:20, as_of:'2025-01-01', basis:'last_round_post_money', approximate:false, source:'https://example.com/evidence'},
    listing:{status:'public', exchange:'NYSE', ticker:'ALP'}};
  const g = {entities:[entity], edges:[], funding_rounds:graph.funding_rounds};
  const privateValuations = [{id:'a-sec', startup_id:'a', announced_on:'2024-06-01', stage:'Secondary sale', valuation:15, valuation_currency:'USD', source:'https://example.com/secondary', approximate:true}];
  const marketCaps = [{startup_id:'a', observed_on:'2026-01-15', amount:25, currency:'USD', source:'https://example.com/cap', exchange:'NYSE', ticker:'ALP'}];
  const context = companyContext(g, entity, 'USD', marketCaps, privateValuations);
  assert.equal(context.value.amount, 20);
  assert.deepEqual(context.listing, {status:'public', exchange:'NYSE', ticker:'ALP'});
  // Newest first across all three stores; the AUD round is a separate currency observation and still history.
  assert.deepEqual(context.valueHistory.map(entry => entry.date), ['2026-01-15','2026-01-01','2025-01-01','2024-06-01','2020-01-01']);
  assert.equal(context.valueHistory[0].basis, 'listed_market_cap');
  assert.equal(context.valueHistory[0].ticker, 'ALP');
  assert.equal(context.valueHistory[1].basis, 'announced_valuation');
  assert.equal(context.valueHistory[3].basis, 'secondary_sale');
  assert.equal(context.valueHistory[3].approximate, true);
  const bare = companyContext(g, {id:'b', kind:'startup', name:'Beta'}, 'USD');
  assert.equal(bare.value, null);
  assert.equal(bare.listing, null);
  assert.deepEqual(bare.valueHistory, []);
});

test('tile ticker shows only for listed tiles large enough for the extra line',()=>{
  const listed={basis:'market-cap',event:{ticker:'PATH',exchange:'NYSE'},width:128,height:236};
  assert.equal(model.tileTicker(listed),'NYSE: PATH');
  assert.equal(model.tileTicker({...listed,width:100,height:96}),'NYSE: PATH');
  assert.equal(model.tileTicker({...listed,width:99}),'');
  assert.equal(model.tileTicker({...listed,height:95}),'');
  assert.equal(model.tileTicker({...listed,basis:'valuation'}),'');
  assert.equal(model.tileTicker({...listed,event:{}}),'');
  assert.equal(model.tileTicker({...listed,event:undefined}),'');
  assert.equal(model.tileTicker(null),'');
});

test('published listed companies keep their tickers at desktop board sizes (#414b regression)',async()=>{
  const published=JSON.parse(await readFile('data/graph.json','utf8'));
  const evidence=JSON.parse(await readFile('data/treemap-evidence.json','utf8'));
  const indexed=model.indexTreemapEvidence(published,evidence);
  const companyValues=model.indexCompanyValues(published,indexed);
  const dimensions=indexCompanies(published,indexed.technology);
  const companies=published.entities.filter(entity=>entity.kind==='startup');
  const view=makeView(published,{metric:model.COMPANY_VALUE,currency:'USD',group:'technology',dimensions,companies,marketCaps:indexed.marketCaps,companyValues});
  // The default company-value board groups tiles into narrow columns; the two
  // listed tiles lay out ~105-160px wide, below the original 132px gate.
  for(const [width,height] of [[1400,580],[1200,520]]) {
    const tiles=new Map(model.groupedTreemap(view.groups,width,height,{heading:44}).flatMap(group=>group.tiles).map(tile=>[tile.id,tile]));
    assert.equal(model.tileTicker(tiles.get('startup:uipath')),'NYSE: PATH',`UiPath ticker at ${width}x${height}`);
    assert.equal(model.tileTicker(tiles.get('startup:wise')),'Nasdaq: WSE',`Wise ticker at ${width}x${height}`);
    assert.equal(model.tileTicker(tiles.get('startup:revolut')),'','Private companies carry no ticker');
  }
});

test('founder index applies the context evidence rules and derives initials (#415)',()=>{
  const photo={id:'p1',kind:'person',name:'Ada Lovelace',logo:'https://example.com/ada.png',logo_source:'https://example.com/team'};
  const bare={id:'p2',kind:'person',name:'Grace Brewster Hopper',logo:'https://example.com/grace.png'};
  const plain={id:'p3',kind:'person',name:'Nik Storonsky',logo:'',logo_source:''};
  const g={entities:[company('a','Alpha',2013),photo,bare,plain],edges:[
    {from:'p1',to:'a',kind:'founded',source:'https://example.com/team'},
    {from:'p1',to:'a',kind:'founded',source:'https://example.com/team'},
    {from:'p2',to:'a',kind:'founded',source:'https://example.com/team'},
    {from:'p3',to:'a',kind:'founded',source:'https://example.com/team'},
    {from:'p1',to:'a',kind:'team_member',source:'https://example.com/team'},
    {from:'p1',to:'a',kind:'founded',source:'javascript:bad'},
    {from:'a',to:'p1',kind:'founded',source:'https://example.com/team'},
  ]};
  const founders=model.indexFounders(g).get('a');
  assert.deepEqual(founders.map(founder=>founder.id),['p1','p2','p3'],'one entry per founder, edge order, duplicates and wrong kinds/directions excluded');
  assert.equal(founders[0].photo,photo.logo,'photo carried when image and source are both HTTPS');
  assert.equal(founders[0].initials,'AL');
  assert.equal(founders[1].photo,'','a portrait URL without a recorded source is never shown');
  assert.equal(founders[1].initials,'GB','initials use the first two name words');
  assert.equal(founders[2].photo,'');
  assert.equal(founders[2].initials,'NS');
  assert.equal(model.indexFounders(g).has('p1'),false,'people never key the index');
});

test('founder index covers the published graph without inventing photos (#415)',async()=>{
  const published=JSON.parse(await readFile('data/graph.json','utf8'));
  const index=model.indexFounders(published);
  const entities=new Map(published.entities.map(row=>[row.id,row]));
  const isHttps=value=>typeof value==='string' && /^https:\/\//i.test(value);
  const expected=new Map();
  for (const edge of published.edges.filter(row=>row.kind==='founded' && isHttps(row.source))) {
    const person=entities.get(edge.from);
    if (person?.kind!=='person' || entities.get(edge.to)?.kind!=='startup') continue;
    expected.set(edge.to+'|'+edge.from, isHttps(person.logo) && isHttps(person.logo_source));
  }
  const actual=new Map();
  for (const [company, people] of index) {
    for (const founder of people) {
      const key=company+'|'+founder.id;
      assert.ok(!actual.has(key), 'no duplicate founder entries');
      actual.set(key, Boolean(founder.photo));
    }
  }
  assert.deepEqual(actual,expected,'all and only sourced founder joins and portraits from this revision are reflected');
  assert.equal(index.get('startup:cloudflare').find(founder=>founder.id==='person:michelle-zatlyn').photo,
    './assets/portraits/michelle-zatlyn.png');
  assert.deepEqual(index.get('startup:terria').map(founder=>[founder.initials,founder.photo]).sort(),[['AB','./assets/portraits/ana-belgun.png'],['AS','./assets/portraits/amber-standley.png']]);
  assert.deepEqual(index.get('startup:co-connect-app').map(founder=>[founder.initials,founder.photo]),[['EB','']]);
  assert.deepEqual(index.get('startup:tiliter').map(founder=>[founder.initials,founder.photo]).sort(),[['CS',''],['MH',''],['MK','./assets/portraits/martin-karafilis.png']]);
  assert.deepEqual(index.get('startup:kimia').map(founder=>[founder.initials,founder.photo]).sort(),[['FM',''],['SA','']]);
  assert.deepEqual(index.get('startup:countercurrent').map(founder=>[founder.initials,founder.photo]),[['SK','./assets/portraits/shane-keating.png']]);
  assert.deepEqual(index.get('startup:blunge').map(founder=>[founder.initials,founder.photo]).sort(),[['MN',''],['PS','./assets/portraits/petro-salema.png'],['SD',''],['TC','']]);
  assert.deepEqual(index.get('startup:rainstick').map(founder=>[founder.initials,founder.photo]).sort(),[['DL','./assets/portraits/darryl-lyons.png'],['MB','./assets/portraits/mic-black.png']]);
  assert.deepEqual(index.get('startup:rossops').map(founder=>[founder.initials,founder.photo]).sort(),[['JW','./assets/portraits/joshua-wyllie.png'],['LE','./assets/portraits/lo-c-estier.png']]);
  assert.deepEqual(index.get('startup:baseten').map(founder=>[founder.initials,founder.photo]).sort(),[['AH','./assets/portraits/amir-haghighat.png'],['PG','./assets/portraits/pankaj-gupta.png'],['PH','./assets/portraits/phil-howes.png'],['TS','./assets/portraits/tuhin-srivastava.png']]);
  assert.deepEqual(index.get('startup:bioticsai').map(founder=>[founder.initials,founder.photo]).sort(),[['CS','./assets/portraits/chaskin-saroff.png'],['HE','./assets/portraits/hisham-elgammal.png'],['RB','./assets/portraits/robhy-bustami.png'],['SK','./assets/portraits/salman-khan.png']]);
  assert.deepEqual(index.get('startup:partly').map(founder=>[founder.initials,founder.photo]).sort(),[['EJ',''],['LF','./assets/portraits/levi-fawcett.png'],['MS',''],['NT','./assets/portraits/nathan-taylor.png']]);
  assert.deepEqual(index.get('startup:akeneo').map(founder=>[founder.initials,founder.photo]).sort(),[['BJ','./assets/portraits/benoit-jacquemont.png'],['FD','./assets/portraits/frederic-de-gombert.png'],['ND','./assets/portraits/nicolas-dupont.png'],['YK','./assets/portraits/yoav-kutner.png']]);
  assert.deepEqual(index.get('startup:facere-ai').map(founder=>[founder.initials,founder.photo]),[['BR',''],['VH','./assets/portraits/victor-huang.png']]);
  assert.deepEqual(index.get('startup:originsnext').map(founder=>[founder.initials,founder.photo]).sort(),[['KS','./assets/portraits/kon-stormozhev.png'],['LP','./assets/portraits/laszlo-peter.png'],['MS','./assets/portraits/max-soyref.png'],['TS','./assets/portraits/tristan-shannon.png']]);
  assert.deepEqual(index.get('startup:bower').map(founder=>[founder.initials,founder.photo]).sort(),[['DL','./assets/portraits/david-lyon.png'],['JB','./assets/portraits/james-boysons.png'],['MM','./assets/portraits/michelle-macrae.png'],['RJ','./assets/portraits/renaud-joannes-boyau.png']]);
  assert.deepEqual(index.get('startup:totex-energy').map(founder=>[founder.initials,founder.photo]).sort(),[['BR','./assets/portraits/berlin-raj.png'],['BR','./assets/portraits/bosco-raj.png'],['MB','./assets/portraits/mailys-baerg.png']]);
  assert.deepEqual(index.get('startup:merchmix').map(founder=>[founder.initials,founder.photo]).sort(),[['AB','./assets/portraits/aneesh-bond.png'],['NB','./assets/portraits/nicola-bond.png']]);
  assert.deepEqual(index.get('startup:eyes-of-ai').map(founder=>[founder.initials,founder.photo]).sort(),[['KL',''],['SL','']]);
  assert.deepEqual(index.get('startup:gheorg').map(founder=>[founder.initials,founder.photo]).sort(),[['DL','./assets/portraits/dana-l-klein.png'],['LM','./assets/portraits/louise-metcalf.png']]);
  const canva=index.get('startup:canva');
  assert.deepEqual(canva.map(founder=>founder.initials),['CA','CO','MP']);
  assert.ok(canva.every(founder=>founder.photo.endsWith('.png')));
  assert.ok(index.get('startup:superstat').every(founder=>founder.photo===''),'companies without recorded portraits fall back to initials');
});

test('tile founders render only on tiles large enough for the extra row (#415)',()=>{
  const founders=[{id:'p1',name:'Ada Lovelace',initials:'AL',photo:''}];
  assert.equal(model.tileFounders({width:128,height:236},founders),founders);
  assert.equal(model.tileFounders({width:100,height:120},founders),founders);
  assert.equal(model.tileFounders({width:72,height:120},founders),founders,'a circle row fits from 72px wide; height is the binding constraint');
  assert.deepEqual(model.tileFounders({width:71,height:120},founders),[]);
  assert.deepEqual(model.tileFounders({width:100,height:119},founders),[]);
  assert.deepEqual(model.tileFounders({width:400,height:400},[]),[]);
  assert.deepEqual(model.tileFounders({width:400,height:400},undefined),[]);
  assert.deepEqual(model.tileFounders(null,founders),[]);
});

test('hairline strips are classified by their long axis (Synthesia, 23 Dec 2026)',()=>{
  assert.equal(model.tileStrip({width:40.1,height:366.3}),'y','a tall 9:1 strip reads down its long axis');
  assert.equal(model.tileStrip({width:29.6,height:320.5}),'y');
  assert.equal(model.tileStrip({width:340.6,height:31.9}),'x','a wide 10:1 strip reads as a row');
  assert.equal(model.tileStrip({width:421.4,height:366.3}),'','a merely large tile is not a strip');
  assert.equal(model.tileStrip({width:123.7,height:169.7}),'');
  assert.equal(model.tileStrip({width:170,height:50}),'','a 3.4:1 tile keeps the standard treatment');
  assert.equal(model.tileStrip({width:63,height:200}),'','width 63+ is a narrow tile, not a strip');
  assert.equal(model.tileStrip({width:40,height:159}),'','a short narrow tile is not a strip');
  assert.equal(model.tileStrip(null),'');
  assert.equal(model.tileStrip({width:0,height:400}),'');
});

test('tall strips carry their founders stacked when the long axis has room',()=>{
  const four=[1,2,3,4].map(n=>({id:'p'+n,name:'Founder '+n,initials:'F'+n,photo:''}));
  assert.equal(model.tileFounders({width:40.1,height:366.3},four),four,'Synthesia-sized strip: 366px holds the name, value and four stacked circles');
  assert.deepEqual(model.tileFounders({width:40.1,height:200},four),[],'four stacked circles plus the fixed strip stack need more than 200px of long axis');
  assert.equal(model.tileFounders({width:40.1,height:200},four.slice(0,1)).length,1);
  assert.deepEqual(model.tileFounders({width:40.1,height:100},four),[],'below strip height the gate stays shut');
  // The gate charges the strip for its vertical name: a named 9-character
  // strip admits its four circles at the 1920x959 board height (344px) but
  // not at the compact-density height (297px), where the stack of mark,
  // name, circles and value would overflow and clip.
  const named={width:34.6,height:343.7,entity:{name:'Synthesia'}};
  assert.equal(model.tileFounders(named,four),four,'the 1920x959 strip holds the whole stack');
  assert.deepEqual(model.tileFounders({...named,height:297.3},four),[],'at compact-density height the circles wait rather than clip the value');
  assert.deepEqual(model.tileFounders({...named,height:263.8},four),[]);
});

test('published narrow-column tiles keep their founder portraits at desktop board sizes (UiPath, 23 Dec 2026)',async()=>{
  const published=JSON.parse(await readFile('data/graph.json','utf8'));
  const evidence=JSON.parse(await readFile('data/treemap-evidence.json','utf8'));
  const indexed=model.indexTreemapEvidence(published,evidence);
  const companyValues=model.indexCompanyValues(published,indexed);
  const dimensions=indexCompanies(published,indexed.technology);
  const companies=published.entities.filter(entity=>entity.kind==='startup');
  const view=makeView(published,{metric:model.COMPANY_VALUE,currency:'USD',group:'technology',dimensions,companies,marketCaps:indexed.marketCaps,companyValues,privateValuations:indexed.privateValuations});
  const founders=model.indexFounders(published);
  // The chart beside the inspector is ~1030px wide at a 1440px viewport and
  // ~1216px on a large monitor; UiPath's column lands at 91-107px wide in
  // that range, under the old 100px gate (and under the stylesheet's old
  // sub-112px hide), so its circles vanished while its card showed them.
  for(const [width,height] of [[1033,580],[1033,513],[1216,520],[1400,580]]) {
    const tiles=new Map(model.groupedTreemap(view.groups,width,height,{heading:44}).flatMap(group=>group.tiles).map(tile=>[tile.id,tile]));
    const uipath=model.tileFounders(tiles.get('startup:uipath'),founders.get('startup:uipath'));
    assert.equal(uipath.length,2,`UiPath founders at ${width}x${height}`);
    assert.ok(uipath.some(founder=>founder.photo),'UiPath carries a photographed founder');
    const synthesia=tiles.get('startup:synthesia');
    const strip=model.tileStrip(synthesia);
    assert.notEqual(strip,'',`Synthesia is a hairline strip at ${width}x${height}`);
    if(strip==='y') assert.equal(model.tileFounders(synthesia,founders.get('startup:synthesia')).length,4,`Synthesia founders stack in its tall strip at ${width}x${height}`);
    else assert.deepEqual(model.tileFounders(synthesia,founders.get('startup:synthesia')),[],'a 32px-tall row strip has no room for circles; the row treatment carries its name and value');
  }
});

test('published tiles at the 1920x959 board keep their treatments (Synthesia strip, UiPath founders)',async()=>{
  const published=JSON.parse(await readFile('data/graph.json','utf8'));
  const evidence=JSON.parse(await readFile('data/treemap-evidence.json','utf8'));
  const indexed=model.indexTreemapEvidence(published,evidence);
  const companyValues=model.indexCompanyValues(published,indexed);
  const dimensions=indexCompanies(published,indexed.technology);
  const companies=published.entities.filter(entity=>entity.kind==='startup');
  const view=makeView(published,{metric:model.COMPANY_VALUE,currency:'USD',group:'technology',dimensions,companies,marketCaps:indexed.marketCaps,companyValues,privateValuations:indexed.privateValuations});
  const founders=model.indexFounders(published);
  // A 1920x959 viewport is the deceptive case: the page caps at 1640px and
  // the inspector takes 350px, so the chart is ~1206px wide, but at 57vh it
  // is only ~547px tall — shorter than the 1440x1100 board (1033x580) the
  // earlier regression used, and shorter still in compact density (~479px)
  // or at the chart's 430px floor. The first strip/founder fix was verified
  // only at the taller boards and did not survive this geometry.
  for(const [width,height] of [[1206,547],[1206,479],[1206,430]]) {
    const tiles=new Map(model.groupedTreemap(view.groups,width,height,{heading:44}).flatMap(group=>group.tiles).map(tile=>[tile.id,tile]));
    const uipath=tiles.get('startup:uipath');
    assert.equal(model.tileFounders(uipath,founders.get('startup:uipath')).length,2,`UiPath founders at ${width}x${height}`);
    assert.equal(model.tileTicker(uipath),'NYSE: PATH',`UiPath ticker at ${width}x${height}`);
    const synthesia=tiles.get('startup:synthesia');
    assert.equal(model.tileStrip(synthesia),'y',`Synthesia is a tall strip at ${width}x${height}`);
    assert.equal(model.tileFounders(synthesia,founders.get('startup:synthesia')).length,height>=500?4:0,
      `Synthesia founders stack only when the whole strip stack fits at ${width}x${height}`);
    // Airwallex and PsiQuantum sit in the value-column band (70-132px wide,
    // 116px+ tall) at this board, where the pill renders as an icon-only
    // chip; Wayve's wider tile keeps the labelled pill, clear of its mark
    // by the reserved top padding (asserted in the browser suite).
    for(const id of ['startup:airwallex','startup:psiquantum']) {
      const tile=tiles.get(id);
      assert.ok(tile.width>=70&&tile.width<132&&tile.height>=116,`${id} is a value-column tile at ${width}x${height}`);
    }
    const wayve=tiles.get('startup:wayve');
    assert.ok(wayve.width>=132,`Wayve is a standard tile, not a value column, at ${width}x${height}`);
  }
});

test('Australia includes Culture Amp in company count, not point valuations',async()=>{
  const g=JSON.parse(await readFile(new URL('../data/graph.json',import.meta.url),'utf8'));
  const e=model.indexTreemapEvidence(g,JSON.parse(await readFile(new URL('../data/treemap-evidence.json',import.meta.url),'utf8')));
  const dimensions=indexCompanies(g);
  const companies=g.entities.filter(x=>dimensions.get(x.id)?.country==='AU');
  assert.equal(dimensions.get('startup:culture-amp').city,'Melbourne');
  const value=makeView(g,{metric:model.COMPANY_VALUE,currency:'USD',companies,dimensions,companyValues:model.indexCompanyValues(g,e)});
  assert.ok(!value.rows.some(x=>x.id==='startup:culture-amp'));
  assert.ok(makeView(g,{metric:'companies',companies,dimensions}).rows.some(x=>x.id==='startup:culture-amp'));
  assert.ok(makeView(g,{metric:'companies',companies,dimensions}).rows.length>value.rows.length);
  const funding=makeView(g,{metric:'funding',currency:'AUD',companies,dimensions});
  const explanation=funding.missingFigures.get('startup:culture-amp');
  assert.equal(explanation.reason,'different-currency');
  assert.equal(explanation.currency,'USD');
});

test('recorded valuation plots reviewed standalone evidence, not funding, market cap, or unsupported bounds', async () => {
  const g = JSON.parse(await readFile('data/graph.json','utf8'));
  const doc = JSON.parse(await readFile('data/treemap-evidence.json','utf8'));
  const evidence = model.indexTreemapEvidence(g,doc);
  const company = g.entities.find(entity => entity.id === 'startup:linktree');
  const supplemental = evidence.privateValuations.find(event => event.id === 'linktree-2022-series-c-valuation');
  assert.ok(supplemental);
  const previous = makeView(g,{metric:'valuation',currency:'USD'});
  const recorded = makeView(g,{metric:'valuation',currency:'USD',privateValuations:evidence.privateValuations});
  const row = recorded.rows.find(row => row.id === company.id);
  assert.equal(row?.event,supplemental);
  assert.equal(row.value,1300000000);
  assert.equal(recorded.rows.filter(row => row.id === company.id).length,1);
  assert.ok(previous.rows.every(prior => recorded.rows.some(row => row.id === prior.id)));
  assert.equal(model.companyFigure(g,company,'valuation','USD',[],new Map(),evidence.privateValuations).event,supplemental);
  assert.equal(companyContext(g,company,'USD',[],evidence.privateValuations).figures.find(figure => figure.metric==='valuation').event,supplemental);
  assert.deepEqual(makeView(g,{metric:'funding',privateValuations:evidence.privateValuations}),makeView(g,{metric:'funding'}));
  assert.deepEqual(makeView(g,{metric:'market-cap',marketCaps:evidence.marketCaps,privateValuations:evidence.privateValuations}),
    makeView(g,{metric:'market-cap',marketCaps:evidence.marketCaps}));
  for (const id of ['startup:dovetail', 'startup:culture-amp']) {
    assert.ok(!recorded.rows.some(row => row.id === id)); // Lower bounds are not point values.
  }
  const culture = g.entities.find(entity => entity.id === 'startup:culture-amp');
  assert.match(culture.profile_facts.find(fact => fact.key === 'valuation-2021-07').value, /above US\$1\.5 billion/);
});

test('standalone valuation currencies stay separate and do not extend funding choices', () => {
  const e = model.indexTreemapEvidence(graph,{version:1,private_valuations:[
    {...event('b-new','b','2026-09-01',42,'GBP'),stage:'Announced valuation',approximate:true},
    {...event('b-held','b','2026-10-01',100,'EUR'),stage:'Non-HTTPS source',source:'http://example.com/unreviewed'},
  ]});
  assert.deepEqual(currencies(graph,'valuation',[],new Map(),e.privateValuations),['AUD','GBP','USD']);
  assert.deepEqual(currencies(graph,'funding',[],new Map(),e.privateValuations),['AUD','USD']);
  assert.equal(makeView(graph,{metric:'valuation',currency:'GBP',privateValuations:e.privateValuations}).rows[0].value,42);
  assert.equal(makeView(graph,{metric:'valuation',currency:'EUR',privateValuations:e.privateValuations}).rows.length,0);
});
