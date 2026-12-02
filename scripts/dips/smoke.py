#!/usr/bin/env python3
"""Exercise the real Studio deployment router and wait for an accepted agreement."""
import json
from pathlib import Path
import subprocess
import time
import urllib.request

import verification as verify

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = str(ROOT / 'scripts/dips/compose.sh')

def run(*args):
    return subprocess.check_output([COMPOSE, *args], cwd=ROOT, text=True, timeout=240)

def sql(query):
    return run('exec','-T','postgres','psql','-U','postgres','-d','studio','-At','-v','ON_ERROR_STOP=1','-c',query).strip()

def gql(url, query):
    req=urllib.request.Request(url, data=json.dumps({'query':query}).encode(), headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req, timeout=10) as response:
        body=json.load(response)
    if body.get('errors'): raise RuntimeError(body['errors'])
    return body['data']

def wait(label, check, timeout=300):
    deadline=time.monotonic()+timeout
    last=None
    while time.monotonic()<deadline:
        try:
            result=check()
            if result:
                print('PASS:', label, flush=True)
                return result
        except (OSError, RuntimeError, KeyError, IndexError) as error: last=str(error)
        time.sleep(3)
    raise RuntimeError(f'Timed out: {label}; last error: {last}')

def check(evidence):
    evidence['testedSources'] = verify.source_pins(ROOT)
    verify.local_chain()
    evidence['chain'] = {'chainId': 1337, 'checkpoint': verify.block()}
    config = json.loads(run('exec', '-T', 'indexer-service', 'cat',
                            '/opt/config/indexing-payments.json'))
    evidence['subgraphService'] = config['subgraphServiceAddress']
    def router_ready():
        with urllib.request.urlopen('http://127.0.0.1:4001/deploy',timeout=5) as response:
            return response.status==200
    wait('Studio deployment router is ready',router_ready,timeout=90)
    sql('''INSERT INTO "Users" ("ethAddress","deployKey") VALUES
      ('0x0000000000000000000000000000000000001337','local-dips-smoke-key') ON CONFLICT ("ethAddress") DO NOTHING;
      INSERT INTO "Subgraphs" (name,"displayName","userId",categories)
      SELECT 'dips-local-smoke','DIPS local smoke',id,ARRAY[]::text[] FROM "Users"
      WHERE "deployKey"='local-dips-smoke-key' ON CONFLICT ("userId",name) DO NOTHING;''')
    version='v'+evidence['runId']
    output=run('run','--rm','--no-deps','--volume',f'{ROOT}/dips/fixture:/opt/fixture:ro',
        '-e',f'DIPS_TEST_VERSION={version}','--entrypoint','bash','payments-subgraph','/opt/dips/deploy-fixture.sh')
    print(output,flush=True)
    rows=sql(f'''SELECT v."deploymentId" || '|' || v."indexingMode" FROM "SubgraphVersions" v
      JOIN "Subgraphs" s ON s.id=v."subgraphId"
      JOIN "Users" u ON u.id=s."userId"
      WHERE s.name='dips-local-smoke' AND u."deployKey"='local-dips-smoke-key'
      AND v.label='{version}';''')
    deployment, mode=rows.split('|')
    if mode != 'dips': raise RuntimeError(f'Studio used {mode}, expected dips')
    print('PASS: Studio persisted DIPS mode for '+deployment,flush=True)
    dephex=verify.deployment_hex(deployment)
    query='{ indexingAgreements(where:{subgraphDeploymentId:"'+dephex+'",state:Accepted}) { id indexer allocationId tokensCollected } }'
    agreement=wait('Dipper offer accepted on chain and indexed by payments subgraph',
        lambda:gql('http://127.0.0.1:18000/subgraphs/name/indexing-payments',query)['indexingAgreements'])
    ticks=wait('Indexer started the unpublished deployment',
        lambda:gql('http://127.0.0.1:18000/subgraphs/id/'+deployment,'{ ticks { id block } }')['ticks'])
    def unpublished_allocation():
        data=gql('http://127.0.0.1:18000/subgraphs/name/graph-network',
            '{subgraphDeployment(id:"'+dephex+'"){activeSubgraphCount indexerAllocations(where:{status:Active}){id}}}')['subgraphDeployment']
        if data and int(data['activeSubgraphCount'])!=0:
            raise RuntimeError('Test deployment was published; this must exercise unpublished discovery')
        expected = {a['allocationId'].lower() for a in agreement}
        actual = {a['id'].lower() for a in data['indexerAllocations']} if data else set()
        return data if expected and expected <= actual else None
    network=wait('Unpublished deployment has an active network allocation',unpublished_allocation)
    verify.same_block(evidence['chain']['checkpoint'])
    evidence.update(deployment=deployment, indexingMode=mode, agreements=agreement,
                    ticks=ticks, network=network, version=version)


def main():
    with verify.stage(ROOT, 'smoke', fresh=True) as evidence:
        check(evidence)


if __name__ == '__main__':
    main()
