#!/bin/bash
set -euo pipefail
source /opt/config/.env
source /opt/shared/lib.sh
collector=$(contract_addr RecurringCollector.address horizon)
service=$(contract_addr SubgraphService.address subgraph-service)
verifier=$(contract_addr GraphTallyCollector.address horizon)
cat >/tmp/indexer.toml <<CONFIG
[indexer]
indexer_address = "${RECEIVER_ADDRESS}"
operator_mnemonic = "${INDEXER_MNEMONIC}"
[database]
postgres_url = "postgresql://postgres@postgres:5432/indexer_components_1"
[graph_node]
query_url = "http://graph-node:8000"
status_url = "http://graph-node:8030/graphql"
[subgraphs.network]
query_url = "http://graph-node:8000/subgraphs/name/graph-network"
syncing_interval_secs = 5
[subgraphs.indexing_payments]
query_url = "http://graph-node:8000/subgraphs/name/indexing-payments"
syncing_interval_secs = 5
[blockchain]
chain_id = 1337
receipts_verifier_address_v2 = "$verifier"
subgraph_service_address = "$service"
[service]
host_and_port = "0.0.0.0:7601"
free_query_auth_token = "freestuff"
url_prefix = "/"
ipfs_url = "http://ipfs:5001"
[dips]
host = "0.0.0.0"
recurring_collector = "$collector"
rpc_url = "http://chain:8545"
supported_networks = ["hardhat"]
min_grt_per_billion_entities_per_30_days = "1"
role_refresh_interval_secs = 5
[dips.min_grt_per_30_days]
hardhat = "1"
[dips.additional_networks]
hardhat = "eip155:1337"
CONFIG
exec indexer-service-rs --config=/tmp/indexer.toml
