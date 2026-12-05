import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { evaluate } from './gate.ts';

const fixtureUrl = new URL('./observed.json', import.meta.url);
const fixture = JSON.parse(readFileSync(fixtureUrl, 'utf8'));
const candidate = 'a'.repeat(40);
const proof = () => ({ status:'verified', evidence:'synthetic fixture only', revision:candidate });
const needs = evaluate({}, 'source').blockers;
function complete() {
  return {
    candidateRevision:candidate, baseline:'synthetic baseline only',
    checks:Object.fromEntries(needs.filter(x=>x.startsWith('check not verified: ')).map(x=>[x.split(': ')[1],proof()])),
    tools:Object.fromEntries(needs.filter(x=>x.startsWith('tool not verified: ')).map(x=>[x.split(': ')[1],{...proof(),effect:'draft-pr'}])),
  };
}

test('real source inventory is not production proof even with more tools than baseline', () => {
  assert.equal(Object.keys(fixture.tools).length, 19);
  const result = evaluate(fixture);
  assert.equal(result.eligible,false);
  assert.ok(result.blockers.includes('tool not verified: atlas_search_graph'));
  assert.ok(result.blockers.includes('draft-PR effect not verified: atlas_add_opportunity'));
});
test('healthy signed-in reads and matching names cannot hide different write targets', () => {
  const p = complete();
  assert.equal(evaluate(p,'source').eligible,true);
  for(const effect of ['local-checkout','direct-main','issue-create']) {
    p.tools.atlas_add_opportunity.effect=effect;
    assert.deepEqual(evaluate(p).blockers, ['draft-PR effect not verified: atlas_add_opportunity']);
  }
});
test('stale auth or proposal evidence blocks the current revision', () => {
  const p = complete();
  p.checks.oauth_login_and_refresh.revision='b'.repeat(40);
  p.tools.atlas_propose_startup.revision='b'.repeat(40);
  assert.deepEqual(evaluate(p).blockers, ['check not verified: oauth_login_and_refresh','tool not verified: atlas_propose_startup']);
});
test('tool discovery and healthy route do not excuse a missing identity or recovery test', () => {
  const p = complete();
  delete p.checks.reject_client_supplied_sites_identity;
  delete p.checks.uncertain_write_recovery;
  assert.deepEqual(evaluate(p).blockers, ['check not verified: reject_client_supplied_sites_identity','check not verified: uncertain_write_recovery']);
});
test('a live-only receipt is not completion of source canonical-edit parity', () => {
  const p = complete();
  delete p.tools.atlas_propose_startup_edit;
  assert.equal(evaluate(p).eligible,true);
  assert.equal(evaluate(p,'source').eligible,false);
});
test('CLI exits nonzero and emits blockers on actual source-only evidence', () => {
  const r = spawnSync(process.execPath,[new URL('./gate.ts',import.meta.url).pathname,fixtureUrl.pathname],{encoding:'utf8'});
  assert.equal(r.status,1,r.stderr);
  assert.equal(JSON.parse(r.stdout).eligible,false);
});
