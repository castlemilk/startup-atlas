// Offline DeepHost shadow contract. No HTTP route, bucket, credentials or live
// adapter is wired here. Candidate comes from trusted immutable stage readback.
type Reviewed = { sourceRevision: string; corpusDigest: string };
type Receipt = Reviewed & { version: string };
export type ShadowCandidate = Receipt & { baseGeneration: string };
export type ShadowStore = {
  readReviewed(): Promise<Reviewed>;
  readPointer(): Promise<(Receipt & { generation: string }) | null>;
  replacePointerIfGeneration(receipt: Receipt, generation: string): Promise<'applied' | 'precondition_failed'>;
};

const sameInputs = (a: Reviewed, b: Reviewed) =>
  a.sourceRevision === b.sourceRevision && a.corpusDigest === b.corpusDigest;

export async function promoteShadow(candidate: ShadowCandidate, store: ShadowStore) {
  const { version, sourceRevision, corpusDigest, baseGeneration } = candidate;
  if (!/^[a-f0-9]{40}$/.test(sourceRevision) || !/^[a-f0-9]{64}$/.test(corpusDigest) ||
      !/^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/.test(version) ||
      !version.endsWith('-' + corpusDigest.slice(0,8)) ||
      !/^(0|[1-9][0-9]*)$/.test(baseGeneration)) return { status:'invalid_candidate' };

  let reviewed: Reviewed;
  try { reviewed = await store.readReviewed(); }
  catch { return { status:'input_unavailable' }; }
  if (!sameInputs(reviewed, candidate)) return { status:'input_changed' };

  const receipt = { version, sourceRevision, corpusDigest };
  let preconditionFailed = false;
  try {
    const result = await store.replacePointerIfGeneration(receipt,baseGeneration);
    if (result === 'applied') return { status:'promoted', currentVersion:version };
    preconditionFailed = result === 'precondition_failed';
  } catch {
    // The store may have accepted a write whose acknowledgement was lost.
  }

  try {
    const pointer = await store.readPointer();
    if (pointer?.version === version && sameInputs(pointer,receipt))
      return { status:'confirmed_by_readback', currentVersion:version };
    if (preconditionFailed && pointer && pointer.generation !== baseGeneration)
      return { status:'superseded', currentVersion:pointer.version };
  } catch {
    // Failure to read does not say whether the write took effect.
  }
  return { status:'outcome_unknown' }; // Never refresh the generation and retry here.
}
