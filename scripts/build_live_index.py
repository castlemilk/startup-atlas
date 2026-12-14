#!/usr/bin/env python3
"""Build the versioned live index from the reviewed corpus.

The async half of the live-index pipeline: read the reviewed data files
(either from a local directory or downloaded from the private corpus bucket),
rebuild the DuckDB Parquet tables with the same generator the static build
uses (``scripts/build-query-parquet.py``), and write a new immutable index
version plus a ``latest.json`` pointer.

    latest.json
    v1/<version>/manifest.json
    v1/<version>/<table>.parquet

The staging directory mirrors the index bucket layout exactly, so serving
it over HTTP reproduces what the browser fetches from the bucket.

The version is content-addressed (UTC timestamp + short sha of the reviewed
manifest), so rebuilding unchanged inputs with the same export revision is a no-op: the indexer exits 0
with "index up to date" and uploads nothing. ``--publish`` uploads the new
version to the public index bucket, writing ``latest.json`` last so readers
never see a half-published version.

Triggers: the ``live-index`` GitHub Actions workflow (15-minute schedule,
``repository_dispatch`` from the crawl/MCP publishers, manual dispatch).
No credentials are needed for a local build from ``--corpus-dir``.
"""
import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas_corpus import (  # noqa: E402
    REVIEWED_FILES,
    CorpusConfig,
    CorpusError,
    index_latest_key,
    index_manifest_key,
    index_table_key,
    latest_pointer,
    make_index_version,
    reviewed_key,
    reviewed_manifest,
    reviewed_manifest_key,
)
from atlas_gcp import client_for, is_configured  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Increment for intentional changes to the SQL tables, columns or row semantics
# that must be published even if the reviewed input bytes have not changed.
EXPORT_REVISION = 4


