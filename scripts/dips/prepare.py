#!/usr/bin/env python3
"""Create isolated source checkouts. Never switch or build a sibling checkout."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / '.dips' / 'sources'


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True)


def artifact_patterns(name):
    # Explicit build outputs only. Do not trust .gitignore to hide source edits.
    patterns = ['node_modules/']
    if name in ('dipper', 'indexer-rs', 'gateway-x'):
        patterns += ['/target/']
    if name == 'subgraph-studio':
        patterns += [
            '/.turbo/', '/packages/*/.turbo/', '/packages/*/.tsbuildinfo/',
            '/packages/*/tsconfig.tsbuildinfo', '/packages/*/dist/',
            '/packages/shared/lib/', '/packages/ui/.next/',
            '/packages/db/prisma/generated-client/',
            '/packages/db/prisma/generated-client-studio/',
            '/packages/keys/test-private.pem', '/packages/keys/test-public.pem',
        ]
    return patterns


def validate_sources(target, name, check_tracked=True):
    if check_tracked:
        status = subprocess.check_output(
            ['git', 'status', '--porcelain', '--untracked-files=no'], cwd=target, text=True)
        if status:
            raise SystemExit(f'{target} has tracked changes. Preserve them before preparing sources.')
    # Include ignored files too, except the exact artifact allowlist. Git prunes
    # excluded directories, so this does not walk node_modules or Rust targets.
    command = ['git', 'ls-files', '--others', '-z']
    command += ['--exclude=' + pattern for pattern in artifact_patterns(name)]
    untracked = subprocess.check_output(command, cwd=target, text=True).split('\0')
    unexpected = [path for path in untracked if path]
    if unexpected:
        raise SystemExit(f'{target} has unexpected untracked files: {unexpected!r}. Preserve or move them before preparing sources.')


def prepare():
    versions = json.loads((ROOT / 'dips/versions.json').read_text())
    SOURCES.mkdir(parents=True, exist_ok=True)
    for name, pin in versions.items():
        target = SOURCES / name
        revision = pin['revision']
        fresh = not target.exists()
        if fresh:
            sibling = ROOT.parent / name
            if (sibling / '.git').exists():
                run('git', 'clone', '--no-checkout', str(sibling), str(target))
                run('git', 'remote', 'set-url', 'origin', 'git@github.com:' + pin['repository'] + '.git', cwd=target)
            else:
                run('git', 'clone', '--no-checkout', 'git@github.com:' + pin['repository'] + '.git', str(target))
        # Preserve failed builds and user edits. Never reset an existing checkout.
        validate_sources(target, name, check_tracked=not fresh)
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=target, text=True).strip()
        wanted = subprocess.run(['git', 'rev-parse', '--verify', revision + '^{commit}'], cwd=target, capture_output=True, text=True)
        if wanted.returncode:
            # A local integration pin can precede its upstream push.
            sibling = ROOT.parent / name
            available = subprocess.run(['git', '-C', str(sibling), 'cat-file', '-e', revision + '^{commit}'], capture_output=True)
            if available.returncode == 0:
                run('git', 'fetch', str(sibling), revision, cwd=target)
            else:
                run('git', 'fetch', 'origin', pin['base'], cwd=target)
            wanted = subprocess.run(['git', 'rev-parse', '--verify', revision + '^{commit}'], cwd=target, capture_output=True, text=True, check=True)
        resolved = wanted.stdout.strip()
        # Only a clone created by this invocation may have an empty worktree.
        if fresh or head != resolved:
            run('git', 'checkout', '--detach', resolved, cwd=target)
        print(f'{name}: {resolved}')


if __name__ == '__main__':
    prepare()
