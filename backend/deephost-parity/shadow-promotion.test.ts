import assert from 'node:assert/strict';
import { test } from 'node:test';
import { promoteShadow, type ShadowStore, type ShadowCandidate } from './shadow-promotion.ts';

function candidate(letter: string, tick: string, baseGeneration = '7'): ShadowCandidate {
  return {
    version: `20261130T10${tick}00Z-${letter.repeat(8)}`,
    corpusDigest: letter.repeat(64),
    sourceRevision: letter.repeat(40),
    baseGeneration,
  };
}

function fixture() {
  const old = candidate('a', '11');
  const next = candidate('b', '12');
  let eligible = { sourceRevision: old.sourceRevision, corpusDigest: old.corpusDigest };
  let pointer = { generation: '7', version: '20261130T100000Z-cccccccc', corpusDigest: 'c'.repeat(64), sourceRevision: 'c'.repeat(40) };
  let loseReply = false, loseRead = false, loseBeforeWrite = false;
  const attempted: string[] = [];
  const store: ShadowStore = {
    readReviewed: async () => eligible,
    readPointer: async () => {
      if (loseRead) throw new Error('unavailable');
      return pointer;
    },
    replacePointerIfGeneration: async (receipt, expected) => {
      attempted.push(expected);
      if (expected !== pointer.generation) return 'precondition_failed';
      if (loseBeforeWrite) throw new Error('unknown before apply');
      pointer = {...receipt, generation:String(Number(pointer.generation)+1)};
      if (loseReply) throw new Error('lost after apply');
      return 'applied';
    },
  };
  return { old, next, store, attempted, pointer: () => pointer,
    preferNext: () => { eligible = {sourceRevision:next.sourceRevision,corpusDigest:next.corpusDigest}; },
    dropAck: () => { loseReply = true; },
    dropRead: () => { loseRead = true; },
    dropBeforeWrite: () => { loseBeforeWrite = true; } };
}

test('older and newer run overlap, newer promotes first and older cannot rewind even after its eligibility read', async () => {
  const f = fixture();
  let ready!: () => void; let release!: () => void;
  const oldReady = new Promise<void>(resolve => { ready = resolve; });
  const oldResume = new Promise<void>(resolve => { release = resolve; });
  const older = promoteShadow(f.old, {...f.store, replacePointerIfGeneration: async (p,g) => {
    ready();
    await oldResume;
    return f.store.replacePointerIfGeneration(p,g);
  }});
  await oldReady;
  f.preferNext();
  assert.equal((await promoteShadow(f.next, f.store)).status, 'promoted');
  release();
  assert.deepEqual(await older, {status:'superseded', currentVersion:f.next.version});
  assert.equal(f.pointer().version, f.next.version);
  assert.deepEqual(f.attempted, ['7','7']);
});

test('current reviewed input is checked again before pointer write, not inferred from a timestamp or Git SHA order', async () => {
  const f = fixture();
  f.preferNext();
  assert.equal((await promoteShadow(f.old, f.store)).status, 'input_changed');
  assert.deepEqual(f.attempted, []);
  assert.equal(f.pointer().generation, '7');
});

test('a lost acknowledgement is read back rather than replayed against a fresh generation', async () => {
  const f = fixture();
  f.dropAck();
  assert.deepEqual(await promoteShadow(f.old,f.store), {status:'confirmed_by_readback',currentVersion:f.old.version});
  assert.equal(f.pointer().generation, '8');
  assert.deepEqual(f.attempted, ['7']);
});

test('a lost acknowledgement without matching readback leaves outcome unknown and never retries', async () => {
  const f = fixture();
  f.dropBeforeWrite();
  assert.equal((await promoteShadow(f.old,f.store)).status, 'outcome_unknown');
  assert.equal(f.pointer().generation, '7');
  assert.deepEqual(f.attempted, ['7']);
  const g = fixture();
  g.dropAck(); g.dropRead();
  assert.equal((await promoteShadow(g.old,g.store)).status, 'outcome_unknown');
  assert.deepEqual(g.attempted, ['7']);
});

test('invalid staged version does not access an adapter and exact create uses generation zero', async () => {
  const f = fixture();
  const bad = await promoteShadow({...f.old, version:'../../latest.json'}, f.store);
  assert.equal(bad.status, 'invalid_candidate');
  assert.deepEqual(f.attempted, []);
  const exact = {...f.old,baseGeneration:'0'};
  let observed: string | undefined;
  assert.equal((await promoteShadow(exact,{...f.store,replacePointerIfGeneration:async (_,g) => {
    observed = g;
    return 'applied';
  }})).status,'promoted');
  assert.equal(observed,'0');
});

test('control reproduces an index rewind when the generation condition is ignored', async () => {
  const f = fixture();
  // Use the same schedule as the guarded race, but simulate a legacy writer
  // which unconditionally overwrites the pointer at its next invocation.
  let legacyPointer = f.pointer().version;
  const legacy = {...f.store, replacePointerIfGeneration: async (receipt: { version:string }) => {
    legacyPointer = receipt.version;
    return 'applied' as const;
  }};
  let ready!: () => void; let release!: () => void;
  const oldReady = new Promise<void>(resolve => { ready = resolve; });
  const oldResume = new Promise<void>(resolve => { release = resolve; });
  const older = promoteShadow(f.old,{...legacy,replacePointerIfGeneration:async (p) => {
    ready();
    await oldResume;
    return legacy.replacePointerIfGeneration(p);
  }});
  await oldReady; f.preferNext();
  await promoteShadow(f.next,legacy);
  assert.equal(legacyPointer,f.next.version);
  release(); await older;
  assert.equal(legacyPointer,f.old.version);
});
