#!/usr/bin/env python3
"""Verify a controlled chain restart, preserved history, and new indexing progress."""
import smoke
import verification as verify

ROOT = smoke.ROOT
# The renderer permits 180 seconds for a saved chain to reload. Add polling margin.
CHAIN_READY_TIMEOUT = 210


def main():
    with verify.stage(ROOT, 'restart') as evidence:
        verify.verify_run(evidence, ROOT, prerequisites=('smoke', 'serving'))
        before_head = verify.block()
        historical = verify.block(max(1, before_head['number'] - 20))
        params = ['0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC', hex(historical['number'])]
        balance = verify.rpc('eth_getBalance', params)
        service = evidence['subgraphService']
        code_params = [service, hex(before_head['number'])]
        code = verify.rpc('eth_getCode', code_params)
        if code == '0x':
            raise RuntimeError('Subgraph service has no code before restart')
        agreement = evidence['agreements'][0]
        previous_proof = evidence['collectionProof']
        collection = next(c for c in evidence['payment']['collections']
                          if c['transactionHash'].lower() == previous_proof['transactionHash']
                          and int.from_bytes(bytes.fromhex(c['id'][66:]), 'little') == previous_proof['logIndex'])
        verify.collection_proof(collection, agreement, evidence['deployment'], service)
        smoke.run('restart', 'chain')

        def ready():
            verify.local_chain()
            return verify.block()

        boundary = smoke.wait('Local chain responds after controlled restart', ready, timeout=CHAIN_READY_TIMEOUT)
        verify.same_block(before_head)
        verify.same_block(historical)
        verify.same_block(evidence['chain']['checkpoint'])
        if verify.rpc('eth_getBalance', params) != balance or verify.rpc('eth_getCode', code_params) != code:
            raise RuntimeError('Historical balance or contract code changed after restart')
        proof = verify.collection_proof(collection, agreement, evidence['deployment'], service)

        def indexed():
            ticks = smoke.gql('http://127.0.0.1:18000/subgraphs/id/' + evidence['deployment'],
                              '{ticks{id block}}')['ticks']
            live = verify.block()
            if not verify.advanced_tick(ticks, boundary['number'], live['number']):
                return None
            # Also bind Graph Node's indexed head to the live canonical chain.
            meta = smoke.gql('http://127.0.0.1:18000/subgraphs/id/' + evidence['deployment'],
                            '{_meta{block{number hash} hasIndexingErrors}}')['_meta']
            if not meta or meta['hasIndexingErrors']:
                return None
            indexed_block = {'number': int(meta['block']['number']), 'hash': meta['block']['hash']}
            if indexed_block['number'] < int(ticks[0]['block']):
                return None
            verify.same_block(indexed_block)
            return {'tick': ticks[0], 'indexedBlock': indexed_block}

        progress = smoke.wait('Indexing crosses the post-restart boundary on the canonical chain',
                              indexed, timeout=120)
        verify.same_block(boundary)
        evidence['restart'] = {'kind': 'controlled', 'beforeHead': before_head,
            'historicalBlock': historical['number'], 'historicalHash': historical['hash'],
            'historicalBalance': balance, 'postRestartBoundary': boundary,
            'indexedAfterRestart': progress['tick'], 'indexedBlock': progress['indexedBlock'],
            'collectionProof': proof}


if __name__ == '__main__':
    main()
