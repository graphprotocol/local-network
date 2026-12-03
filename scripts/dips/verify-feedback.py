#!/usr/bin/env python3
"""Require a new successful cron observation for this run's agreement."""
import json
import re
import time

import smoke
import verification as verify

ROOT = smoke.ROOT


def main():
    with verify.stage(ROOT, 'feedback') as evidence:
        verify.verify_run(evidence, ROOT)
        deployment = evidence['deployment']
        if not re.fullmatch(r'Qm[1-9A-HJ-NP-Za-km-z]{44}', deployment):
            raise RuntimeError('Invalid fixture CID')
        since = verify.timestamp(evidence['stages']['feedback']['startedAt'])

        def observed():
            raw = smoke.sql('''SELECT row_to_json(t)::text FROM (
              SELECT observation,"observedAt","submittedAt","submittedCount","lastError","requestId"
              FROM "DipsIndexingObservations"
              WHERE "deploymentId"=''' + "'" + deployment + "'" + '''
              AND "networkCaip2Id"='eip155:1337' AND "indexedNetworkCaip2Id"='eip155:1337'
            ) t''')
            row = json.loads(raw) if raw else None
            if verify.valid_observation(row, evidence['agreements'], since, time.time()):
                return row
            return None

        row = smoke.wait('Fresh Studio RPC, event, and healthy sync evidence matches this agreement',
                         observed, timeout=240)
        status = smoke.gql('http://127.0.0.1:17601/status',
            '{indexingStatuses(subgraphs:["' + deployment + '"]){subgraph health synced paused '
            'entityCount chains{latestBlock{number} chainHeadBlock{number}}}}')['indexingStatuses']
        if len(status) != 1 or status[0]['subgraph'] != deployment or not verify.healthy(status[0]):
            raise RuntimeError('Direct indexer status is not healthy, synced, and unpaused')
        verify.same_block(evidence['chain']['checkpoint'])
        evidence.update(studioObservation=row['observation'], indexerStatus=status, feedbackFailures=[],
                        observationMetadata={k: v for k, v in row.items() if k != 'observation'})


if __name__ == '__main__':
    main()
