import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';

test('stdio coverage uses a content-addressed checkout snapshot without write mode',async t=>{
  const dir=await mkdtemp(join(tmpdir(),'atlas-kpi-test-'));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  await mkdir(join(dir,'data'));
  await mkdir(join(dir,'scripts'));
  await writeFile(join(dir,'scripts','make-data.py'),'# fixture only');
  await writeFile(join(dir,'data','catalogue.json'),JSON.stringify({opportunities:[],partnerLeads:[]}));
  await writeFile(join(dir,'data','opportunities-added.json'),JSON.stringify({schemaVersion:1,entries:[]}));
  const file=join(dir,'data','graph.json');
  const graph=JSON.stringify({entities:[{id:'startup:x',kind:'startup',name:'Example'}],edges:[],funding_rounds:[],articles:[]});
  await writeFile(file,graph);
  const client=new Client({name:'coverage-test',version:'1'});
  const server=fileURLToPath(new URL('../server.mjs',import.meta.url));
  await client.connect(new StdioClientTransport({command:process.execPath,args:[server,'--repo',dir]}));
  try {
    assert.ok((await client.listTools()).tools.find(t=>t.name==='atlas_get_coverage_kpis').annotations.readOnlyHint);
    const {structuredContent:out}=await client.callTool({name:'atlas_get_coverage_kpis',arguments:{gap:'companyLogo'}});
    assert.equal(out.snapshotType,'checkout');
    assert.match(out.revision,/^sha256:[a-f0-9]{64}$/);
    assert.equal(out.indexStatus,'local');
    assert.equal(out.mainRevision,null);
    assert.equal(out.targets[0].id,'startup:x');
    assert.equal(out.kpis.founderPhoto.percent,null);
    assert.equal(await readFile(file,'utf8'),graph);
  } finally { await client.close(); }
});
