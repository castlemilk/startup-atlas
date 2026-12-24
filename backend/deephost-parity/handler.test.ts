import assert from 'node:assert/strict';
import { test } from 'node:test';
import disabled, {createReadHandler} from './handler.ts';

const origin='https://pilot.example';
const head='a'.repeat(40);
const graphBase={source_revision:head,entities:[
  {id:'startup:alpha',name:'Alpha',kind:'startup'},
  {id:'startup:beta',name:'Beta',kind:'startup'},
],edges:[],funding_rounds:[],articles:[]};
const main='https://api.github.com/repos/castlemilk/startup-atlas/git/ref/heads/main';
const bucket='https://storage.googleapis.com/single-station-515408-g9-atlas-index/';
const version='20261130T095435Z-1a717a06';
const generated_at='2026-11-30T09:54:35.513049Z';
const corpusDigest='1a717a06'+'a'.repeat(56);
const graph='https://castlemilk.github.io/startup-atlas/data/graph.json';
function harness(opts: {unavailable?: boolean; nextRev?: string; authUnavailable?: boolean; index?: 'unavailable'|'redirect'|'wrong_path'|'mismatch'}={}) {
  const calls: Array<{url:string;method?:string;token:string|null;redirect?:string}>=[];
  let data=graphBase;
  const serve=createReadHandler({origin,githubReadToken:'synthetic-repository-read',
    authenticate:async request=>{
      if(opts.authUnavailable)throw new Error('private-provider-detail');
      return request.headers.get('Authorization')==='Bearer synthetic-client';
    },fetcher:async (url,init)=>{
      calls.push({url:String(url),method:init?.method,token:new Headers(init?.headers).get('Authorization'),redirect:init?.redirect});
      if(url===main) return Response.json({object:{sha:opts.nextRev??head}});
      if(url===graph) return opts.unavailable?new Response(null,{status:503}):Response.json(data);
      if (url===bucket+'latest.json') {
        if(opts.index==='redirect') return new Response(null,{status:302,headers:{Location:'https://unapproved.example/'}});
        if(opts.index==='unavailable') return new Response(null,{status:503});
        return Response.json({version,manifest:opts.index==='wrong_path'?'https://unapproved.example/':`v1/${version}/manifest.json`,
          generated_at,source_revision:head,tables:{startups:71}});
      }
      if (url===bucket+`v1/${version}/manifest.json`) return Response.json({version:1,index_version:version,
        generated_at,source_revision:head,corpus:{reviewed_manifest_sha256:corpusDigest},tables:{startups:{rows:opts.index==='mismatch'?70:71}}});
      throw new Error('unexpected request');
    }});
  return {calls,serve,replace:()=>{data={...graphBase,source_revision:'b'.repeat(40)};}};
}
const request=(body:unknown,headers:Record<string,string>={}, url=origin+'/mcp')=>new Request(url,{
  method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer synthetic-client',...headers},body:JSON.stringify(body)
});
const rpc=(method:string,params:unknown={})=>({jsonrpc:'2.0',id:7,method,params});
async function call(serve:ReturnType<typeof createReadHandler>, name:string, args:unknown={}) {
  const response=await serve(request(rpc('tools/call',{name,arguments:args})));
  assert.equal(response.status,200);
  return (await response.json()).result;
}

