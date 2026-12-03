import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import {readFile} from 'node:fs/promises';
import {launchBrowserTransport, unmappedExternalRequests} from './browser-transport.mjs';

const browser=await launchBrowserTransport({root:resolve('dist'),profilePrefix:'atlas-country-chrome-'});
try {
  const session=await browser.connect();
  const {command,evaluate,until}=session;
  const begin=async (query)=>{
    await command('Page.navigate',{url:browser.address+'/treemap.html'+query});
    await until(()=>evaluate("document.querySelector('#treemap-workspace')?.getAttribute('aria-busy') === 'false'"),'Treemap did not settle');
  };
  const tile="Array.from(document.querySelectorAll('#treemap-chart [data-company]')).some(t=>t.dataset.company==='startup:culture-amp')";
  await command('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await begin('?metric=company-value&currency=USD&hq=AU');
  assert.equal(await evaluate(tile),true);
  assert.equal(await evaluate("document.querySelector('#treemap-coverage-action').hidden"),false);
  await evaluate("document.querySelector('#treemap-show-all-companies').click()");
  assert.equal(await evaluate("new URLSearchParams(location.search).get('metric')"),'companies');
  assert.equal(await evaluate("new URLSearchParams(location.search).get('hq')"),'AU');
  assert.equal(await evaluate("document.querySelector('#treemap-coverage-action').hidden"),true);
  assert.equal(await evaluate(tile),true);
  await command('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await begin('?metric=funding&currency=AUD&hq=AU');
  await until(()=>evaluate("Array.from(document.querySelectorAll('.treemap-novalue-tile[data-company]')).some(t=>t.dataset.company==='startup:culture-amp'&&t.textContent.includes('Recorded funding is in USD'))"),'Culture Amp funding currency explanation disappeared');
  assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true);
  const snapshot=JSON.parse(await readFile(resolve('dist/data/graph.json'),'utf8'));
  assert.deepEqual(unmappedExternalRequests(session,snapshot.entities.map(entity=>entity.logo)),[],'Treemap country resources must remain self-hosted apart from sourced entity image URLs');
  console.log('Australia Company Value, Company Count and AUD funding currency explanation passed (desktop and 390px).');
} finally {
  await browser.close();
}
