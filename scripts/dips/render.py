#!/usr/bin/env python3
"""Render an isolated Compose project from the baseline and explicit DIPS changes."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / '.dips'
PROJECT = 'local-network-dips'


def render(base):
    base['name'] = PROJECT
    services = base['services']
    for name in ['block-explorer', 'eligibility-oracle-node', 'iisa-scoring', 'start-indexing', 'ready']:
        services.pop(name, None)
    for service in services.values():
        service.pop('container_name', None)
        service.pop('profiles', None)
        for port in service.get('ports', []):
            port['host_ip'] = '127.0.0.1'
            published = int(port['published'])
            port['published'] = str(published if published in (5000,8545,4001) else published + 10000)
    # The baseline shell must hand SIGTERM to the IPFS daemon in this project.
    ipfs_command = services['ipfs']['command']
    ipfs_script, replaced = re.subn(r'(?m)^([ \t]*)ipfs daemon[ \t]*(\n)?\Z',
                                    r'\1exec ipfs daemon\2', ipfs_command[-1])
    if replaced != 1:
        raise ValueError('Expected the baseline IPFS command to end with ipfs daemon')
    services['ipfs']['command'] = [*ipfs_command[:-1], ipfs_script]
    services['redpanda']['command'] = [arg.replace('EXTERNAL://localhost:29092','EXTERNAL://localhost:39092') for arg in services['redpanda']['command']]
    for kind in ['networks', 'volumes']:
        for config in base.get(kind, {}).values():
            config.pop('name', None)
    # Force a fresh local chain, regardless of the caller's shell settings.
    services['chain']['environment'] = {'FORK_RPC_URL': ''}
    services['chain']['healthcheck']['start_period'] = '180s'
    services['chain']['entrypoint'] = ['anvil','--host=0.0.0.0','--chain-id=1337','--base-fee=0','--block-time=1','--preserve-historical-states','--state','/data/anvil-state.json']
    services['victorialogs'] = {'image':'victoriametrics/victoria-logs:v1.52.0','command':['-retentionPeriod=1d']}
    services['graph-contracts']['environment'] = {'FORK_RPC_URL': ''}
    services['graph-contracts']['build'] = {'context': str(ROOT), 'dockerfile': 'dips/Dockerfile.contracts', 'args': {'CONTRACTS_COMMIT': versions['contracts']['revision']}}
    services['graph-contracts']['image'] = 'local-network-dips-contracts:local'
    shared = [bind(ROOT / 'shared', '/opt/shared'), bind(ROOT / '.env', '/opt/config/.env'), volume('config-local', '/opt/config'), bind(ROOT / 'scripts/dips', '/opt/dips')]
    def once(image, entrypoint, command, deps):
        return {'image': image, 'entrypoint': entrypoint, 'command': command, 'volumes': shared,
                'depends_on': {d: {'condition': c} for d,c in deps.items()}}
    services['dips-contracts'] = once('local-network-dips-contracts:local', ['bash','-ec'], ['set -a; source /opt/config/.env; node /opt/dips/contracts.cjs'], {'graph-contracts':'service_completed_successfully'})
    services['dips-config'] = once('python:3.12-slim', ['bash','-ec'], ['set -a; source /opt/config/.env; python /opt/dips/configure.py'], {'dips-contracts':'service_completed_successfully'})
    services['payments-subgraph'] = {
        'build': {'context':str(ROOT),'dockerfile':'dips/Dockerfile.payments'},
        'volumes':shared, 'depends_on':{'dips-config':{'condition':'service_completed_successfully'},'graph-node':{'condition':'service_healthy'}}}
    services['dips-topics'] = {
        'image':services['redpanda']['image'], 'entrypoint':['bash','-ec'],
        'command':['for topic in studio.local.dips.indexing.requests dipper.subgraph.indexing.agreement.events; do rpk topic describe "$$topic" -X brokers=redpanda:9092 >/dev/null 2>&1 || rpk topic create "$$topic" --partitions 3 -X brokers=redpanda:9092; done'],
        'depends_on':{'redpanda':{'condition':'service_healthy'}}}
    services['block-oracle']['depends_on']['subgraph-deploy'] = {'condition':'service_completed_successfully'}
    services['graph-tally-escrow-manager']['depends_on']['dips-indexer-ready'] = {'condition':'service_completed_successfully'}
    services['dips-indexer-ready'] = once('python:3.12-slim', ['bash','-ec'], ['set -a; source /opt/config/.env; python /opt/dips/wait-indexer.py'], {'indexer-service':'service_healthy','payments-subgraph':'service_completed_successfully'})
    services['dipper'] = {
        'image':'local-network-dips-dipper:local', 'command':['/opt/config/dipper.json'],
        'ports':[{'target':9000,'published':'19000','host_ip':'127.0.0.1'}],
        'volumes':[volume('config-local','/opt/config',True)],
        'depends_on':{'dips-topics':{'condition':'service_completed_successfully'},'payments-subgraph':{'condition':'service_completed_successfully'},'iisa':{'condition':'service_healthy'},'dips-indexer-ready':{'condition':'service_completed_successfully'}},
        'restart':'on-failure:3'}
    services['indexer-service']['build'] = {'context':str(ROOT),'dockerfile':'dips/Dockerfile.indexer-runtime'}
    services['indexer-service']['volumes'] = shared
    services['indexer-service']['depends_on']['payments-subgraph'] = {'condition':'service_completed_successfully'}
    services['indexer-agent']['build'] = {'context':str(ROOT),'dockerfile':'dips/Dockerfile.agent-runtime'}
    services['indexer-agent']['volumes'].append(bind(ROOT/'scripts/dips/agent.sh','/opt/run.sh'))
    services['indexer-agent']['environment'] = {'INDEXER_AGENT_ENABLE_DIPS':'true','INDEXER_AGENT_INDEXING_PAYMENTS_SUBGRAPH_ENDPOINT':'http://graph-node:8000/subgraphs/name/indexing-payments'}
    services['indexer-agent']['depends_on']['subgraph-deploy'] = {'condition':'service_completed_successfully'}
    services['indexer-agent']['depends_on']['payments-subgraph'] = {'condition':'service_completed_successfully'}
    services['subgraph-deploy']['build']['args']['NETWORK_SUBGRAPH_COMMIT'] = versions['graph-network-subgraph']['revision']
    services['subgraph-deploy']['volumes'].append(bind(ROOT/'scripts/dips','/opt/dips'))
    services['subgraph-deploy']['entrypoint']=['bash','/opt/dips/network-subgraphs.sh']
    services['gateway']['build'] = {'context':str(ROOT),'dockerfile':'dips/Dockerfile.gateway'}
    # Baseline launchers stay unchanged. These local copies exec their daemons.
    for name in ['gateway', 'graph-node', 'graph-tally-aggregator', 'graph-tally-escrow-manager', 'tap-agent']:
        services[name]['volumes'].append(bind(ROOT/f'scripts/dips/{name}.sh', '/opt/dips-runtime.sh'))
        services[name]['entrypoint'] = ['bash', '/opt/dips-runtime.sh']
    services['iisa'] = {
        'image':'local-network-dips-iisa:local', 'environment':{'SCORES_FILE_PATH':'/app/scores/indexer_scores.json'},
        'volumes':[volume('iisa-scores','/app/scores')],
        'healthcheck':{'test':['CMD','curl','-f','http://localhost:8080/health'],'interval':'5s','retries':30},
        'depends_on':{'iisa-fixture':{'condition':'service_completed_successfully'}}}
    services['iisa-fixture'] = {'image':'python:3.12-slim','entrypoint':['python','/opt/dips/iisa-fixture.py'],
        'volumes':[bind(ROOT/'scripts/dips','/opt/dips'),bind(ROOT/'containers/indexing-payments/iisa/seed_scores.json','/opt/seed.json'),volume('iisa-scores','/app/scores')]}
    # Studio runs an isolated checkout. It never mounts the active development checkout.
    studio_shared = [bind(STATE/'sources/subgraph-studio','/app',False),volume('config-local','/opt/config',True),bind(ROOT/'scripts/dips','/opt/dips')]
    for name,component in [('studio-api','api'),('studio-ui','ui'),('studio-query-proxy','query-proxy'),('studio-deployment-router','deployment-router'),('studio-cron','cron'),('studio-dips-consumer','consumer'),('studio-migrate','migrate')]:
        service = services.get(name,{})
        service.pop('build',None)
        service['image']='local-network-dips-studio:base'
        service['entrypoint']=['bash','/opt/dips/studio.sh']
        service['command']=[component]
        service['volumes']=studio_shared
        service['depends_on']={'dips-config':{'condition':'service_completed_successfully'},'studio-redis':{'condition':'service_healthy'},'dips-topics':{'condition':'service_completed_successfully'}}
        if component != 'migrate': service['depends_on']['studio-migrate']={'condition':'service_completed_successfully'}
        services[name]=service
    # Completion dependencies protect first provisioning only. Direct runtime
    # dependencies also protect starts after those jobs have already completed.
    runtime_dependencies = {
        'graph-node': ['chain', 'postgres', 'ipfs'],
        'block-oracle': ['chain', 'graph-node'],
        'indexer-agent': ['chain', 'postgres', 'graph-node'],
        'indexer-service': ['chain', 'postgres', 'graph-node', 'indexer-agent'],
        'graph-tally-aggregator': ['chain'],
        'graph-tally-escrow-manager': ['chain', 'graph-node', 'redpanda', 'indexer-service'],
        'tap-agent': ['chain', 'postgres', 'graph-node', 'indexer-agent'],
        'gateway': ['indexer-service', 'graph-node', 'redpanda'],
        'dipper': ['chain', 'postgres', 'graph-node', 'redpanda', 'indexer-service', 'iisa'],
    }
    for name in ['studio-api', 'studio-ui', 'studio-query-proxy', 'studio-deployment-router',
                 'studio-cron', 'studio-dips-consumer', 'studio-migrate']:
        runtime_dependencies[name] = ['postgres', 'graph-node', 'ipfs', 'redpanda']
    for name in ['studio-ui', 'studio-query-proxy', 'studio-deployment-router']:
        runtime_dependencies[name].append('studio-api')
    for name, dependencies in runtime_dependencies.items():
        for dependency in dependencies:
            services[name]['depends_on'][dependency] = {'condition': 'service_healthy'}
    # A read-only config volume cannot create a nested .env bind mount on first boot.
    services['dips-volume-init'] = {
        'image':'python:3.12-slim',
        'command':['python','-c','from pathlib import Path; Path("/opt/config/.env").touch(exist_ok=True)'],
        'volumes':[volume('config-local','/opt/config')]}
    for name,service in services.items():
        # Keep application daemons out of PID 1 and reap child processes.
        service['init'] = True
        service['stop_signal'] = 'SIGTERM'
        service['stop_grace_period'] = '120s' if name == 'chain' else '30s'
        if name != 'dips-volume-init' and any(mount.get('source') == 'config-local' for mount in service.get('volumes',[])):
            service.setdefault('depends_on',{})['dips-volume-init']={'condition':'service_completed_successfully'}
    return base


def bind(source,target,read_only=True):
    return {'type':'bind','source':str(source),'target':target,'read_only':read_only}


def volume(source,target,read_only=False):
    return {'type':'volume','source':source,'target':target,'read_only':read_only}


versions=json.loads((ROOT/'dips/versions.json').read_text())
if __name__ == '__main__':
    subprocess.run([sys.executable, str(ROOT/'scripts/dips/docker_local.py'), '--check'], check=True)
    STATE.mkdir(exist_ok=True)
    fixture_keys=set(re.findall(r'^([A-Z][A-Z0-9_]*)=', (ROOT/'.env').read_text(), re.M))
    compose_env={key:value for key,value in os.environ.items() if key not in fixture_keys}
    raw=subprocess.check_output([sys.executable,str(ROOT/'scripts/dips/docker_local.py'),'compose','--project-name',PROJECT,'--env-file',str(ROOT/'.env'),'-f',str(ROOT/'docker-compose.yaml'),'--profile','studio','--profile','indexing-payments','config','--format','json'],cwd=ROOT,env=compose_env)
    output=STATE/'compose.json'
    output.write_text(json.dumps(render(json.loads(raw)),indent=2)+'\n')
    print(f'Rendered {output}. Run with project name {PROJECT}.')
