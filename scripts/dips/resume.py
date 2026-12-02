#!/usr/bin/env python3
"""Start existing runtime containers without executing initialization jobs."""
import json
from pathlib import Path
import subprocess
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
RESUME_TIMEOUT = 600
LAYER_TIMEOUT = 210
POLL_INTERVAL = 2


def runtime_services(config):
    if config.get('name') != 'local-network-dips-samuel':
        raise ValueError('Expected the isolated local-network-dips-samuel project')
    services = config['services']
    initializers = set()
    for service in services.values():
        for name, dependency in service.get('depends_on', {}).items():
            if name not in services:
                raise ValueError(f'Unknown dependency: {name}')
            if dependency.get('condition') == 'service_completed_successfully':
                initializers.add(name)
    if not initializers or not initializers < services.keys():
        raise ValueError('Cannot separate runtime services from initialization jobs')
    return sorted(services.keys() - initializers)


def runtime_layers(config):
    pending = set(runtime_services(config))
    layers = []
    while pending:
        layer = sorted(name for name in pending
                       if not pending.intersection(config['services'][name].get('depends_on', {})))
        if not layer:
            raise ValueError('Runtime dependency cycle: ' + ', '.join(sorted(pending)))
        layers.append(layer)
        pending.difference_update(layer)
    return layers


def command_timeout(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise RuntimeError('Runtime resume deadline exceeded')
    return min(60, remaining)


def container_states(deadline):
    raw = subprocess.check_output(
        [str(ROOT/'scripts/dips/compose.sh'), 'ps', '--all', '--no-trunc', '--format', 'json'],
        text=True, timeout=command_timeout(deadline))
    # Compose versions emit either an array or one JSON object per line.
    try:
        rows = json.loads(raw)
        rows = rows if isinstance(rows, list) else [rows]
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    result = {}
    for row in rows:
        result.setdefault(row['Service'], []).append(row)
    return result


def runtime_containers(states, names):
    result = {}
    for name in names:
        rows = states.get(name, [])
        if len(rows) != 1 or not re.fullmatch(r'[0-9a-f]{64}', rows[0].get('ID', '')):
            raise RuntimeError(f'Expected one existing container for {name}; resume cannot provision containers')
        result[name] = rows[0]
    return result


def wait_ready(config, names, identities, deadline):
    requires_health = {dependency
                       for service in config['services'].values()
                       for dependency, settings in service.get('depends_on', {}).items()
                       if settings.get('condition') == 'service_healthy'}
    while True:
        rows = runtime_containers(container_states(deadline), names)
        waiting = []
        for name, row in rows.items():
            if row['ID'] != identities[name]:
                raise RuntimeError(f'Container changed during resume: {name}')
            state, health = row.get('State'), row.get('Health') or ''
            if state in ('exited', 'dead', 'removing'):
                raise RuntimeError(f'{name} stopped during resume (state={state}, exit={row.get("ExitCode")})')
            healthcheck = config['services'][name].get('healthcheck') or {}
            needs_health = (name in requires_health or bool(health)
                            or bool(healthcheck.get('test')) and not healthcheck.get('disable'))
            if state != 'running' or (needs_health and health != 'healthy'):
                waiting.append(f'{name}={state}/{health or "no health status"}')
        if not waiting:
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError('Runtime readiness timed out: ' + ', '.join(waiting))
        time.sleep(min(POLL_INTERVAL, remaining))


def main():
    config = json.loads((ROOT/'.dips/compose.json').read_text())
    layers = runtime_layers(config)
    names = [name for layer in layers for name in layer]
    deadline = time.monotonic() + RESUME_TIMEOUT
    # Fail before any start if any runtime container is absent or ambiguous.
    existing = runtime_containers(container_states(deadline), names)
    identities = {name: row['ID'] for name, row in existing.items()}
    for layer in layers:
        print('Resume runtime layer: ' + ', '.join(layer), flush=True)
        # Direct container starts have no dependency expansion. In particular,
        # Docker cannot rerun any completed initialization job here.
        subprocess.run([sys.executable, str(ROOT/'scripts/dips/docker_local.py'),
                        'container', 'start', *[identities[name] for name in layer]],
                       check=True, timeout=command_timeout(deadline))
        wait_ready(config, layer, identities, min(deadline, time.monotonic() + LAYER_TIMEOUT))
    # Recheck earlier layers in case a service failed while dependents started.
    wait_ready(config, names, identities, deadline)
    print(f'Resumed {len(names)} runtime containers; initialization jobs were not started.', flush=True)


if __name__ == '__main__':
    main()
