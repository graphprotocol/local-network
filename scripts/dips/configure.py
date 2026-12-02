#!/usr/bin/env python3
"""Render local DIPS runtime files after local contracts are deployed."""
import json
import os
from pathlib import Path
import shlex
import urllib.request

ZERO = '0x' + '0' * 40


def address(book, name):
    value = book['1337'][name]
    value = value['address'] if isinstance(value, dict) else value
    if not isinstance(value, str) or not value.startswith('0x') or len(value) != 42 or value == ZERO:
        raise ValueError(f'Missing local contract address: {name}')
    return value


def configuration(horizon, service, issuance, env):
    if env.get('CHAIN_ID') != '1337':
        raise ValueError('The DIPS fixture only supports local chain 1337')
    collector = address(horizon, 'RecurringCollector')
    manager = address(issuance, 'RecurringAgreementManager')
    data_service = address(service, 'SubgraphService')
    payments = 'http://graph-node:8000/subgraphs/name/indexing-payments'
    requester = env['ACCOUNT0_ADDRESS']
    kafka = {'brokers': ['redpanda:9092'], 'topic': 'studio.local.dips.indexing.requests'}
    dipper = {
        'logging': {'format': 'json'},
        'db': {'url': 'postgres://postgres:5432/dipper_1', 'username': 'postgres', 'password': 'postgres', 'max_connections': 32},
        'signer': {'secret_key': env['DIPPER_SECRET'], 'chain_id': 1337},
        'admin_rpc': {'listen_addr': '0.0.0.0:9000', 'gateway_operator_allowlist': [requester]},
        'health': {'enabled': True, 'listen_addr': '0.0.0.0:9001'},
        'additional_networks': {'1337': 'hardhat'},
        'indexing_request_consumer': {'enabled': True, 'requested_by': requester, 'kafka': kafka},
        'event_streaming_config': {'enabled': True, 'kafka': {'brokers': ['redpanda:9092'], 'topic': 'dipper.subgraph.indexing.agreement.events', 'partitions': 3, 'tls_enabled': False}},
        'dips': {'data_service': data_service, 'recurring_collector': collector, 'recurring_agreement_manager': manager,
                 'max_seconds_per_collection': 660, 'min_seconds_per_collection': 10, 'duration_seconds': None,
                 'deadline_seconds': 600, 'max_agreement_grt_per_30_days': 100, 'fallback_max_grt_per_30_days': 10, 'max_grt_per_30_days': {'hardhat': 10},
                 'max_grt_per_billion_entities_per_30_days': 10},
        'indexer_urls': {'subgraph_endpoint': payments, 'update_interval': 5, 'allow_empty_at_startup': False, 'allow_private_addresses': True},
        'chain_listener': {'enabled': True, 'subgraph_endpoint': payments, 'chain_id': 1337, 'poll_interval': 2,
                           'bypass_chain_clock_defenses': True},
        'chain_client': {'enabled': True, 'providers': ['http://chain:8545']},
        'iisa': {'push_token': 'local-dips-scoring-token', 'endpoint': 'http://iisa:8080', 'request_timeout': 30, 'connect_timeout': 10, 'max_retries': 3},
        'expiration': {'enabled': True, 'interval': 10},
        'reassignment': {'enabled': True, 'interval': 60, 'min_request_age': 10, 'top_up_interval': 10},
        'request_chain_check': {'enabled': True, 'ipfs_url': 'http://ipfs:5001', 'timeout': 30},
        'suggested_minimums': {'enabled': False},
        'dips_info_watcher': {'enabled': True, 'interval': 30},
        'liveness_checker': {'enabled': False},
        'alerts': {},
    }
    studio = {
        'ENVIRONMENT': 'local', 'STUDIO_API_ENVIRONMENT': 'local',
        'DATABASE_URL': 'postgresql://postgres:postgres@postgres:5432/studio',
        'DB_NAME': 'studio', 'DB_USER': 'postgres', 'DB_PASS': 'postgres', 'DB_HOST': 'postgres',
        'REDIS_HOST': 'studio-redis', 'REDIS_PORT': '6379', 'REDIS_URL': 'redis://studio-redis:6379',
        'VL_HOST': 'http://victorialogs:9428', 'VL_USER': '', 'VL_PASSWORD': '',
        'LAUNCHDARKLY_SDK_KEY': '', 'UPGRADE_INDEXER_ENDPOINT': '',
        'IPFS_API_URL': 'http://ipfs:5001', 'INDEX_NODE_JSON_RPC_URL': 'http://graph-node:8020',
        'INDEX_NODE_INDEXING_STATUS_URL': 'http://graph-node:8030',
        'SEND_SUBGRAPH_INDEXING_REQUEST_TO_DIPPER_ENABLED': 'true',
        'INDEXING_PAYMENTS_SUBGRAPH_ENABLED': 'true',
        'DIPS_RECONCILIATION_ENABLED': 'true', 'DIPS_OBSERVATION_ENABLED': 'true',
        'DIPS_LOCAL_TESTING_ENABLED': 'true',
        'DIPS_LOCAL_INDEXER_STATUS_URL': 'http://indexer-service:7601/status',
        'DIPS_PROTOCOL_NETWORK': 'eip155:1337', 'DIPS_PUBLISHED_DEFAULT_CHAIN_CAIP2ID': 'eip155:1337',
        'DIPS_DEVELOPMENT_AGREEMENTS_COUNT': '1', 'DEFAULT_DIPS_INDEXING_AGREEMENTS_COUNT': '3',
        'DEFAULT_THEGRAPH_NETWORK_CAIP2ID': 'eip155:1337',
        'INDEXING_PAYMENTS_SUBGRAPH_ENDPOINTS': json.dumps({'eip155:1337': payments}),
        'DIPS_RPC_ENDPOINTS': json.dumps({'eip155:1337': 'http://dipper:9000'}),
        'DIPS_REQUESTER_ADDRESSES': json.dumps({'eip155:1337': requester}),
        'DIPS_AGREEMENTS_CONSUMER_REDPANDA_CONFIG': json.dumps({'brokers': ['redpanda:9092'], 'groupId': 'dips.indexing.agreements.events__local', 'clientId': 'studio_dips_local', 'topics': ['dipper.subgraph.indexing.agreement.events']}),
        'LOCAL_GATEWAY_QUERY_URL': 'http://localhost:17700/api', 'LOCAL_GATEWAY_PROXY_URL': 'http://gateway:7700/api',
        'GATEWAY_API_KEY': env['GATEWAY_API_KEY'], 'LEGACY_PLAYGROUND_SERVER_KEY_ENABLED': 'false',
        'STUDIO_DEFAULT_PROTOCOL_CHAIN_ID': '1337', 'NETWORK_ID': '1337',
        'LOCAL_GNS_ADDRESS': address(service, 'L2GNS'),
        'LOCAL_GRAPH_TOKEN_ADDRESS': address(horizon, 'L2GraphToken'),
        'LOCAL_L2_GRAPH_TOKEN_GATEWAY_ADDRESS': address(horizon, 'L2GraphTokenGateway'),
        'GRAPH_NETWORK_LOCAL_GRAPHQL_URI': 'http://localhost:18000/subgraphs/name/graph-network',
        'STUDIO_GRAPHQL_HTTP_URI': 'http://localhost:14000/graphql',
        'STUDIO_GRAPHQL_WS_URI': 'ws://localhost:14000/graphql',
        'STUDIO_GRAPHQL_URI_SSR': 'http://studio-api:4000/graphql',
        'STUDIO_JWKS_URI': 'http://studio-api:4000/.well-known/jwks.json',
        'BASE_URI': 'http://localhost:5000', 'QUERY_NODE_BASE_URL': 'http://graph-node:8000',
        'QUERY_PROXY_BASE_URL': 'http://localhost:14002/query',
        'INFURA_SERVER_KEY': 'local-stub', 'INFURA_UI_KEY': 'local-stub', 'SAFE_API_KEY': 'local-stub',
        'ORB_API_KEY': 'local-stub', 'ORB_GROWTH_PLAN_ID': 'local-stub', 'ORB_ANALYTICS_PLAN_ID': 'local-stub',
        'STRIPE_SECRET_KEY': 'local-stub', 'STRIPE_PUBLISHABLE_KEY': 'local-stub',
        'BILLING_GRAPHQL_HTTP_URI': 'http://billing-disabled.invalid',
        'BILLING_CONTRACT_ADDRESS': ZERO, 'BILLING_CONNECTOR_CONTRACT_ADDRESS': ZERO,
        'BILLING_CONTRACT_CHAIN_ID': '421614', 'BILLING_CONNECTOR_CONTRACT_CHAIN_ID': '11155111',
    }
    for component in ['API', 'CRON', 'DEPLOYMENT_ROUTER']:
        studio[component + '_SUBGRAPH_INDEXING_REQUESTS_REDPANDA_CONFIG'] = json.dumps({**kafka, 'groupId': 'studio-' + component.lower() + '__local', 'clientId': 'studio_' + component.lower()})
    return dipper, studio


def main():
    # Do not permit a config-only chain-id override to direct setup at a real chain.
    request = urllib.request.Request('http://chain:8545', data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'eth_chainId', 'params': []}).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=10) as response:
        if int(json.load(response)['result'], 16) != 1337:
            raise SystemExit('Refusing non-local protocol chain')
    root = Path('/opt/config')
    load = lambda name: json.loads((root / name).read_text())
    dipper, studio = configuration(load('horizon.json'), load('subgraph-service.json'), load('issuance.json'), os.environ)
    (root / 'dipper.json').write_text(json.dumps(dipper, indent=2) + '\n')
    (root / 'dips-studio.env').write_text(''.join(f'export {key}={shlex.quote(value)}\n' for key, value in studio.items()))
    payments = {'network': 'hardhat', 'startBlock': 0, 'subgraphServiceAddress': dipper['dips']['data_service'],
                'recurringCollectorAddress': dipper['dips']['recurring_collector'], 'recurringAgreementManagerAddress': dipper['dips']['recurring_agreement_manager']}
    (root / 'indexing-payments.json').write_text(json.dumps(payments))
    print('Local DIPS configuration written. No credentials printed.')


if __name__ == '__main__':
    main()
