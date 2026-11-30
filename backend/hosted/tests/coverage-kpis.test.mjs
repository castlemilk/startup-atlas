import {test} from 'node:test';
import assert from 'node:assert/strict';
import {getCoverageKpis} from '../src/coverage-kpis.mjs';
import {createWorker} from '../src/worker.mjs';
import {OAuthStore} from '../src/storage.mjs';
import {OWNER_ID,seal} from '../src/common.mjs';
import {environment,tokenResponse} from './helpers.mjs';

const head='a'.repeat(40);
const source='https://example.com/about';
function snapshot() {
  return {head, revision:head, graph:{
    source_revision:head,
    entities:[
      {id:'startup:a',kind:'startup',name:'Alpha',aliases:['A Labs'],website:source,summary:'Builds tools',source,
        founded_year:2023,logo:'https://example.com/logo.svg',logo_source:source,
        socials:[{url:'https://www.linkedin.com/company/alpha',source}]},
      {id:'startup:b',kind:'startup',name:'Beta',logo:'http://bad.example/logo.png'},
      {id:'person:x',kind:'person',name:'X',logo:'./assets/portraits/x.png',logo_source:source,
        socials:[{url:'https://uk.linkedin.com/in/x-test',source}]},
      {id:'person:y',kind:'person',name:'Y',socials:[{url:'https://www.linkedin.com/company/not-person',source}]},
      {id:'person:z',kind:'person',name:'Not a verified founder'},
    ],
    edges:[
      {kind:'founded',from:'person:x',to:'startup:a',source},
      {kind:'founded',from:'person:x',to:'startup:b',source},
      {kind:'founded',from:'person:x',to:'startup:a',source},
      {kind:'founded',from:'person:y',to:'startup:b',source},
      {kind:'founded',from:'person:z',to:'startup:a',source:'http://bad.example/'},
      {kind:'founded',from:'person:unknown',to:'startup:a',source},
    ],
    funding_rounds:[
      {startup_id:'startup:a',source,participants:['Fund A']},
      {startup_id:'startup:b',source:'http://bad.example/',participants:['Not sourced']},
    ],
    articles:[{startup_id:'startup:a',url:source},{startup_id:'startup:b',url:'javascript:void(0)'}],
  }};
}
test('coverage uses whole-catalogue denominators and filters ranked startup targets', async()=>{
  const result=await getCoverageKpis(snapshot(),{gap:'founderPhoto',query:'Beta'});
  assert.equal(result.snapshotType,'published');
  assert.equal(result.indexStatus,'current');
  assert.deepEqual(result.population,{startups:2,founders:2});
  assert.deepEqual(result.kpis.companyLogo,{unit:'startup',covered:1,total:2,missing:1,percent:50});
  assert.deepEqual(result.kpis.founderPhoto,{unit:'founder',covered:1,total:2,missing:1,percent:50});
  assert.equal(result.kpis.companyLinkedIn.covered,1);
  assert.equal(result.kpis.founderLinkedIn.covered,1);
  assert.equal(result.kpis.funding.covered,1);
  assert.equal(result.kpis.fundingParticipants.covered,1);
  assert.equal(result.kpis.news.covered,1);
  assert.equal(result.targets[0].id,'startup:b');
  assert.deepEqual(result.targets[0].founderGaps,[{id:'person:y',name:'Y',missing:['founderPhoto','founderLinkedIn']}]);
  assert.equal((await getCoverageKpis(snapshot(),{gap:'all',query:'A Labs'})).targets[0].id,'startup:a');
  assert.equal((await getCoverageKpis(snapshot(),{gap:'companyLogo',query:'A Labs'})).targetCount,0);
});

test('coverage pages deterministically and rejects malformed or reused query cursors', async()=>{
  const fixture=snapshot();
  for(const i of ['c','d'])fixture.graph.entities.push({id:`startup:${i}`,kind:'startup',name:i});
  const first=await getCoverageKpis(fixture,{limit:1});
  const second=await getCoverageKpis(fixture,{limit:1,cursor:first.nextCursor});
  assert.notEqual(first.targets[0].id,second.targets[0].id);
  assert.equal(first.targetCount,3);
  await assert.rejects(()=>getCoverageKpis(fixture,{limit:1,gap:'companyLogo',cursor:first.nextCursor}),{code:'STALE_CURSOR'});
  await assert.rejects(()=>getCoverageKpis(fixture,{cursor:'bogus'}),{code:'VALIDATION_ERROR'});
  await assert.rejects(()=>getCoverageKpis(fixture,{gap:'other'}),{code:'VALIDATION_ERROR'});
  await assert.rejects(()=>getCoverageKpis(fixture,{limit:51}),{code:'VALIDATION_ERROR'});
  fixture.revision='b'.repeat(40);
  await assert.rejects(()=>getCoverageKpis(fixture,{cursor:first.nextCursor}),{code:'STALE_CURSOR'});
  assert.equal((await getCoverageKpis(fixture)).indexStatus,'pending_publication');
});

test('connected hosted MCP advertises coverage as read-only and calls the published graph', async()=>{
  const env=environment(),store=new OAuthStore(env.DB),{version}=await store.beginAuth('owner');
  await store.save('owner',await seal({accessToken:tokenResponse.access_token,refreshToken:tokenResponse.refresh_token,
    expiresAt:Date.now()+3600000,refreshExpiresAt:Date.now()+7200000,githubUserId:OWNER_ID,installationId:42},env,'connection:owner'),version);
  const calls=[];
  const worker=createWorker({fetcher:async(url,init)=>{
    calls.push({url,method:init?.method??'GET'});
    return url.startsWith('https://api.github.com/')?Response.json({object:{sha:head}}):Response.json(snapshot().graph);
  }});
  const rpc=async(method,params)=>(await (await worker.fetch(new Request('https://atlas.example.com/mcp',{method:'POST',headers:{'oai-authenticated-user-id':'owner','Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params})}),env)).json()).result;
  assert.ok((await rpc('tools/list')).tools.some(t=>t.name==='atlas_get_coverage_kpis'&&t.annotations.readOnlyHint));
  const result=await rpc('tools/call',{name:'atlas_get_coverage_kpis',arguments:{gap:'companyLogo',limit:1}});
  assert.equal(result.structuredContent.targets[0].id,'startup:b');
  assert.equal(result.structuredContent.revision,head);
  assert.equal(calls.filter(c=>c.url.includes('/data/graph.json')).length,1);
  assert.ok(calls.every(c=>c.method==='GET'));
});
