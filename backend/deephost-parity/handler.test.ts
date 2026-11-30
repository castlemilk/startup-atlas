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
const graph='https://castlemilk.github.io/startup-atlas/data/graph.json';
function harness(opts: {unavailable?: boolean; nextRev?: string; authUnavailable?: boolean}={}) {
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
test('public pilot catalogue lists exactly three reads; writes stop before upstream',async()=>{
  const {serve,calls}=harness();
  const initialize=await (await serve(request(rpc('initialize',{protocolVersion:'2025-06-18'})))).json();
  assert.equal(initialize.result.protocolVersion,'2025-06-18');
  const output=await (await serve(request(rpc('tools/list')))).json();
  assert.deepEqual(output.result.tools.map((t:{name:string})=>t.name),['atlas_search_graph','atlas_get_startup','atlas_get_coverage_kpis']);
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