test('default entry cannot authenticate or read; caller identity headers are not trusted',async()=>{
  const {serve,calls}=harness();
  assert.equal((await disabled(request(rpc('tools/list')))).status,503);
  const result=await serve(request(rpc('tools/list'),{Authorization:'','oai-authenticated-user-id':'forged'}));
  assert.equal(result.status,401);
  assert.deepEqual(calls,[]);
});
test('public pilot catalogue lists exactly four reads; writes stop before upstream',async()=>{
  const {serve,calls}=harness();
  const initialize=await (await serve(request(rpc('initialize',{protocolVersion:'2025-06-18'})))).json();
  assert.equal(initialize.result.protocolVersion,'2025-06-18');
  const output=await (await serve(request(rpc('tools/list')))).json();
  assert.deepEqual(output.result.tools.map((t:{name:string})=>t.name),['atlas_search_graph','atlas_get_startup','atlas_get_coverage_kpis','atlas_get_index_publication']);
  assert.ok(output.result.tools.every((t:{annotations:{readOnlyHint:boolean}})=>t.annotations.readOnlyHint));
  for(const name of ['atlas_add_opportunity','atlas_propose_startup_edit','atlas_create_issue'])
    assert.equal(JSON.parse((await call(serve,name)).content[0].text).code,'UNAVAILABLE_TOOL');
  assert.deepEqual(calls,[]);
});
test('published read preserves main and snapshot revisions, caps upstream methods and does not leak token to Pages',async()=>{
  const {serve,calls}=harness({nextRev:'b'.repeat(40)});
  const data=(await call(serve,'atlas_get_startup',{id:'startup:alpha'})).structuredContent;
  assert.equal(data.startup.id,'startup:alpha');
  assert.equal(data.revision,head);
  assert.equal(data.mainRevision,'b'.repeat(40));
  assert.equal(data.indexStatus,'pending_publication');
  assert.deepEqual(calls,[
    {url:main,method:'GET',token:'Bearer synthetic-repository-read',redirect:'manual'},
    {url:graph,method:'GET',token:null,redirect:'manual'},
  ]);
});
test('cursor is invalid after snapshot replacement and source failure does not manufacture freshness',async()=>{
  const {serve,replace}=harness();
  const first=(await call(serve,'atlas_search_graph',{limit:1})).structuredContent;
  assert.equal(first.indexStatus,'current');
  assert.ok(first.nextCursor);
  replace();
  assert.equal(JSON.parse((await call(serve,'atlas_search_graph',{limit:1,cursor:first.nextCursor})).content[0].text).code,'STALE_CURSOR');
  assert.equal(JSON.parse((await call(harness({unavailable:true}).serve,'atlas_search_graph')).content[0].text).code,'INDEX_UNAVAILABLE');
  assert.equal(JSON.parse((await call(harness({nextRev:'not-a-sha'}).serve,'atlas_search_graph')).content[0].text).code,'UPSTREAM_UNAVAILABLE');
});
test('shared coverage logic evaluates published data and preserves snapshot coordinates',async()=>{
  const {serve}=harness();
  const result=await call(serve,'atlas_get_coverage_kpis');
  assert.equal(result.isError,undefined);
  const coverage=result.structuredContent;
  assert.equal(coverage.revision,head);
  assert.equal(coverage.mainRevision,head);
  assert.equal(coverage.indexStatus,'current');
});
test('auth failure is sanitized and origin, body cap, notifications reject side effects',async()=>{
  const {serve,calls}=harness();
  const rejected=await harness({authUnavailable:true}).serve(request(rpc('tools/list')));
  assert.equal(rejected.status,503);
  assert.deepEqual(await rejected.json(),{error:'auth_unavailable'});
  assert.equal((await serve(request(rpc('tools/list'),{Origin:'https://other.example'}))).status,403);
  assert.equal((await serve(request({jsonrpc:'2.0',method:'tools/call',params:{name:'atlas_get_startup'}}))).status,202);
  assert.equal((await serve(request({x:'x'.repeat(16400)}))).status,413);
  assert.equal((await serve(request(rpc('tools/list'),{},origin+'/oauth/token'))).status,404);
  assert.deepEqual(calls,[]);
});

test('SQL index status verifies the immutable metadata with only bounded GETs and no bucket credential',async()=>{
  const {serve,calls}=harness();
  const result=(await call(serve,'atlas_get_index_publication')).structuredContent;
  assert.deepEqual(result,{mainRevision:head,publicationStatus:'metadata_verified',revisionComparison:'matches_main',
    index:{version,sourceRevision:head,generatedAt:generated_at,corpusDigest,rowCounts:{startups:71}}});
  assert.deepEqual(calls.map(({url,method,token,redirect})=>[url,method,token,redirect]),[
    [bucket+'latest.json','GET',null,'manual'],
    [main,'GET','Bearer synthetic-repository-read','manual'],
    [bucket+`v1/${version}/manifest.json`,'GET',null,'manual'],
  ]);
  const badArgs=await call(serve,'atlas_get_index_publication',{url:'https://unapproved.example/'});
  assert.equal(JSON.parse(badArgs.content[0].text).code,'VALIDATION_ERROR');
  assert.equal(calls.length,3);
});
test('index status separates mismatched revisions, unavailable sources, and inconsistent metadata',async()=>{
  for (const [opts,publicationStatus,revisionComparison] of [
    [{nextRev:'b'.repeat(40)},'metadata_verified','different_revision'],
    [{nextRev:'not-a-sha'},'metadata_verified','unknown'],
    [{index:'wrong_path'},'inconsistent_metadata','unknown'],
    [{index:'mismatch'},'inconsistent_metadata','unknown'],
    [{index:'unavailable'},'unavailable','unknown'],
    [{index:'redirect'},'unavailable','unknown'],
  ] as const) {
    const {serve,calls}=harness(opts);
    const result=(await call(serve,'atlas_get_index_publication')).structuredContent;
    assert.equal(result.publicationStatus,publicationStatus);
    assert.equal(result.revisionComparison,revisionComparison);
    if(publicationStatus!=='metadata_verified') assert.equal(result.index,null);
    if(['wrong_path','redirect','unavailable'].includes('index' in opts?opts.index:'')) assert.equal(calls.length,2);
  }
});
