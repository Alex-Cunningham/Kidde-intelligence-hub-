"""Run a qualified batch through immutable storage and configured destinations.

This is an integration entry point, not a source qualifier. A release requires
hash-bound importer evidence, independent source proofs, and the existing hold
registry. Provider captures without those inputs cannot reach the database.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
from pipeline import Releases, canonical, read_verified, sha

PROOFS = ('source_identity', 'own_product', 'source_date', 'historical_holds')


def load_batch(manifest_path, *, expected_manifest_sha256, source_config):
    manifest_path = Path(manifest_path)
    manifest = read_verified(manifest_path, expected_manifest_sha256)
    root = manifest_path.parent.resolve()
    def artifact(spec):
        path = (root / spec['path']).resolve()
        if not path.is_relative_to(root):
            raise ValueError('ARTIFACT_PATH_OUTSIDE_BATCH')
        return read_verified(path, spec['sha256'])
    route = manifest['retailer']
    contract = source_config.get(route, {})
    if route == 'Amazon' or contract.get('status') == 'PAUSED_BY_USER':
        raise ValueError('RETAILER_PAUSED_BY_USER')
    if contract.get('status') != 'QUALIFIED_WEEKLY_DELTA':
        raise ValueError('SOURCE_CONTRACT_NOT_QUALIFIED')
    if manifest.get('contract_sha256') != contract.get('contract_sha256'):
        raise ValueError('SOURCE_CONTRACT_HASH_MISMATCH')
    rows = artifact(manifest['normalized_rows'])
    if not isinstance(rows, list) or not rows:
        raise ValueError('NONEMPTY_QUALIFIED_BATCH_REQUIRED')
    rows_hash = sha(canonical(rows).encode())
    keys = [r.get('ObservationKey') for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError('INCOMING_DUPLICATE_IDENTITY')
    # No proof from a different source, batch or normalized projection is valid.
    for name in PROOFS:
        proof = artifact(manifest['proofs'][name])
        if (proof.get('result') != 'PASS' or proof.get('retailer') != route or
                proof.get('rows_sha256') != rows_hash or
                sorted(proof.get('observation_keys', [])) != sorted(keys)):
            raise ValueError('INVALID_SOURCE_PROOF:' + name)
    importer = artifact(manifest['importer_result'])
    if (importer.get('rows_sha256') != rows_hash or
            importer.get('first_imported') != len(rows) or
            importer.get('replay_imported') != 0 or
            importer.get('replay_duplicates') != len(rows) or
            importer.get('quarantined') != 0):
        raise ValueError('IMPORTER_FIRST_AND_REPLAY_REQUIRED')
    if any(r.get('Retailer') != route for r in rows):
        raise ValueError('BATCH_RETAILER_BOUNDARY_CONFLICT')
    for row in rows:
        # The live model uses Written, Year and Month. Valid review text alone
        # must not silently disappear from its written-review/date measures.
        written = int(bool(row.get('ReviewText') and row['ReviewText'].strip()))
        if (type(row.get('Written')) is not int or row['Written'] != written or
                row.get('Month') != row['SourceDate'][:7] or
                row.get('Year') != row['SourceDate'][:4]):
            raise ValueError('MODEL_PROJECTION_FIELDS_DO_NOT_RECONCILE')
    return manifest, rows, dict(rows_sha256=rows_hash,
        proof_manifest_sha256=expected_manifest_sha256,
        source_identity_verified=True, own_product_verified=True,
        source_date_verified=True, importer_first_and_replay_passed=True,
        historical_holds_reconciled=True)


def process(store, manifest_path, manifest_sha, config, adapters):
    manifest, rows, qualification = load_batch(manifest_path,
        expected_manifest_sha256=manifest_sha, source_config=config['source_routes'])
    required = {'reporting', 'powerbi-source', 'powerbi-model'}
    if set(adapters) != required:
        raise ValueError('ALL_THREE_PUBLICATION_DESTINATIONS_REQUIRED')
    result = store.ingest(manifest['batch_id'], manifest['accepted_parent'], rows,
                          qualification=qualification, destinations=sorted(required))
    release = result['release']
    if result['added']:
        for destination in ('powerbi-source', 'powerbi-model', 'reporting'):
            store.publish(release, destination, adapters[destination])
        store.activate(release)
    return dict(result, active_release=store.active(),
                publication_verified=store.active() == release,
                amazon_collected=False, production_azure_sql_modified=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--database', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    config = json.loads((Path(__file__).parent / 'config/integration.json').read_text())
    # Validate before loading any publishing credentials or opening the database.
    manifest, _, _ = load_batch(args.manifest, expected_manifest_sha256=args.manifest_sha256,
                               source_config=config['source_routes'])
    from http_destination import HttpDestination
    publication = config['machine_publication']
    endpoints = publication.get('destination_endpoints', {})
    adapters = {}
    for name in ('reporting', 'powerbi-source', 'powerbi-model'):
        spec = endpoints.get(name, {})
        if name == 'powerbi-source' and spec.get('type') == 'graph_selected_file':
            from sharepoint import GraphSource
            token = os.environ.get(spec.get('token_env', ''), '')
            adapters[name] = GraphSource(spec.get('drive_id'), spec.get('file_item_id'),
                token, expected_parent=manifest['accepted_parent'],
                conditional_replace_verified=spec.get('conditional_replace_live_verified', False))
            continue
        endpoint = os.environ.get(spec.get('secret_env', ''), '')
        if not endpoint or not spec.get('allowed_hosts'):
            raise SystemExit('PUBLICATION_ADAPTERS_NOT_CONFIGURED_NO_DATABASE_WRITE')
        adapters[name] = HttpDestination(endpoint, spec['allowed_hosts'])
    if not Path(args.database).is_file():
        raise SystemExit('VERIFIED_PERSISTENT_DATABASE_REQUIRED')
    store = Releases(args.database)
    try:
        result = process(store, args.manifest, args.manifest_sha256, config, adapters)
        Path(args.output).write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps({k: result[k] for k in ('active_release', 'added', 'publication_verified')}))
    finally:
        store.db.close()


if __name__ == '__main__': main()
