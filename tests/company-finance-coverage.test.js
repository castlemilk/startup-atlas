import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {gapScopes, inventory, regressions} from '../scripts/company-finance-coverage.mjs';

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
  assert.deepEqual(map.get('startup:advanced-navigation'),{country:'AU', currencies:['AUD','USD']});
  assert.deepEqual(map.get('startup:amber-electric'),{country:'AU', currencies:['AUD','EUR']});
});