def load_parquet_builder():
    spec = importlib.util.spec_from_file_location(
        'atlas_query_parquet', ROOT / 'scripts' / 'build-query-parquet.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_reviewed_files(data_dir):
    """Return {filename: bytes} for the reviewed inputs, or raise."""
    data_dir = Path(data_dir)
    missing = [name for name in REVIEWED_FILES if not (data_dir / name).is_file()]
    if missing:
        raise CorpusError(
            f'Reviewed corpus at {data_dir} is missing: {", ".join(missing)}')
    return {name: (data_dir / name).read_bytes() for name in REVIEWED_FILES}


class ReviewedCorpusMissing(CorpusError):
    """Only an absent reviewed manifest permits first-run bootstrap."""


def download_reviewed_corpus(client, dest_dir):
    """Stage a complete manifest-verified corpus and return its files and manifest."""
    try:
        manifest = client.get_json(reviewed_manifest_key())
    except CorpusError as exc:
        if 'HTTP 404' not in str(exc):
            raise
        raise ReviewedCorpusMissing(
            'Reviewed corpus is not published yet (no '
            'corpus/v1/reviewed/manifest.json). Bootstrap with '
            '--corpus-dir data on the first run.') from exc
    except ValueError as exc:
        raise CorpusError('Reviewed corpus manifest is not valid JSON.') from exc
    if (not isinstance(manifest, dict) or manifest.get('version') != 1
            or not isinstance(manifest.get('source_revision'), str)
            or not isinstance(manifest.get('files'), dict)
            or set(manifest['files']) != set(REVIEWED_FILES)):
        raise CorpusError('Reviewed corpus manifest does not list the expected inputs.')

    files = {name: client.get_object(reviewed_key(name)) for name in REVIEWED_FILES}
    actual = reviewed_manifest(files)
    if actual['files'] != manifest['files'] or actual['sha256'] != manifest.get('sha256'):
        raise CorpusError('Reviewed corpus files do not match their manifest. Keep the current index and retry after corpus publication completes.')

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (dest_dir / name).write_bytes(data)
    (dest_dir / 'manifest.json').write_text(
        json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return files, manifest


def read_local_pointer(out_dir):
    pointer_path = Path(out_dir) / 'latest.json'
    if not pointer_path.is_file():
        return None
    try:
        return json.loads(pointer_path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError):
        return None


def read_local_index_manifest(out_dir, pointer):
    if not pointer or not pointer.get('manifest'):
        return None
    # The pointer's manifest path is bucket-relative (v1/<v>/manifest.json)
    # and the staging directory mirrors the bucket layout exactly, so the
    # same path resolves locally.
    manifest_path = Path(out_dir) / pointer['manifest']
    if not manifest_path.is_file():
        return None
    try:
        return json.loads(manifest_path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, OSError):
        return None


def read_remote_pointer(client):
    """Fetch latest.json from the index bucket; None when it is absent.

    Cloud Run's out dir is ephemeral, so the local pointer never survives
    a run: the indexer must compare against the published pointer, not
    the local one, or it republishes a new version every 15 minutes even
    when the corpus is unchanged (issue #373).
    """
    try:
        return client.get_json(index_latest_key())
    except (CorpusError, ValueError):
        return None


def read_remote_index_manifest(client, pointer):
    """Fetch the manifest the remote pointer names; None when it is absent."""
    if not pointer or not pointer.get('version'):
        return None
    try:
        return client.get_json(index_manifest_key(pointer['version']))
    except (CorpusError, ValueError):
        return None


def build_index(corpus_dir, out_dir, source_revision='', now=None, force=False,
                bootstrapped=False, remote_pointer=None, remote_manifest=None):
    """Build (or confirm up to date) the index from a local corpus dir.

    Returns (version, manifest, changed). Writes the version directory and
    ``latest.json`` under out_dir when changed. ``bootstrapped`` records
    that the input came from the repo checkout because the corpus bucket
    had no reviewed files yet (first run only). ``remote_pointer`` and
    ``remote_manifest`` are the published latest.json and the manifest it
    names; they are the current state when the local out dir is ephemeral
    (Cloud Run), so an unchanged corpus is a no-op there too.
    """
    now = now or datetime.now(timezone.utc)
    out_dir = Path(out_dir)
    files = read_reviewed_files(corpus_dir)
    manifest = reviewed_manifest(files, source_revision, now)
    # Anti-regression guard (F1, 25 Nov 2026): a stale indexer image whose
    # REVIEWED_FILES predates graph.json/treemap-evidence.json rebuilt the
    # index from a 4-file corpus and silently dropped the edges and
    # relationships tables. Never build a version whose corpus file set is
    # a strict subset of the currently published index's corpus files.
    if remote_manifest is not None:
        remote_files = set(
            ((remote_manifest.get('corpus') or {}).get('files') or {}).keys())
        missing = remote_files - set(manifest['files'].keys())
        if missing:
            raise CorpusError(
                'Refusing to build a regressed index: candidate corpus is '
                f'missing files the published index has: {", ".join(sorted(missing))}. '
                'This build is likely running a stale REVIEWED_FILES list; '
                'update the indexer image/code instead of publishing.')
    current_pointer = read_local_pointer(out_dir) or remote_pointer
    current_manifest = read_local_index_manifest(out_dir, current_pointer)
    if current_manifest is None and remote_manifest is not None:
        current_manifest = remote_manifest
    current_export = (current_manifest or {}).get('export_revision', 0)
    # Guard both the selected manifest and the published manifest: a populated
    # staging directory must not hide an already newer published export.
    remote_export = (remote_manifest or {}).get('export_revision', 0)
    if any(type(revision) is not int or revision < 0
           for revision in (current_export, remote_export)):
        raise CorpusError('Invalid export revision in an existing index manifest.')
    if max(current_export, remote_export) > EXPORT_REVISION:
        raise CorpusError('Refusing to replace an index with a newer export revision; update the indexer.')
    current_sha = (current_manifest or {}).get('corpus', {}).get(
        'reviewed_manifest_sha256')
    expected_additions = {'founder_socials'} if 'graph.json' in files else set()
    current_tables = set((current_manifest or {}).get('tables', {}))
    pointer_tables = set((current_pointer or {}).get('tables', {}))
    if (not force and current_sha == manifest['sha256'] and current_pointer
            and current_export == EXPORT_REVISION
            and expected_additions <= (current_tables & pointer_tables)):
        return current_pointer['version'], current_manifest, False

    builder = load_parquet_builder()
    version = make_index_version(now, manifest['sha256'])
    if current_pointer and version == current_pointer['version']:
        raise CorpusError('The new build would overwrite an existing index version. Retry after the clock advances.')
    tables = builder.build_tables(Path(corpus_dir))
    missing_tables = set((remote_manifest or {}).get('tables', {})) - set(tables)
    if missing_tables:
        raise CorpusError(f'Refusing to drop published index tables: {", ".join(sorted(missing_tables))}.')
    version_dir = out_dir / 'v1' / version
    version_dir.mkdir(parents=True, exist_ok=True)
    import pyarrow.parquet as pq
    manifest_tables = {}
    for name, table in tables.items():
        table_path = version_dir / f'{name}.parquet'
        pq.write_table(table, table_path, compression='zstd')
        # Record the compressed size per table so speed/cost/compression
        # can be measured from the manifest alone, without listing the
        # bucket (see docs/LIVE-INDEX-LOOP.md, "Instrumentation").
        manifest_tables[name] = {
            'file': f'{name}.parquet',
            'rows': table.num_rows,
            'columns': table.column_names,
            'bytes': table_path.stat().st_size,
        }
    index_manifest = {
        'version': 1,
        'index_version': version,
        'export_revision': EXPORT_REVISION,
        'generated_at': now.isoformat().replace('+00:00', 'Z'),
        'source_revision': source_revision,
        'previous_version': current_pointer.get('version') if current_pointer else None,
        'corpus': {
            'reviewed_manifest_sha256': manifest['sha256'],
            'files': manifest['files'],
            'bootstrapped': bootstrapped,
        },
        'tables': manifest_tables,
    }
    (version_dir / 'manifest.json').write_text(
        json.dumps(index_manifest, indent=2) + '\n', encoding='utf-8')
    pointer = latest_pointer(
        version, index_manifest_key(version),
        index_manifest['generated_at'], source_revision, manifest_tables)
    (out_dir / 'latest.json').write_text(
        json.dumps(pointer, indent=2) + '\n', encoding='utf-8')
    return version, index_manifest, True


def publish_reviewed_corpus(corpus_dir, config, source_revision='', now=None):
    """Upload the reviewed inputs + manifest to the corpus bucket.

    Used on the bootstrap run so the corpus becomes the source of truth for
    later runs. Returns the reviewed manifest.
    """
    now = now or datetime.now(timezone.utc)
    files = read_reviewed_files(corpus_dir)
    manifest = reviewed_manifest(files, source_revision, now)
    client = client_for(config)
    for name, data in files.items():
        client.put_object(reviewed_key(name), data, 'application/json')
    client.put_json(reviewed_manifest_key(), manifest)
    return manifest


def read_stored_reviewed_manifest(client):
    """Fetch the published reviewed manifest; None when absent or unreadable."""
    try:
        return client.get_json(reviewed_manifest_key())
    except (CorpusError, ValueError):
        return None


def publish_reviewed_corpus_if_changed(corpus_dir, config, source_revision='',
                                        now=None):
    """Publish the reviewed corpus unless it is already published unchanged.

    Issue #150 (A3): the reviewed manifest ``sha256`` is a pure content hash
    (see ``atlas_corpus.reviewed_manifest``), so when the candidate's hash
    matches the already-published manifest, re-uploading the same bytes is
    redundant publication work. Returns ``(manifest, receipt)`` where
    ``receipt['status']`` is ``'published'`` or ``'unchanged'``; the
    unchanged receipt is the explicit no-op publication record. Any doubt —
    a missing, unreadable or malformed stored manifest — takes the full
    publication path: a failure is never relabelled "unchanged".
    """
    now = now or datetime.now(timezone.utc)
    files = read_reviewed_files(corpus_dir)
    candidate = reviewed_manifest(files, source_revision, now)
    client = client_for(config)
    stored = read_stored_reviewed_manifest(client)
    if isinstance(stored, dict) and stored.get('sha256') == candidate['sha256']:
        receipt = {
            'status': 'unchanged',
            'sha256': candidate['sha256'],
            'files': len(candidate['files']),
            'source_revision': source_revision,
            'published_source_revision': stored.get('source_revision', ''),
            'reason': 'content manifest matches the published reviewed '
                      'corpus; upload skipped',
        }
        # F1: the content is current but the manifest may be stamped with
        # an older commit (main moved without touching a reviewed input).
        # Refresh only the manifest's source_revision so downstream
        # freshness checks see the corpus verified as of this revision,
        # without re-uploading identical file bytes. Re-read first and
        # write only if the stored content hash still matches, so a
        # concurrent content publish is never clobbered by a stale stamp.
        if source_revision and stored.get('source_revision') != source_revision:
            latest = read_stored_reviewed_manifest(client)
            if (isinstance(latest, dict)
                    and latest.get('sha256') == candidate['sha256']
                    and latest.get('source_revision') != source_revision):
                refreshed = dict(latest, source_revision=source_revision)
                client.put_json(reviewed_manifest_key(), refreshed)
                receipt['published_source_revision'] = source_revision
                receipt['source_revision_refreshed'] = True
        return candidate, receipt
    manifest = publish_reviewed_corpus(corpus_dir, config, source_revision, now)
    receipt = {
        'status': 'published',
        'sha256': manifest['sha256'],
        'files': len(manifest['files']),
        'source_revision': source_revision,
    }
    return manifest, receipt


def refresh_pointer_source_revision(client, pointer, source_revision):
    """Advance latest.json's source_revision without a new index version.

    F1/T3: when main moves without changing a reviewed input, the index
    content is already current; only the pointer's source_revision stamp
    lags. Rewrite the pointer in place (same version, generated_at and
    tables) so freshness checks compare against the verified revision
    instead of forcing a content-identical rebuild. Returns True when the
    pointer was rewritten.
    """
    if (not pointer or not source_revision
            or pointer.get('source_revision') == source_revision):
        return False
    refreshed = dict(pointer, source_revision=source_revision)
    put_atomic_pointer = getattr(client, 'put_json_with_cache_control', None)
    if put_atomic_pointer is not None:
        put_atomic_pointer(index_latest_key(), refreshed, 'no-cache')
    else:
        client.put_json(index_latest_key(), refreshed)
    return True


def publish_index(out_dir, version, manifest, config):
    """Upload a built version directory + pointer to the index bucket."""
    client = client_for(config, bucket=config.index_bucket or config.bucket)
    version_dir = Path(out_dir) / 'v1' / version
    uploaded = []
    for name in manifest['tables']:
        uploaded.append(client.put_object(
            index_table_key(version, name),
            (version_dir / f'{name}.parquet').read_bytes(),
            'application/vnd.apache.parquet'))
    uploaded.append(client.put_json(
        index_manifest_key(version),
        json.loads((version_dir / 'manifest.json').read_text(encoding='utf-8'))))
    # Pointer last: a reader that sees the new pointer sees a complete version.
    pointer = json.loads((Path(out_dir) / 'latest.json').read_text(encoding='utf-8'))
    # Do not first upload the bytes and then PATCH the cache metadata. A
    # public read between those operations can cache that generation with
    # GCS's default one-hour lifetime even after the metadata is fixed.
    put_atomic_pointer = getattr(client, 'put_json_with_cache_control', None)
    if put_atomic_pointer is not None:
        uploaded.append(put_atomic_pointer(index_latest_key(), pointer, 'no-cache'))
    else:
        uploaded.append(client.put_json(index_latest_key(), pointer))
    return uploaded


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--corpus-dir', type=Path,
                        help='Local directory holding the reviewed JSON files')
    source.add_argument('--corpus-store', action='store_true',
                        help='Download the reviewed corpus from object storage')
    parser.add_argument('--out', type=Path, default=ROOT / 'live-index',
                        help='Staging directory for the built index versions')
    parser.add_argument('--source-revision', default=None,
                        help='Source revision to record (default: git HEAD)')
    parser.add_argument('--publish', action='store_true',
                        help='Upload the new version to the index bucket')
    parser.add_argument('--force', action='store_true',
                        help='Rebuild even when the corpus is unchanged')
    parser.add_argument('--bootstrap-from', type=Path, default=None,
                        help='With --corpus-store, build from this local dir '
                             'and seed the corpus when the bucket has no '
                             'reviewed files yet (first run only)')
    args = parser.parse_args(argv)

    builder = load_parquet_builder()
    source_revision = args.source_revision or builder.git_revision()
    config = CorpusConfig.from_env()
    out_dir = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    # Stage timings, printed at the end so each run reports its own
    # download+build and publish durations (see "Instrumentation" in
    # docs/LIVE-INDEX-LOOP.md).
    t0 = time.monotonic()
    remote_pointer = None
    reviewed = {}

    if args.corpus_store:
        if not is_configured(config):
            print('Object storage is not configured: set ATLAS_CORPUS_BACKEND=gcs '
                  'with ATLAS_CORPUS_BUCKET (GCP), or the ATLAS_CORPUS_* S3/R2 '
                  'variables.', file=sys.stderr)
            return 1
        client = client_for(config)
        tmp = tempfile.TemporaryDirectory()
        try:
            try:
                _, reviewed = download_reviewed_corpus(client, tmp.name)
            except ReviewedCorpusMissing as exc:
                if args.bootstrap_from:
                    print(f'{exc} Bootstrapping from {args.bootstrap_from}.')
                    version, manifest, changed = build_index(
                        args.bootstrap_from, out_dir, source_revision,
                        force=args.force, bootstrapped=True)
                    # Seed even when the index itself is unchanged: the corpus
                    # is still empty and later runs must be able to use it.
                    seeded = publish_reviewed_corpus(
                        args.bootstrap_from, config, source_revision)
                    print(f'Seeded the reviewed corpus ({len(seeded["files"])} files).')
                else:
                    raise
            else:
                # The scheduler runs with --publish on an ephemeral out
                # dir, so the local pointer never survives a run: compare
                # against the published pointer instead (issue #373).
                # Without this the indexer republishes a new version every
                # 15 minutes even when the corpus is unchanged.
                remote_pointer = remote_manifest = None
                if args.publish:
                    index_client = client_for(
                        config, bucket=config.index_bucket or config.bucket)
                    remote_pointer = read_remote_pointer(index_client)
                    remote_manifest = read_remote_index_manifest(
                        index_client, remote_pointer)
                version, manifest, changed = build_index(
                    tmp.name, out_dir, reviewed['source_revision'], force=args.force,
                    remote_pointer=remote_pointer,
                    remote_manifest=remote_manifest)
        except CorpusError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            tmp.cleanup()
    else:
        try:
            version, manifest, changed = build_index(
                args.corpus_dir, out_dir, source_revision, force=args.force)
        except CorpusError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    if not changed:
        # F1: content unchanged, but the pointer may carry an older
        # source_revision than the corpus manifest was verified at
        # (main moved without touching a reviewed input). Refresh the
        # stamp in place; never burn a version for it (T3).
        if args.corpus_store and args.publish and remote_pointer is not None:
            index_client = client_for(
                config, bucket=config.index_bucket or config.bucket)
            if refresh_pointer_source_revision(
                    index_client, remote_pointer, reviewed['source_revision']):
                print(f"Refreshed latest.json source_revision to "
                      f"{reviewed['source_revision']} (index content "
                      f"unchanged at {version}).")
        print(f'Index up to date at {version}; nothing to publish '
              f'(download+build {time.monotonic() - t0:.1f}s).')
        return 0
    total = sum(table['rows'] for table in manifest['tables'].values())
    total_bytes = sum(table.get('bytes', 0)
                      for table in manifest['tables'].values())
    print(f'Built index {version}: {len(manifest["tables"])} tables, '
          f'{total} rows, {total_bytes} bytes, from '
          f'{manifest["corpus"]["reviewed_manifest_sha256"][:12]} '
          f'(download+build {time.monotonic() - t0:.1f}s).')
    if args.publish:
        if not is_configured(config):
            print('Object storage is not configured: set ATLAS_CORPUS_BACKEND=gcs '
                  'with ATLAS_CORPUS_BUCKET (GCP), or the ATLAS_CORPUS_* S3/R2 '
                  'variables.', file=sys.stderr)
            return 1
        if not config.index_bucket:
            print('ATLAS_CORPUS_INDEX_BUCKET is not set; cannot publish.',
                  file=sys.stderr)
            return 1
        publish_started = time.monotonic()
        uploaded = publish_index(out_dir, version, manifest, config)
        print(f'Published {len(uploaded)} objects to {config.index_bucket}; '
              f'latest.json now points at {version} '
              f'(publish {time.monotonic() - publish_started:.1f}s).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
