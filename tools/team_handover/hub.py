#!/usr/bin/env python3
"""Portable, non-spending entry point. No credentials are installed or copied."""
import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read_json(path):
    with path.open(encoding='utf-8') as stream:
        return json.load(stream)


def doctor(root=ROOT):
    policy = read_json(root / 'tools/provider_runtime/config/execution-policy.json')
    manifest = read_json(root / 'docs/handover/assets.json')
    installed = [p.parent.name for p in (root / '.agents/skills').glob('*/SKILL.md')]
    return {
        'python_supported': sys.version_info >= (3, 12),
        'python_version': sys.version.split()[0],
        'git_available': shutil.which('git') is not None,
        'node_available': shutil.which('node') is not None,
        'repo_skills': sorted(installed),
        'paid_collection_paused': policy.get('paid_collection_paused') is True,
        'amazon_paused': policy.get('amazon_paused') is True,
        'local_setup_ready': sys.version_info >= (3, 12) and len(installed) == 3,
        'live_end_to_end_ready': False,
        'transfer_complete': False,
        'external_assets': [{k: a[k] for k in ('name', 'status')} for a in manifest['assets']],
        'message': 'Local checks do not verify account access, live data, ownership transfer or provider balances.'
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['doctor', 'test', 'readiness', 'control-check'])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--run-id', default=None)
    args = parser.parse_args(argv)
    if args.command == 'doctor':
        result = doctor()
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
        return 0 if result['local_setup_ready'] else 2
    if args.command == 'test':
        suites = [(ROOT / 'tools/provider_runtime', 'tests'),
                  (ROOT / 'tools/release_runtime', 'tests'),
                  (ROOT / 'tools/team_handover', 'tests')]
        for cwd, suite in suites:
            result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', suite, '-q'], cwd=cwd)
            if result.returncode:
                return result.returncode
        return 0
    if args.command == 'readiness':
        if not args.output:
            parser.error('readiness requires --output pointing to a private working file')
        return subprocess.run([sys.executable, str(ROOT / 'tools/release_runtime/readiness.py'), '--output', str(args.output.resolve()), '--require-ready'], cwd=ROOT).returncode
    if not args.run_id:
        parser.error('control-check requires a fresh --run-id; GitHub read access is required')
    # This mode reads GitHub control state, never provider keys or provider endpoints.
    return subprocess.run([sys.executable, 'run.py', '--run-id', args.run_id, '--check-controls'], cwd=ROOT / 'tools/provider_runtime').returncode


if __name__ == '__main__':
    raise SystemExit(main())
