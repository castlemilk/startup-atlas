import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {describeStartupRecord, prepareStartupEdit} from '../src/startup-edit.mjs';

test('ULUU Series A preserves the issuer denomination and Perth announcement day in place', async () => {
  const [research, graph, leads, catalogue] = await Promise.all(
    ['startup-research.json', 'graph.json', 'partner-leads.json', 'catalogue.json']
      .map(async f => JSON.parse(await readFile(new URL(`../../../data/${f}`, import.meta.url)))));
  const id = 'startup:uluu', head = 'a'.repeat(40);
  const read = await describeStartupRecord(research, id, head);
  const preview = await prepareStartupEdit({head, research, graph, leads, catalogue}, {
    id, expectedRecordRevision: read.recordRevision, patch: {reviewed_at: read.record.reviewed_at},
  });
  const {funding_rounds: rounds, hq_country, hq_city} = preview.merged;
  assert.deepEqual([hq_city, hq_country], ['Perth', 'Australia']);
  const series = rounds.filter(r => r.stage === 'Series A');
  assert.equal(series.length, 1);
  const [round] = series;
  assert.equal(round.id, 'uluu-series-a-official-announcement');
  assert.deepEqual([round.amount, round.currency, round.announced_on], [16000000, 'AUD', '2025-10-30']);
  assert.match(round.note, /retrospective labels the same round USD/);
  assert.match(round.note, /Legal close day is unverified/);
  assert.equal(round.lead_investor, 'Burda Principal Investments');
  assert.equal(round.participants.length, 5);
  assert.equal(rounds.length, 3);
  for (const r of rounds.filter(r => r.id !== round.id)) assert.equal(r.currency, undefined);
  assert.deepEqual(graph.funding_rounds.find(r => r.id === round.id), {startup_id: id, ...round});
});
