#!/usr/bin/env python3
"""Verify live gateway indexing and an existing canonical indexing payment."""
import shlex

import smoke
import verification as verify

ROOT = smoke.ROOT


def main():
    with verify.stage(ROOT, 'serving') as evidence:
        verify.verify_run(evidence, ROOT)
        fixture = {}
        for line in (ROOT / '.env').read_text().splitlines():
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                parsed = shlex.split(value)
                fixture[key] = parsed[0] if parsed else ''
        deployment = evidence['deployment']
        url = ('http://127.0.0.1:17700/api/' + fixture['GATEWAY_API_KEY']
               + '/deployments/id/' + deployment)
        boundary = verify.block()

        def advancing():
            ticks = smoke.gql(url, '{ticks{id block}}')['ticks']
            head = verify.block()
            return ticks if verify.advanced_tick(ticks, boundary['number'], head['number']) else None

        evidence['gatewayTicks'] = smoke.wait('Gateway ticks advance beyond the live chain boundary', advancing)
        verify.same_block(boundary)
        evidence['servingBoundary'] = boundary
        agreement = evidence['agreements'][0]

        def collected():
            data = smoke.gql('http://127.0.0.1:18000/subgraphs/name/indexing-payments',
                '{indexingAgreement(id:"' + agreement['id'] + '"){id tokensCollected lastCollectionAt '
                'collections(orderBy:blockNumber,orderDirection:desc){id tokensCollected transactionHash blockNumber}}}')['indexingAgreement']
            if not data or data['id'].lower() != agreement['id'].lower():
                return None
            if int(data['tokensCollected']) <= 0:
                return None
            for collection in data['collections']:
                if int(collection['tokensCollected']) > 0:
                    proof = verify.collection_proof(collection, agreement, deployment, evidence['subgraphService'])
                    return {'payment': data, 'collectionProof': proof}
            return None

        evidence.update(smoke.wait('Existing collection has a successful canonical receipt and matching log',
                                   collected, timeout=900))
        verify.same_block(evidence['chain']['checkpoint'])


if __name__ == '__main__':
    main()
